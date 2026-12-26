"""MongoDB CRUD and workflow service for Organization & Household dual-mode features."""

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bson import ObjectId
from bson.errors import InvalidId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.database import (
    EMISSION_CALCULATIONS_COLLECTION_NAME,
    EXTRACTED_CONSUMPTION_COLLECTION_NAME,
    HISTORICAL_CONSUMPTION_COLLECTION_NAME,
    HOUSEHOLD_PROFILES_COLLECTION_NAME,
    MONTHLY_REPORTS_COLLECTION_NAME,
    ORGANIZATIONS_COLLECTION_NAME,
    RECOMMENDATIONS_COLLECTION_NAME,
    THRESHOLD_CONFIGURATIONS_COLLECTION_NAME,
    UPLOADED_DOCUMENTS_COLLECTION_NAME,
    USERS_COLLECTION_NAME,
    WORKSPACES_COLLECTION_NAME,
)
from app.schemas.auth import UserResponse
from app.schemas.dual_mode import (
    DocumentConfirmRequest,
    HouseholdProfileUpsertRequest,
    ManualHouseholdEntryRequest,
    OrganizationUpsertRequest,
    ThresholdUpdateRequest,
)
from app.services.document_extraction_service import compute_sha256, extract_document
from app.services.emission_registry_service import (
    calculate_partial_emissions,
    classify_org_threshold,
    compute_normalized_metrics,
    evaluate_household_benchmark,
    get_active_factors,
)


def _serialize_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    if "_id" in out:
        out["id"] = str(out.pop("_id"))
    return out


_MONTH_NAMES = [
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def build_reporting_period_label(
    frequency: str,
    reporting_period: Optional[str],
    start_date: Optional[str],
    end_date: Optional[str],
) -> str:
    """Return a clean human-readable reporting period label."""
    if start_date and end_date and end_date < start_date:
        raise ValueError("Reporting end date cannot be earlier than start date.")
    freq = (frequency or "monthly").lower()
    if freq == "monthly" and reporting_period and len(reporting_period) == 7:
        try:
            y, m = reporting_period.split("-")
            return f"{_MONTH_NAMES[int(m)]} {y}"
        except Exception:
            return reporting_period
    if freq == "quarterly" and start_date and len(start_date) >= 7:
        try:
            y, m = start_date[:7].split("-")
            q = (int(m) - 1) // 3 + 1
            return f"Q{q} {y}"
        except Exception:
            pass
    if freq == "annual" and start_date and len(start_date) >= 4:
        return f"Annual {start_date[:4]}"
    if start_date and end_date:
        return f"{start_date} to {end_date}"
    return reporting_period or "Unspecified Period"


def _default_dates_for_month(reporting_period: str) -> tuple[str, str]:
    import calendar
    y, m = [int(p) for p in reporting_period.split("-")]
    last_day = calendar.monthrange(y, m)[1]
    return f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last_day:02d}"


# ---------------------------------------------------------------------------
# Multi-Workspace & Member Management
# ---------------------------------------------------------------------------

async def ensure_user_workspaces(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
) -> List[Dict[str, Any]]:
    """Return all workspaces belonging to a user (backward-compatible auto-seed)."""
    col = database[WORKSPACES_COLLECTION_NAME]
    existing = await col.find({"user_id": user.id}).sort([("created_at", 1)]).to_list(length=20)
    if existing:
        return [_serialize_doc(d) for d in existing]

    now = datetime.now(timezone.utc)
    acct = user.account_type if user.account_type in ("organization", "household") else "household"
    org = await get_organization_for_user(database, user)
    seeded = {
        "user_id": user.id,
        "account_type": acct,
        "label": org["name"] if (acct == "organization" and org) else f"{acct.title()} Workspace",
        "organization_id": org["id"] if (acct == "organization" and org) else None,
        "is_active": True,
        "created_at": now,
    }
    res = await col.insert_one(seeded)
    seeded["_id"] = res.inserted_id
    return [_serialize_doc(seeded)]


async def create_user_workspace(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    account_type: str,
    label: str,
) -> Dict[str, Any]:
    await ensure_user_workspaces(database, user)
    now = datetime.now(timezone.utc)
    org = await get_organization_for_user(database, user) if account_type == "organization" else None
    ws_doc = {
        "user_id": user.id,
        "account_type": account_type,
        "label": label.strip(),
        "organization_id": org["id"] if org else None,
        "is_active": False,
        "created_at": now,
    }
    res = await database[WORKSPACES_COLLECTION_NAME].insert_one(ws_doc)
    ws_doc["_id"] = res.inserted_id
    return _serialize_doc(ws_doc)


async def switch_user_workspace(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    workspace_id: str,
) -> Dict[str, Any]:
    try:
        ws_oid = ObjectId(workspace_id)
    except (InvalidId, TypeError) as exc:
        raise LookupError("Workspace not found.") from exc

    col = database[WORKSPACES_COLLECTION_NAME]
    ws = await col.find_one({"_id": ws_oid, "user_id": user.id})
    if not ws:
        raise LookupError("Workspace not found.")

    await col.update_many({"user_id": user.id}, {"$set": {"is_active": False}})
    await col.update_one({"_id": ws_oid}, {"$set": {"is_active": True}})
    await database[USERS_COLLECTION_NAME].update_one(
        {"_id": ObjectId(user.id)},
        {
            "$set": {
                "account_type": ws["account_type"],
                "active_workspace_id": str(ws_oid),
                "organization_id": ws.get("organization_id"),
            }
        },
    )
    updated = await col.find_one({"_id": ws_oid})
    return _serialize_doc(updated)


async def add_org_member(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    org: Dict[str, Any],
    email: str,
    role: str = "member",
) -> Dict[str, Any]:
    if org["owner_user_id"] != user.id:
        member_roles = org.get("member_roles") or {}
        if member_roles.get(user.email.lower()) != "admin":
            raise PermissionError("Only the organization owner or admin can manage members.")

    cleaned_email = email.strip().lower()
    if "@" not in cleaned_email:
        raise ValueError("Please provide a valid member email address.")
    members = set(m.lower() for m in org.get("authorized_members", []))
    members.add(cleaned_email)
    roles = dict(org.get("member_roles") or {})
    roles[cleaned_email] = role
    await database[ORGANIZATIONS_COLLECTION_NAME].update_one(
        {"_id": ObjectId(org["id"])},
        {"$set": {"authorized_members": sorted(members), "member_roles": roles, "updated_at": datetime.now(timezone.utc)}},
    )
    updated = await database[ORGANIZATIONS_COLLECTION_NAME].find_one({"_id": ObjectId(org["id"])})
    return _serialize_doc(updated)


async def remove_org_member(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    org: Dict[str, Any],
    email: str,
) -> Dict[str, Any]:
    if org["owner_user_id"] != user.id:
        raise PermissionError("Only the organization owner can remove members.")
    cleaned_email = email.strip().lower()
    if cleaned_email == org.get("admin_email", "").lower():
        raise ValueError("Cannot remove the organization owner.")
    members = [m for m in org.get("authorized_members", []) if m.lower() != cleaned_email]
    roles = dict(org.get("member_roles") or {})
    roles.pop(cleaned_email, None)
    await database[ORGANIZATIONS_COLLECTION_NAME].update_one(
        {"_id": ObjectId(org["id"])},
        {"$set": {"authorized_members": members, "member_roles": roles, "updated_at": datetime.now(timezone.utc)}},
    )
    updated = await database[ORGANIZATIONS_COLLECTION_NAME].find_one({"_id": ObjectId(org["id"])})
    return _serialize_doc(updated)


# ---------------------------------------------------------------------------
# Organization Profile & Threshold
# ---------------------------------------------------------------------------

async def get_organization_for_user(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
) -> Optional[Dict[str, Any]]:
    col = database[ORGANIZATIONS_COLLECTION_NAME]
    doc = await col.find_one(
        {
            "$or": [
                {"owner_user_id": user.id},
                {"authorized_members": user.email.lower()},
            ]
        }
    )
    return _serialize_doc(doc) if doc else None


async def upsert_organization(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    payload: OrganizationUpsertRequest,
) -> Dict[str, Any]:
    col = database[ORGANIZATIONS_COLLECTION_NAME]
    now = datetime.now(timezone.utc)
    existing = await col.find_one({"owner_user_id": user.id})

    fields = {
        "name": payload.name,
        "organization_type": payload.organization_type,
        "location": payload.location,
        "occupants_count": payload.occupants_count,
        "occupant_label": payload.occupant_label,
        "building_area_sqm": payload.building_area_sqm,
        "reporting_frequency": payload.reporting_frequency,
        "reporting_period": payload.reporting_period,
        "threshold_period": payload.threshold_period,
        "monthly_threshold_kg_co2e": payload.monthly_threshold_kg_co2e,
        "threshold_notes": payload.threshold_notes,
        "updated_at": now,
    }

    if existing:
        await col.update_one({"_id": existing["_id"]}, {"$set": fields})
        org_id = str(existing["_id"])
        updated = await col.find_one({"_id": existing["_id"]})
        org_doc = _serialize_doc(updated)
    else:
        insert_doc = {
            **fields,
            "owner_user_id": user.id,
            "admin_email": user.email.lower(),
            "authorized_members": [user.email.lower()],
            "created_at": now,
        }
        res = await col.insert_one(insert_doc)
        org_id = str(res.inserted_id)
        insert_doc["_id"] = res.inserted_id
        org_doc = _serialize_doc(insert_doc)

    # Link user to organization & mark account_type='organization'
    try:
        await database[USERS_COLLECTION_NAME].update_one(
            {"_id": ObjectId(user.id)},
            {"$set": {"organization_id": org_id, "account_type": "organization"}},
        )
    except InvalidId:
        pass

    # Record threshold configuration change in history if provided
    if payload.monthly_threshold_kg_co2e is not None:
        if not existing or existing.get("monthly_threshold_kg_co2e") != payload.monthly_threshold_kg_co2e:
            await database[THRESHOLD_CONFIGURATIONS_COLLECTION_NAME].insert_one(
                {
                    "organization_id": org_id,
                    "monthly_threshold_kg_co2e": payload.monthly_threshold_kg_co2e,
                    "reporting_period": payload.reporting_period,
                    "explanation": payload.threshold_notes or "Configured in organization profile",
                    "updated_by": user.id,
                    "created_at": now,
                }
            )

    return org_doc


async def get_threshold_with_history(
    database: AsyncIOMotorDatabase,
    org_id: str,
) -> Dict[str, Any]:
    org_doc = await database[ORGANIZATIONS_COLLECTION_NAME].find_one({"_id": ObjectId(org_id)})
    history_cursor = (
        database[THRESHOLD_CONFIGURATIONS_COLLECTION_NAME]
        .find({"organization_id": org_id})
        .sort([("created_at", -1)])
        .limit(50)
    )
    history = [_serialize_doc(d) for d in await history_cursor.to_list(length=50)]
    current_val = org_doc.get("monthly_threshold_kg_co2e") if org_doc else None
    current_notes = org_doc.get("threshold_notes", "") if org_doc else ""

    # Period-specific overrides map
    overrides: Dict[str, float] = {}
    for entry in reversed(history):
        rp = entry.get("reporting_period")
        if rp and entry.get("monthly_threshold_kg_co2e") is not None:
            overrides[rp] = float(entry["monthly_threshold_kg_co2e"])

    return {
        "organization_id": org_id,
        "monthly_threshold_kg_co2e": current_val,
        "explanation": current_notes,
        "status_label": "Configured" if current_val else "Threshold Not Configured",
        "period_overrides": overrides,
        "history": history,
    }


async def update_org_threshold(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    org: Dict[str, Any],
    payload: ThresholdUpdateRequest,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    org_id = org["id"]
    if org["owner_user_id"] != user.id:
        raise PermissionError("Only the organization administrator can edit thresholds.")

    await database[THRESHOLD_CONFIGURATIONS_COLLECTION_NAME].insert_one(
        {
            "organization_id": org_id,
            "monthly_threshold_kg_co2e": payload.monthly_threshold_kg_co2e,
            "reporting_period": payload.reporting_period,
            "explanation": payload.explanation,
            "updated_by": user.id,
            "created_at": now,
        }
    )

    if not payload.reporting_period:
        await database[ORGANIZATIONS_COLLECTION_NAME].update_one(
            {"_id": ObjectId(org_id)},
            {
                "$set": {
                    "monthly_threshold_kg_co2e": payload.monthly_threshold_kg_co2e,
                    "threshold_notes": payload.explanation,
                    "updated_at": now,
                }
            },
        )

    return await get_threshold_with_history(database, org_id)


async def _resolve_threshold_for_period(
    database: AsyncIOMotorDatabase,
    org: Dict[str, Any],
    reporting_period: str,
) -> Optional[float]:
    override = await database[THRESHOLD_CONFIGURATIONS_COLLECTION_NAME].find_one(
        {"organization_id": org["id"], "reporting_period": reporting_period},
        sort=[("created_at", -1)],
    )
    if override and override.get("monthly_threshold_kg_co2e") is not None:
        return float(override["monthly_threshold_kg_co2e"])
    default_val = org.get("monthly_threshold_kg_co2e")
    return float(default_val) if default_val is not None else None


# ---------------------------------------------------------------------------
# Household Profile
# ---------------------------------------------------------------------------

async def get_household_profile(
    database: AsyncIOMotorDatabase,
    user_id: str,
) -> Optional[Dict[str, Any]]:
    doc = await database[HOUSEHOLD_PROFILES_COLLECTION_NAME].find_one({"user_id": user_id})
    return _serialize_doc(doc) if doc else None


async def upsert_household_profile(
    database: AsyncIOMotorDatabase,
    user_id: str,
    payload: HouseholdProfileUpsertRequest,
) -> Dict[str, Any]:
    col = database[HOUSEHOLD_PROFILES_COLLECTION_NAME]
    now = datetime.now(timezone.utc)
    existing = await col.find_one({"user_id": user_id})
    fields = {
        "location": payload.location,
        "members_count": payload.members_count,
        "house_type": payload.house_type or "",
        "house_area_sqm": payload.house_area_sqm,
        "reporting_period": payload.reporting_period,
        "updated_at": now,
    }
    if existing:
        await col.update_one({"_id": existing["_id"]}, {"$set": fields})
        doc = await col.find_one({"_id": existing["_id"]})
        return _serialize_doc(doc)
    insert_doc = {**fields, "user_id": user_id, "created_at": now}
    res = await col.insert_one(insert_doc)
    insert_doc["_id"] = res.inserted_id
    return _serialize_doc(insert_doc)


# ---------------------------------------------------------------------------
# Document Upload & User Confirmation Flow
# ---------------------------------------------------------------------------

async def process_and_stage_document(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    account_type: str,
    filename: str,
    mime_type: str,
    content: bytes,
    organization_id: Optional[str] = None,
    reporting_period_override: Optional[str] = None,
    reporting_frequency: str = "monthly",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    document_role: str = "primary_report",
) -> Dict[str, Any]:
    """Validate, extract, and stage document awaiting user confirmation.

    Does NOT calculate final emissions until confirm_document() is called.
    """
    if start_date and end_date and end_date < start_date:
        raise ValueError("Reporting end date cannot be earlier than start date.")

    extracted = extract_document(filename=filename, content=content, account_type=account_type)
    extracted_vals = dict(extracted.get("extracted_values") or {})
    period = reporting_period_override or (start_date[:7] if start_date else None) or extracted_vals.get("reporting_period")
    if period:
        extracted_vals["reporting_period"] = period
        if not start_date or not end_date:
            s_def, e_def = _default_dates_for_month(period)
            start_date = start_date or s_def
            end_date = end_date or e_def

    reporting_label = build_reporting_period_label(reporting_frequency, period, start_date, end_date)

    # Check duplicate upload for same owner + period
    dup_warning = False
    warnings = list(extracted.get("warnings") or [])
    if period and document_role == "primary_report":
        dup_query: Dict[str, Any] = {
            "account_type": account_type,
            "reporting_period": period,
            "validation_status": "confirmed",
            "document_role": {"$ne": "supporting_document"},
        }
        if organization_id:
            dup_query["organization_id"] = organization_id
        else:
            dup_query["user_id"] = user.id
        existing_confirmed = await database[UPLOADED_DOCUMENTS_COLLECTION_NAME].find_one(dup_query, {"_id": 1})
        if existing_confirmed:
            dup_warning = True
            warnings.append(
                f"A confirmed primary report already exists for {reporting_label}. "
                "Review before confirming so prior records are not unintentionally duplicated."
            )

    if document_role == "supporting_document":
        warnings.append(
            "Marked as a Supporting Document for verification. It will NOT be double-counted in overall dashboard totals."
        )

    now = datetime.now(timezone.utc)
    doc_record = {
        "user_id": user.id,
        "organization_id": organization_id,
        "account_type": account_type,
        "document_role": document_role,
        "filename": (filename or "uploaded_file")[:200],
        "file_type": extracted.get("file_type", "unknown"),
        "mime_type": mime_type or "application/octet-stream",
        "size_bytes": len(content),
        "sha256": compute_sha256(content),
        "extraction_method": extracted.get("extraction_method", "unknown"),
        "extraction_status": "failed" if extracted.get("errors") else "completed",
        "calculation_status": "pending",
        "confidence": extracted.get("confidence", "low"),
        "validation_status": extracted.get("validation_status", "pending_confirmation"),
        "duplicate_warning": dup_warning,
        "warnings": warnings,
        "errors": list(extracted.get("errors") or []),
        "extracted_values": extracted_vals,
        "confirmed_values": None,
        "reporting_period": period,
        "reporting_frequency": reporting_frequency,
        "start_date": start_date,
        "end_date": end_date,
        "reporting_label": reporting_label,
        "row_count_detected": int(extracted.get("row_count_detected", 0)),
        "calculation_id": None,
        "calculation_summary": None,
        "created_at": now,
        "confirmed_at": None,
    }
    res = await database[UPLOADED_DOCUMENTS_COLLECTION_NAME].insert_one(doc_record)
    doc_id = str(res.inserted_id)

    await database[EXTRACTED_CONSUMPTION_COLLECTION_NAME].insert_one(
        {
            "document_id": doc_id,
            "user_id": user.id,
            "organization_id": organization_id,
            "original_extracted": extracted_vals,
            "corrected_values": None,
            "created_at": now,
        }
    )

    doc_record["_id"] = res.inserted_id
    return _serialize_doc(doc_record)


async def confirm_document_and_calculate(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    document_id: str,
    payload: DocumentConfirmRequest,
) -> Dict[str, Any]:
    """Confirm (with optional corrections) an uploaded document and calculate deterministic CO2e."""
    try:
        oid = ObjectId(document_id)
    except (InvalidId, TypeError) as exc:
        raise LookupError("Document not found.") from exc

    doc = await database[UPLOADED_DOCUMENTS_COLLECTION_NAME].find_one({"_id": oid})
    if not doc:
        raise LookupError("Document not found.")

    # Strict ownership & organization isolation
    if doc["user_id"] != user.id:
        user_org = await get_organization_for_user(database, user)
        if not user_org or doc.get("organization_id") != user_org["id"]:
            raise PermissionError("You do not have permission to confirm this document.")

    if (
        payload.electricity_kwh is None
        and payload.water_litres is None
        and payload.fuel_litres is None
    ):
        raise ValueError("Please provide at least one confirmed consumption value (electricity, water, or fuel).")

    factor_version, factors = await get_active_factors(database)
    calc = calculate_partial_emissions(
        electricity_kwh=payload.electricity_kwh,
        water_litres=payload.water_litres,
        fuel_litres=payload.fuel_litres,
        fuel_type=payload.fuel_type,
        factors=factors,
    )

    now = datetime.now(timezone.utc)
    threshold_kg: Optional[float] = None
    threshold_status: Optional[str] = None
    threshold_variance_pct: Optional[float] = None
    benchmark_status: Optional[str] = None
    benchmark_details: Optional[Dict[str, Any]] = None
    normalized_metrics: Dict[str, Optional[float]] = {}

    if doc["account_type"] == "organization":
        org = None
        if doc.get("organization_id"):
            org_raw = await database[ORGANIZATIONS_COLLECTION_NAME].find_one({"_id": ObjectId(doc["organization_id"])})
            org = _serialize_doc(org_raw) if org_raw else None
        if org:
            threshold_kg = await _resolve_threshold_for_period(database, org, payload.reporting_period)
            threshold_status, threshold_variance_pct = classify_org_threshold(
                calc["total_emissions_kg"], threshold_kg
            )
            normalized_metrics = compute_normalized_metrics(
                calc["total_emissions_kg"],
                org.get("occupants_count"),
                org.get("occupant_label"),
                org.get("building_area_sqm"),
            )
        else:
            threshold_status = "NOT_CONFIGURED"
    else:
        hh = await get_household_profile(database, user.id)
        benchmark_status, benchmark_details = await evaluate_household_benchmark(
            database=database,
            total_emissions_kg=calc["total_emissions_kg"],
            location=hh.get("location") if hh else None,
            members_count=hh.get("members_count") if hh else None,
            reporting_period=payload.reporting_period,
        )
        if hh and hh.get("members_count"):
            normalized_metrics["per_person_emissions_kg"] = round(
                calc["total_emissions_kg"] / int(hh["members_count"]), 3
            )
            normalized_metrics["co2_per_occupant"] = normalized_metrics["per_person_emissions_kg"]

    start_date = payload.start_date or doc.get("start_date")
    end_date = payload.end_date or doc.get("end_date")
    if not start_date or not end_date:
        s_def, e_def = _default_dates_for_month(payload.reporting_period)
        start_date = start_date or s_def
        end_date = end_date or e_def
    rep_freq = payload.reporting_frequency or doc.get("reporting_frequency") or "monthly"
    rep_label = build_reporting_period_label(rep_freq, payload.reporting_period, start_date, end_date)
    doc_role = payload.document_role or doc.get("document_role") or "primary_report"

    # Idempotency: prevent duplicate calculation records when confirming the same document twice
    existing_calc = await database[EMISSION_CALCULATIONS_COLLECTION_NAME].find_one(
        {"document_id": document_id}
    )
    if existing_calc and not payload.recalculate and doc.get("validation_status") == "confirmed":
        return {
            "document": _serialize_doc(doc),
            "calculation": _serialize_doc(existing_calc),
            "idempotent_replay": True,
        }

    confirmed_vals = {
        "reporting_period": payload.reporting_period,
        "reporting_frequency": rep_freq,
        "start_date": start_date,
        "end_date": end_date,
        "reporting_label": rep_label,
        "document_role": doc_role,
        "electricity_kwh": payload.electricity_kwh,
        "water_litres": payload.water_litres,
        "fuel_litres": payload.fuel_litres,
        "fuel_type": calc["fuel_type"],
        "notes": payload.notes,
    }

    calc_doc = {
        "user_id": user.id,
        "organization_id": doc.get("organization_id"),
        "account_type": doc["account_type"],
        "document_role": doc_role,
        "document_id": document_id,
        "reporting_period": payload.reporting_period,
        "reporting_frequency": rep_freq,
        "start_date": start_date,
        "end_date": end_date,
        "reporting_label": rep_label,
        "electricity_kwh": payload.electricity_kwh,
        "water_litres": payload.water_litres,
        "fuel_litres": payload.fuel_litres,
        "fuel_type": calc["fuel_type"],
        "electricity_emissions_kg": calc["electricity_emissions_kg"],
        "water_emissions_kg": calc["water_emissions_kg"],
        "fuel_emissions_kg": calc["fuel_emissions_kg"],
        "total_emissions_kg": calc["total_emissions_kg"],
        "unit": "kg CO2e",
        "contribution_pct": calc["contribution_pct"],
        "unavailable_categories": calc["unavailable_categories"],
        "factor_version": factor_version,
        "factors_used": calc["factors_used"],
        "threshold_kg_co2e": threshold_kg,
        "threshold_status": threshold_status,
        "threshold_variance_pct": threshold_variance_pct,
        "benchmark_status": benchmark_status,
        "benchmark_details": benchmark_details,
        "normalized_metrics": normalized_metrics,
        "is_partial_period": False,
        "updated_at": now,
    }

    if existing_calc:
        await database[EMISSION_CALCULATIONS_COLLECTION_NAME].update_one(
            {"_id": existing_calc["_id"]},
            {"$set": calc_doc},
        )
        calc_id = str(existing_calc["_id"])
        calc_doc["_id"] = existing_calc["_id"]
        calc_doc["created_at"] = existing_calc.get("created_at", now)
    else:
        calc_doc["created_at"] = now
        calc_res = await database[EMISSION_CALCULATIONS_COLLECTION_NAME].insert_one(calc_doc)
        calc_id = str(calc_res.inserted_id)
        calc_doc["_id"] = calc_res.inserted_id

    # Maintain audit trail of corrected values
    await database[EXTRACTED_CONSUMPTION_COLLECTION_NAME].update_one(
        {"document_id": document_id},
        {
            "$set": {"corrected_values": confirmed_vals, "confirmed_at": now},
            "$setOnInsert": {
                "user_id": user.id,
                "organization_id": doc.get("organization_id"),
                "original_extracted": doc.get("extracted_values") or {},
                "created_at": now,
            },
        },
        upsert=True,
    )

    # Upsert historical consumption snapshot (prevents duplicate records for same document_id)
    await database[HISTORICAL_CONSUMPTION_COLLECTION_NAME].update_one(
        {"source_document_id": document_id},
        {
            "$set": {
                "user_id": user.id,
                "organization_id": doc.get("organization_id"),
                "account_type": doc["account_type"],
                "document_role": doc_role,
                "reporting_period": payload.reporting_period,
                "reporting_frequency": rep_freq,
                "start_date": start_date,
                "end_date": end_date,
                "reporting_label": rep_label,
                "electricity_kwh": payload.electricity_kwh,
                "water_litres": payload.water_litres,
                "fuel_litres": payload.fuel_litres,
                "fuel_type": calc["fuel_type"],
                "total_emissions_kg": calc["total_emissions_kg"],
                "calculation_id": calc_id,
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )

    summary = {
        "total_emissions_kg": calc["total_emissions_kg"],
        "threshold_status": threshold_status,
        "benchmark_status": benchmark_status,
        "factor_version": factor_version,
        "unavailable_categories": calc["unavailable_categories"],
        "document_role": doc_role,
    }
    await database[UPLOADED_DOCUMENTS_COLLECTION_NAME].update_one(
        {"_id": oid},
        {
            "$set": {
                "validation_status": "confirmed",
                "calculation_status": "completed",
                "document_role": doc_role,
                "reporting_period": payload.reporting_period,
                "reporting_frequency": rep_freq,
                "start_date": start_date,
                "end_date": end_date,
                "reporting_label": rep_label,
                "confirmed_values": confirmed_vals,
                "calculation_id": calc_id,
                "calculation_summary": summary,
                "confirmed_at": now,
            }
        },
    )

    # Upsert monthly report metadata (prevents duplicates for same document_id)
    await database[MONTHLY_REPORTS_COLLECTION_NAME].update_one(
        {"document_id": document_id},
        {
            "$set": {
                "user_id": user.id,
                "organization_id": doc.get("organization_id"),
                "account_type": doc["account_type"],
                "document_role": doc_role,
                "reporting_period": payload.reporting_period,
                "reporting_label": rep_label,
                "calculation_id": calc_id,
                "filename": doc["filename"],
                "total_emissions_kg": calc["total_emissions_kg"],
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )

    updated_doc = await database[UPLOADED_DOCUMENTS_COLLECTION_NAME].find_one({"_id": oid})
    return {
        "document": _serialize_doc(updated_doc),
        "calculation": _serialize_doc(calc_doc),
        "idempotent_replay": False,
    }


async def get_document_detail(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    document_id: str,
) -> Dict[str, Any]:
    """Fetch complete individual uploaded report analysis strictly by document_id."""
    try:
        oid = ObjectId(document_id)
    except (InvalidId, TypeError) as exc:
        raise LookupError("Report document not found.") from exc

    doc = await database[UPLOADED_DOCUMENTS_COLLECTION_NAME].find_one({"_id": oid})
    if not doc:
        raise LookupError("Report document not found.")

    # Strict ownership & org isolation
    if doc["user_id"] != user.id:
        user_org = await get_organization_for_user(database, user)
        if not user_org or doc.get("organization_id") != user_org["id"]:
            raise PermissionError("You do not have permission to view this report.")

    calc = await database[EMISSION_CALCULATIONS_COLLECTION_NAME].find_one({"document_id": document_id})
    audit = await database[EXTRACTED_CONSUMPTION_COLLECTION_NAME].find_one({"document_id": document_id}, {"_id": 0})
    rec_doc = await database[RECOMMENDATIONS_COLLECTION_NAME].find_one(
        {"document_id": document_id},
        sort=[("created_at", -1)],
    )
    if not rec_doc:
        # Also allow showing recommendations generated right after this doc's period if none specific
        rec_doc = None

    return {
        "document": _serialize_doc(doc),
        "calculation": _serialize_doc(calc) if calc else None,
        "audit": audit,
        "recommendations": _serialize_doc(rec_doc) if rec_doc else None,
    }


async def create_manual_household_report(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    payload: ManualHouseholdEntryRequest,
) -> Dict[str, Any]:
    """Create a manual household report with compulsory reporting period and calculate emissions."""
    if payload.end_date < payload.start_date:
        raise ValueError("Reporting end date cannot be earlier than start date.")
    if (
        payload.electricity_kwh is None
        and payload.water_litres is None
        and payload.fuel_litres is None
    ):
        raise ValueError("Please enter at least one consumption value.")

    period = payload.reporting_period or payload.start_date[:7]
    rep_label = build_reporting_period_label(
        payload.reporting_frequency, period, payload.start_date, payload.end_date
    )
    now = datetime.now(timezone.utc)

    # Create a unique document record so manual entries work identically in Individual Report Analysis!
    doc_record = {
        "user_id": user.id,
        "organization_id": None,
        "account_type": "household",
        "document_role": "primary_report",
        "filename": f"Manual Entry ({rep_label})",
        "file_type": "manual",
        "mime_type": "text/plain",
        "size_bytes": 0,
        "sha256": None,
        "extraction_method": "manual_entry",
        "extraction_status": "completed",
        "calculation_status": "pending",
        "confidence": "high",
        "validation_status": "pending_confirmation",
        "duplicate_warning": False,
        "warnings": [],
        "errors": [],
        "extracted_values": {
            "reporting_period": period,
            "electricity_kwh": payload.electricity_kwh,
            "water_litres": payload.water_litres,
            "fuel_litres": payload.fuel_litres,
            "fuel_type": payload.fuel_type,
        },
        "confirmed_values": None,
        "reporting_period": period,
        "reporting_frequency": payload.reporting_frequency,
        "start_date": payload.start_date,
        "end_date": payload.end_date,
        "reporting_label": rep_label,
        "row_count_detected": 1,
        "calculation_id": None,
        "calculation_summary": None,
        "created_at": now,
        "confirmed_at": None,
    }
    res = await database[UPLOADED_DOCUMENTS_COLLECTION_NAME].insert_one(doc_record)
    doc_id = str(res.inserted_id)

    confirm_payload = DocumentConfirmRequest(
        reporting_period=period,
        reporting_frequency=payload.reporting_frequency,
        start_date=payload.start_date,
        end_date=payload.end_date,
        document_role="primary_report",
        electricity_kwh=payload.electricity_kwh,
        water_litres=payload.water_litres,
        fuel_litres=payload.fuel_litres,
        fuel_type=payload.fuel_type,
        notes=payload.notes,
        recalculate=True,
    )
    return await confirm_document_and_calculate(database, user, doc_id, confirm_payload)


async def generate_document_recommendations(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    document_id: str,
) -> Dict[str, Any]:
    """Generate Groq AI recommendations strictly grounded in an individual uploaded report."""
    detail = await get_document_detail(database, user, document_id)
    doc = detail["document"]
    calc = detail["calculation"]
    if not calc:
        raise ValueError("Please confirm the report and calculate CO2e emissions before generating recommendations.")

    from app.services.recommendation_service import (
        RecommendationConfigError,
        call_groq_llm,
        is_groq_api_key_configured,
        parse_llm_response,
    )
    from app.core.config import get_settings
    import json

    settings = get_settings()
    if not is_groq_api_key_configured(settings.groq_api_key):
        raise RecommendationConfigError("Groq API key is not configured.")

    system_prompt = (
        "You are EcoPulse's sustainability advisor. Analyze the EXACT confirmed carbon calculation "
        "for this single uploaded report and return valid JSON ONLY.\n"
        "Strict rules:\n"
        "1. NEVER invent or alter emission numbers or emission factors.\n"
        "2. Do NOT treat unavailable categories as zero consumption — explicitly mention them if missing.\n"
        "3. Frame all expected_benefit statements as potential estimates, NEVER guaranteed savings.\n"
        "4. Return JSON with keys: 'summary' (2-3 sentences), 'top_actions' (array of 3 objects), "
        "'recommendations' (array of 5-7 objects covering electricity, water, fuel, waste, lifestyle).\n"
        "5. Each recommendation object: title, description, category, priority (High/Medium/Low), "
        "expected_benefit, action_steps (array of 2-4 steps)."
    )
    user_payload = {
        "filename": doc.get("filename"),
        "account_type": doc.get("account_type"),
        "reporting_label": calc.get("reporting_label") or calc.get("reporting_period"),
        "total_emissions_kg": calc.get("total_emissions_kg"),
        "electricity_kwh": calc.get("electricity_kwh"),
        "electricity_emissions_kg": calc.get("electricity_emissions_kg"),
        "water_litres": calc.get("water_litres"),
        "water_emissions_kg": calc.get("water_emissions_kg"),
        "fuel_litres": calc.get("fuel_litres"),
        "fuel_type": calc.get("fuel_type"),
        "fuel_emissions_kg": calc.get("fuel_emissions_kg"),
        "unavailable_categories": calc.get("unavailable_categories", []),
        "contribution_pct": calc.get("contribution_pct", {}),
        "factor_version": calc.get("factor_version"),
        "threshold_kg_co2e": calc.get("threshold_kg_co2e"),
        "threshold_status": calc.get("threshold_status"),
        "benchmark_status": calc.get("benchmark_status"),
    }
    raw_content, model_used = await call_groq_llm(
        system_prompt,
        "Generate targeted recommendations for this specific confirmed report:\n" + json.dumps(user_payload, indent=2),
    )
    summary, top_actions, recommendations = parse_llm_response(raw_content)

    now = datetime.now(timezone.utc)
    rec_doc = {
        "user_id": user.id,
        "organization_id": doc.get("organization_id"),
        "document_id": document_id,
        "reporting_period": calc.get("reporting_period"),
        "model": model_used,
        "summary": summary,
        "top_actions": [item.model_dump() for item in top_actions],
        "recommendations": [item.model_dump() for item in recommendations],
        "analysis": {
            "record_count": 1,
            "date_range_start": calc.get("start_date") or calc.get("reporting_period"),
            "date_range_end": calc.get("end_date") or calc.get("reporting_period"),
            "total_electricity": float(calc.get("electricity_kwh") or 0.0),
            "total_water": float(calc.get("water_litres") or 0.0),
            "total_fuel": float(calc.get("fuel_litres") or 0.0),
            "total_emissions": float(calc.get("total_emissions_kg") or 0.0),
            "avg_electricity": float(calc.get("electricity_kwh") or 0.0),
            "avg_water": float(calc.get("water_litres") or 0.0),
            "avg_fuel": float(calc.get("fuel_litres") or 0.0),
            "avg_emissions": float(calc.get("total_emissions_kg") or 0.0),
            "emission_shares": {k: float(v) for k, v in (calc.get("contribution_pct") or {}).items()},
            "fuel_types_used": [calc["fuel_type"]] if calc.get("fuel_type") else [],
            "trend": "insufficient_data",
            "high_usage_alerts": [],
            "unit": "kg CO2e",
        },
        "created_at": now,
    }
    res = await database[RECOMMENDATIONS_COLLECTION_NAME].insert_one(rec_doc)
    rec_doc["_id"] = res.inserted_id
    return _serialize_doc(rec_doc)


async def list_documents(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    account_type: str,
    organization_id: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    query: Dict[str, Any] = {"account_type": account_type}
    if organization_id:
        query["organization_id"] = organization_id
    else:
        query["user_id"] = user.id

    cursor = (
        database[UPLOADED_DOCUMENTS_COLLECTION_NAME]
        .find(query)
        .sort([("created_at", -1)])
        .limit(limit)
    )
    return [_serialize_doc(d) for d in await cursor.to_list(length=limit)]


# ---------------------------------------------------------------------------
# Emissions Summary, History & Period Comparisons
# ---------------------------------------------------------------------------

def _period_quarter(period: str) -> str:
    y, m = period.split("-")
    q = (int(m) - 1) // 3 + 1
    return f"{y}-Q{q}"


async def get_emissions_overview(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    account_type: str,
    organization_id: Optional[str] = None,
    group_by: str = "monthly",
) -> Dict[str, Any]:
    """Return latest emission calculation, period history, comparison & trend series."""
    query: Dict[str, Any] = {
        "account_type": account_type,
        # Supporting utility bills uploaded for verification are NEVER double-counted in totals.
        "document_role": {"$ne": "supporting_document"},
    }
    if organization_id:
        query["organization_id"] = organization_id
    else:
        query["user_id"] = user.id

    docs = (
        await database[EMISSION_CALCULATIONS_COLLECTION_NAME]
        .find(query)
        .sort([("reporting_period", -1), ("created_at", -1)])
        .to_list(length=120)
    )
    calcs = [_serialize_doc(d) for d in docs]

    # Deduplicate to latest confirmed calculation per reporting_period
    by_period: Dict[str, Dict[str, Any]] = {}
    for c in calcs:
        rp = c.get("reporting_period")
        if rp and rp not in by_period:
            by_period[rp] = c

    sorted_periods = sorted(by_period.keys())
    monthly_series = [
        {
            "period": rp,
            "total_emissions_kg": by_period[rp]["total_emissions_kg"],
            "electricity_emissions_kg": by_period[rp].get("electricity_emissions_kg"),
            "water_emissions_kg": by_period[rp].get("water_emissions_kg"),
            "fuel_emissions_kg": by_period[rp].get("fuel_emissions_kg"),
            "electricity_kwh": by_period[rp].get("electricity_kwh"),
            "water_litres": by_period[rp].get("water_litres"),
            "fuel_litres": by_period[rp].get("fuel_litres"),
            "threshold_kg_co2e": by_period[rp].get("threshold_kg_co2e"),
            "threshold_status": by_period[rp].get("threshold_status"),
            "benchmark_status": by_period[rp].get("benchmark_status"),
        }
        for rp in sorted_periods
    ]

    # Build quarterly / yearly aggregations where requested
    grouped_series = monthly_series
    if group_by in ("quarterly", "yearly") and monthly_series:
        buckets: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {
                "total_emissions_kg": 0.0,
                "electricity_emissions_kg": 0.0,
                "water_emissions_kg": 0.0,
                "fuel_emissions_kg": 0.0,
                "electricity_kwh": 0.0,
                "water_litres": 0.0,
                "fuel_litres": 0.0,
                "months_count": 0,
            }
        )
        for row in monthly_series:
            key = _period_quarter(row["period"]) if group_by == "quarterly" else row["period"][:4]
            b = buckets[key]
            b["total_emissions_kg"] += float(row["total_emissions_kg"] or 0.0)
            b["electricity_emissions_kg"] += float(row["electricity_emissions_kg"] or 0.0)
            b["water_emissions_kg"] += float(row["water_emissions_kg"] or 0.0)
            b["fuel_emissions_kg"] += float(row["fuel_emissions_kg"] or 0.0)
            b["electricity_kwh"] += float(row["electricity_kwh"] or 0.0)
            b["water_litres"] += float(row["water_litres"] or 0.0)
            b["fuel_litres"] += float(row["fuel_litres"] or 0.0)
            b["months_count"] += 1
        grouped_series = [
            {
                "period": k,
                **{mk: round(mv, 3) if isinstance(mv, float) else mv for mk, mv in v.items()},
            }
            for k, v in sorted(buckets.items())
        ]

    latest = by_period[sorted_periods[-1]] if sorted_periods else None
    previous = by_period[sorted_periods[-2]] if len(sorted_periods) >= 2 else None

    comparison: Dict[str, Any] = {
        "available": False,
        "message": "Not enough historical data for comparison.",
    }
    if latest and previous:
        # Compare only compatible non-incomplete periods
        prev_total = float(previous["total_emissions_kg"])
        curr_total = float(latest["total_emissions_kg"])
        if prev_total > 0 and not latest.get("is_partial_period") and not previous.get("is_partial_period"):
            pct_change = round(((curr_total - prev_total) / prev_total) * 100.0, 2)
            comparison = {
                "available": True,
                "previous_period": previous["reporting_period"],
                "previous_emissions_kg": prev_total,
                "current_period": latest["reporting_period"],
                "current_emissions_kg": curr_total,
                "change_kg": round(curr_total - prev_total, 3),
                "change_pct": pct_change,
                "reduction_pct": round(-pct_change, 2),
                "message": (
                    f"{abs(pct_change)}% lower than {previous['reporting_period']}"
                    if pct_change < 0
                    else (
                        f"{pct_change}% higher than {previous['reporting_period']}"
                        if pct_change > 0
                        else f"Unchanged from {previous['reporting_period']}"
                    )
                ),
            }

    return {
        "account_type": account_type,
        "latest": latest,
        "previous": previous,
        "comparison": comparison,
        "group_by": group_by,
        "series": grouped_series,
        "history": calcs,
        "total_calculations": len(calcs),
    }
