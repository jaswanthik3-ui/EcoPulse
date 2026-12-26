"""Deterministic individual carbon emission analysis for imported CSV datasets.

Reuses the versioned emission factor registry, org threshold classifier,
and household benchmark evaluator without duplicating logic or fabricating values.
"""

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import io
import json
from typing import Any, Dict, List, Optional, Tuple

from bson import ObjectId
from bson.errors import InvalidId
from motor.motor_asyncio import AsyncIOMotorDatabase
import openpyxl
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from app.core.database import (
    DATASET_IMPORTS_COLLECTION_NAME,
    EMISSION_CALCULATIONS_COLLECTION_NAME,
    RECOMMENDATIONS_COLLECTION_NAME,
    THRESHOLD_CONFIGURATIONS_COLLECTION_NAME,
    USAGE_COLLECTION_NAME,
)
from app.schemas.auth import UserResponse
from app.services.dual_mode_service import (
    build_reporting_period_label,
    get_household_profile,
    get_organization_for_user,
)
from app.services.emission_registry_service import (
    classify_org_threshold,
    evaluate_household_benchmark,
    get_active_factors,
)


def compute_dataset_fingerprint(rows: List[Dict[str, Any]]) -> str:
    """Compute a deterministic SHA-256 fingerprint for normalized CSV rows."""
    canonical = sorted(
        (
            str(r.get("date", "")).strip(),
            round(float(r.get("electricity", 0.0)), 3),
            round(float(r.get("water", 0.0)), 3),
            round(float(r.get("fuel", 0.0)), 3),
            str(r.get("fuel_type", "petrol")).strip().lower(),
        )
        for r in rows
    )
    payload = json.dumps(canonical, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def suggest_reporting_period(dates: List[str]) -> Dict[str, str]:
    """Derive a suggested reporting period from sorted ISO dates."""
    if not dates:
        return {"reporting_frequency": "custom", "reporting_period": "", "start_date": "", "end_date": ""}
    start_d = min(dates)
    end_d = max(dates)
    from datetime import date as date_type

    span = (date_type.fromisoformat(end_d) - date_type.fromisoformat(start_d)).days + 1
    if start_d[:7] == end_d[:7]:
        freq = "monthly"
    elif 80 <= span <= 100:
        freq = "quarterly"
    elif span >= 350:
        freq = "annual"
    else:
        freq = "custom"
    return {
        "reporting_frequency": freq,
        "reporting_period": start_d[:7],
        "start_date": start_d,
        "end_date": end_d,
    }


def calculate_dataset_emissions_deterministic(
    rows: List[Dict[str, Any]],
    factors: Dict[str, float],
) -> Dict[str, Any]:
    """Compute full deterministic CO2e breakdown, daily trend, extremes & top 5 days."""
    elec_kwh = 0.0
    water_l = 0.0
    petrol_l = 0.0
    diesel_l = 0.0
    lpg_l = 0.0

    elec_present = False
    water_present = False
    petrol_present = False
    diesel_present = False
    lpg_present = False

    ef_elec = float(factors.get("electricity", 0.716))
    ef_water = float(factors.get("water", 0.0003))
    ef_petrol = float(factors.get("petrol", 2.31))
    ef_diesel = float(factors.get("diesel", 2.68))
    ef_lpg = float(factors.get("lpg", 1.51))

    daily_map: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {
            "electricity_kwh": 0.0,
            "water_litres": 0.0,
            "petrol_litres": 0.0,
            "diesel_litres": 0.0,
            "electricity_emissions_kg": 0.0,
            "water_emissions_kg": 0.0,
            "fuel_emissions_kg": 0.0,
            "total_emissions_kg": 0.0,
        }
    )

    for r in rows:
        d = str(r.get("date", "")).strip()
        if not d:
            continue
        e = r.get("electricity")
        w = r.get("water")
        f = r.get("fuel")
        ft = str(r.get("fuel_type") or "petrol").strip().lower()

        row_e_em = 0.0
        row_w_em = 0.0
        row_f_em = 0.0

        b = daily_map[d]
        if e is not None:
            e_val = max(0.0, float(e))
            elec_kwh += e_val
            if e_val > 0:
                elec_present = True
            row_e_em = e_val * ef_elec
            b["electricity_kwh"] += e_val
            b["electricity_emissions_kg"] += row_e_em

        if w is not None:
            w_val = max(0.0, float(w))
            water_l += w_val
            if w_val > 0:
                water_present = True
            row_w_em = w_val * ef_water
            b["water_litres"] += w_val
            b["water_emissions_kg"] += row_w_em

        if f is not None:
            f_val = max(0.0, float(f))
            if f_val > 0:
                if ft == "diesel":
                    diesel_l += f_val
                    diesel_present = True
                    row_f_em = f_val * ef_diesel
                    b["diesel_litres"] += f_val
                elif ft == "lpg":
                    lpg_l += f_val
                    lpg_present = True
                    row_f_em = f_val * ef_lpg
                else:
                    petrol_l += f_val
                    petrol_present = True
                    row_f_em = f_val * ef_petrol
            b["fuel_emissions_kg"] += row_f_em

        b["total_emissions_kg"] += row_e_em + row_w_em + row_f_em

    elec_em = round(elec_kwh * ef_elec, 3) if elec_present else None
    water_em = round(water_l * ef_water, 3) if water_present else None
    petrol_em = round(petrol_l * ef_petrol, 3) if petrol_present else None
    diesel_em = round(diesel_l * ef_diesel, 3) if diesel_present else None
    lpg_em = round(lpg_l * ef_lpg, 3) if lpg_present else None

    fuel_total_l = round(petrol_l + diesel_l + lpg_l, 3)
    fuel_em_sum = sum(x for x in (petrol_em, diesel_em, lpg_em) if x is not None)
    fuel_em = round(fuel_em_sum, 3) if (petrol_present or diesel_present or lpg_present) else None

    total_em = round(sum(x for x in (elec_em, water_em, fuel_em) if x is not None), 3)

    unavailable: List[str] = []
    if not elec_present:
        unavailable.append("electricity")
    if not water_present:
        unavailable.append("water")
    if not (petrol_present or diesel_present or lpg_present):
        unavailable.append("fuel")

    factors_used: Dict[str, float] = {}
    if elec_present:
        factors_used["electricity"] = ef_elec
    if water_present:
        factors_used["water"] = ef_water
    if petrol_present:
        factors_used["petrol"] = ef_petrol
    if diesel_present:
        factors_used["diesel"] = ef_diesel
    if lpg_present:
        factors_used["lpg"] = ef_lpg

    pct: Dict[str, float] = {}
    if total_em > 0:
        if elec_em is not None:
            pct["electricity"] = round((elec_em / total_em) * 100.0, 1)
        if water_em is not None:
            pct["water"] = round((water_em / total_em) * 100.0, 1)
        if fuel_em is not None:
            pct["fuel"] = round((fuel_em / total_em) * 100.0, 1)
        if petrol_em is not None:
            pct["petrol"] = round((petrol_em / total_em) * 100.0, 1)
        if diesel_em is not None:
            pct["diesel"] = round((diesel_em / total_em) * 100.0, 1)
        if lpg_em is not None:
            pct["lpg"] = round((lpg_em / total_em) * 100.0, 1)

    daily_trend = [
        {
            "date": k,
            **{mk: round(mv, 3) for mk, mv in v.items()},
        }
        for k, v in sorted(daily_map.items())
    ]

    unique_days = len(daily_trend)
    avg_daily = round(total_em / unique_days, 3) if unique_days > 0 else 0.0
    sorted_by_em = sorted(daily_trend, key=lambda x: x["total_emissions_kg"], reverse=True)
    highest_day = {"date": sorted_by_em[0]["date"], "total_emissions_kg": sorted_by_em[0]["total_emissions_kg"]} if sorted_by_em else None
    lowest_day = {"date": sorted_by_em[-1]["date"], "total_emissions_kg": sorted_by_em[-1]["total_emissions_kg"]} if sorted_by_em else None
    top_5 = [
        {"date": x["date"], "total_emissions_kg": x["total_emissions_kg"]}
        for x in sorted_by_em[:5]
    ]

    return {
        "record_count": len(rows),
        "unique_days": unique_days,
        "electricity_kwh": round(elec_kwh, 3) if elec_present else None,
        "water_litres": round(water_l, 3) if water_present else None,
        "petrol_litres": round(petrol_l, 3) if petrol_present else None,
        "diesel_litres": round(diesel_l, 3) if diesel_present else None,
        "lpg_litres": round(lpg_l, 3) if lpg_present else None,
        "fuel_litres": fuel_total_l if (petrol_present or diesel_present or lpg_present) else None,
        "electricity_emissions_kg": elec_em,
        "water_emissions_kg": water_em,
        "petrol_emissions_kg": petrol_em,
        "diesel_emissions_kg": diesel_em,
        "lpg_emissions_kg": lpg_em,
        "fuel_emissions_kg": fuel_em,
        "total_emissions_kg": total_em,
        "average_daily_emissions_kg": avg_daily,
        "highest_emission_day": highest_day,
        "lowest_emission_day": lowest_day,
        "top_5_highest_days": top_5,
        "daily_trend": daily_trend,
        "contribution_pct": pct,
        "unavailable_categories": unavailable,
        "factors_used": factors_used,
        "unit": "kg CO2e",
    }


async def classify_dataset_emissions(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    total_emissions_kg: float,
    reporting_period: str,
) -> Dict[str, Any]:
    """Strictly separate Organization threshold vs Household benchmark classification."""
    acct = user.account_type if user.account_type in ("organization", "household") else "household"
    if acct == "organization":
        org = await get_organization_for_user(database, user)
        threshold_val: Optional[float] = None
        if org:
            override = await database[THRESHOLD_CONFIGURATIONS_COLLECTION_NAME].find_one(
                {"organization_id": org["id"], "reporting_period": reporting_period},
                sort=[("created_at", -1)],
            )
            if override and override.get("monthly_threshold_kg_co2e") is not None:
                threshold_val = float(override["monthly_threshold_kg_co2e"])
            elif org.get("monthly_threshold_kg_co2e") is not None:
                threshold_val = float(org["monthly_threshold_kg_co2e"])

        raw_status, variance_pct = classify_org_threshold(total_emissions_kg, threshold_val)
        label_map = {
            "HIGH": "HIGH – Above threshold",
            "LOW": "LOW – Below threshold",
            "AT_THRESHOLD": "AT THRESHOLD",
            "NOT_CONFIGURED": "THRESHOLD NOT CONFIGURED",
        }
        return {
            "account_type": "organization",
            "organization_id": org["id"] if org else None,
            "threshold_kg_co2e": threshold_val,
            "threshold_status": raw_status,
            "threshold_variance_pct": variance_pct,
            "benchmark_status": None,
            "benchmark_details": None,
            "classification_label": label_map.get(raw_status, "THRESHOLD NOT CONFIGURED"),
        }

    hh = await get_household_profile(database, user.id)
    bm_status, bm_details = await evaluate_household_benchmark(
        database=database,
        total_emissions_kg=total_emissions_kg,
        location=hh.get("location") if hh else None,
        members_count=hh.get("members_count") if hh else None,
        reporting_period=reporting_period,
    )
    bm_map = {
        "Above Benchmark": "ABOVE EXPECTED RANGE",
        "Below Benchmark": "BELOW EXPECTED RANGE",
        "Within Expected Range": "WITHIN EXPECTED RANGE",
        "Insufficient Benchmark Data": "INSUFFICIENT BENCHMARK DATA",
    }
    return {
        "account_type": "household",
        "organization_id": None,
        "threshold_kg_co2e": None,
        "threshold_status": None,
        "threshold_variance_pct": None,
        "benchmark_status": bm_status,
        "benchmark_details": bm_details,
        "classification_label": bm_map.get(bm_status, "INSUFFICIENT BENCHMARK DATA"),
    }


async def persist_dataset_analysis(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    dataset_id: str,
    original_filename: str,
    rows: List[Dict[str, Any]],
    reporting_frequency: str,
    reporting_period: str,
    start_date: str,
    end_date: str,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Compute, classify, and persist an individual dataset emission calculation."""
    now = now or datetime.now(timezone.utc)
    factor_version, factors = await get_active_factors(database)
    math_res = calculate_dataset_emissions_deterministic(rows, factors)
    cls_res = await classify_dataset_emissions(
        database=database,
        user=user,
        total_emissions_kg=math_res["total_emissions_kg"],
        reporting_period=reporting_period,
    )
    rep_label = build_reporting_period_label(reporting_frequency, reporting_period, start_date, end_date)

    record = {
        "source_type": "dataset_import",
        "dataset_id": dataset_id,
        "user_id": user.id,
        "organization_id": cls_res["organization_id"],
        "account_type": cls_res["account_type"],
        "original_filename": original_filename,
        "reporting_frequency": reporting_frequency,
        "reporting_period": reporting_period,
        "start_date": start_date,
        "end_date": end_date,
        "reporting_label": rep_label,
        "factor_version": factor_version,
        "classification_status": cls_res["classification_label"],
        "threshold_kg_co2e": cls_res["threshold_kg_co2e"],
        "threshold_status": cls_res["threshold_status"],
        "threshold_variance_pct": cls_res["threshold_variance_pct"],
        "benchmark_status": cls_res["benchmark_status"],
        "benchmark_details": cls_res["benchmark_details"],
        **math_res,
        "updated_at": now,
    }

    existing_doc = await database[EMISSION_CALCULATIONS_COLLECTION_NAME].find_one(
        {"dataset_id": dataset_id, "source_type": "dataset_import"}
    )
    if existing_doc:
        await database[EMISSION_CALCULATIONS_COLLECTION_NAME].update_one(
            {"_id": existing_doc["_id"]},
            {"$set": record},
        )
        saved = await database[EMISSION_CALCULATIONS_COLLECTION_NAME].find_one(
            {"_id": existing_doc["_id"]}
        )
    else:
        record["created_at"] = now
        ins = await database[EMISSION_CALCULATIONS_COLLECTION_NAME].insert_one(record)
        saved = await database[EMISSION_CALCULATIONS_COLLECTION_NAME].find_one(
            {"_id": ins.inserted_id}
        )
    saved["id"] = str(saved.pop("_id"))

    # Attach compact summary onto dataset_imports document for fast history tables
    await database[DATASET_IMPORTS_COLLECTION_NAME].update_one(
        {"_id": ObjectId(dataset_id)},
        {
            "$set": {
                "analysis_id": saved["id"],
                "total_emissions_kg": saved["total_emissions_kg"],
                "classification_status": saved["classification_status"],
                "factor_version": factor_version,
                "reporting_frequency": reporting_frequency,
                "reporting_period": reporting_period,
                "start_date": start_date,
                "end_date": end_date,
                "reporting_label": rep_label,
            }
        },
    )
    return saved


async def get_or_build_dataset_analysis(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    dataset_id: str,
) -> Dict[str, Any]:
    """Fetch stored analysis by dataset_id; lazily computes from linked usage_records for legacy imports."""
    try:
        oid = ObjectId(dataset_id)
    except (InvalidId, TypeError) as exc:
        raise LookupError("Dataset not found.") from exc

    imp = await database[DATASET_IMPORTS_COLLECTION_NAME].find_one({"_id": oid})
    if not imp:
        raise LookupError("Dataset not found.")
    if imp["user_id"] != user.id:
        raise PermissionError("You do not have permission to view this dataset analysis.")

    existing = await database[EMISSION_CALCULATIONS_COLLECTION_NAME].find_one(
        {"dataset_id": dataset_id, "source_type": "dataset_import"}
    )
    if existing:
        existing["id"] = str(existing.pop("_id"))
    else:
        # Backward compatibility for legacy imports (like already-uploaded ecopulse_consumption_cleaned!)
        recs = await database[USAGE_COLLECTION_NAME].find({"dataset_import_id": dataset_id}).to_list(length=2000)
        if not recs and imp.get("created_at"):
            recs = await database[USAGE_COLLECTION_NAME].find(
                {
                    "user_id": user.id,
                    "dataset_name": imp.get("dataset_name"),
                    "created_at": imp["created_at"],
                }
            ).to_list(length=2000)
        if not recs and imp.get("date_coverage_start") and imp.get("date_coverage_end"):
            limit_n = int(imp.get("valid_records") or 500)
            recs = (
                await database[USAGE_COLLECTION_NAME]
                .find(
                    {
                        "user_id": user.id,
                        "dataset_name": imp.get("dataset_name"),
                        "date": {
                            "$gte": imp["date_coverage_start"],
                            "$lte": imp["date_coverage_end"],
                        },
                    }
                )
                .sort([("date", 1)])
                .to_list(length=limit_n)
            )
        if not recs:
            raise ValueError("No imported records found for this dataset.")

        dates = sorted(str(r["date"]) for r in recs if r.get("date"))
        suggested = suggest_reporting_period(dates)
        existing = await persist_dataset_analysis(
            database=database,
            user=user,
            dataset_id=dataset_id,
            original_filename=imp.get("original_filename") or imp.get("dataset_name") or "dataset.csv",
            rows=recs,
            reporting_frequency=imp.get("reporting_frequency") or suggested["reporting_frequency"],
            reporting_period=imp.get("reporting_period") or suggested["reporting_period"],
            start_date=imp.get("start_date") or suggested["start_date"],
            end_date=imp.get("end_date") or suggested["end_date"],
        )

    rec_doc = await database[RECOMMENDATIONS_COLLECTION_NAME].find_one(
        {"dataset_id": dataset_id},
        sort=[("created_at", -1)],
    )
    if rec_doc:
        rec_doc["id"] = str(rec_doc.pop("_id"))

    imp_out = dict(imp)
    imp_out["id"] = str(imp_out.pop("_id"))
    return {"dataset": imp_out, "analysis": existing, "recommendations": rec_doc}


async def generate_dataset_recommendations(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    dataset_id: str,
) -> Dict[str, Any]:
    """Generate live Groq AI recommendations strictly grounded in this dataset's calculated CO2e."""
    detail = await get_or_build_dataset_analysis(database, user, dataset_id)
    a = detail["analysis"]
    from app.services.recommendation_service import (
        RecommendationConfigError,
        call_groq_llm,
        is_groq_api_key_configured,
        parse_llm_response,
    )
    from app.core.config import get_settings

    settings = get_settings()
    if not is_groq_api_key_configured(settings.groq_api_key):
        raise RecommendationConfigError("Groq API key is not configured.")

    system_prompt = (
        "You are EcoPulse's sustainability advisor. Analyze the EXACT deterministic carbon "
        "calculation for this single uploaded CSV dataset and return valid JSON ONLY.\n"
        "Strict rules:\n"
        "1. NEVER invent or alter emission numbers, factors, or thresholds.\n"
        "2. Distinguish measured consumption from estimated benefits (never guaranteed savings).\n"
        "3. Return JSON with keys: 'summary', 'top_actions' (3 items), 'recommendations' (5-7 items "
        "covering electricity, water, fuel, waste, lifestyle).\n"
        "4. Each item: title, description, category, priority (High/Medium/Low), expected_benefit, action_steps (2-4 steps)."
    )
    payload = {
        "filename": a.get("original_filename"),
        "account_type": a.get("account_type"),
        "reporting_label": a.get("reporting_label"),
        "record_count": a.get("record_count"),
        "total_emissions_kg": a.get("total_emissions_kg"),
        "average_daily_emissions_kg": a.get("average_daily_emissions_kg"),
        "electricity_emissions_kg": a.get("electricity_emissions_kg"),
        "water_emissions_kg": a.get("water_emissions_kg"),
        "fuel_emissions_kg": a.get("fuel_emissions_kg"),
        "contribution_pct": a.get("contribution_pct"),
        "highest_emission_day": a.get("highest_emission_day"),
        "classification_status": a.get("classification_status"),
        "factor_version": a.get("factor_version"),
    }
    raw, model_used = await call_groq_llm(
        system_prompt,
        "Generate targeted sustainability recommendations for this dataset:\n" + json.dumps(payload, indent=2),
    )
    summary, top_actions, recommendations = parse_llm_response(raw)
    now = datetime.now(timezone.utc)
    rec_doc = {
        "user_id": user.id,
        "dataset_id": dataset_id,
        "reporting_period": a.get("reporting_period"),
        "model": model_used,
        "summary": summary,
        "top_actions": [i.model_dump() for i in top_actions],
        "recommendations": [i.model_dump() for i in recommendations],
        "analysis": {
            "record_count": int(a.get("record_count") or 0),
            "date_range_start": a.get("start_date"),
            "date_range_end": a.get("end_date"),
            "total_electricity": float(a.get("electricity_kwh") or 0.0),
            "total_water": float(a.get("water_litres") or 0.0),
            "total_fuel": float(a.get("fuel_litres") or 0.0),
            "total_emissions": float(a.get("total_emissions_kg") or 0.0),
            "avg_electricity": round(float(a.get("electricity_kwh") or 0.0) / max(1, int(a.get("unique_days") or 1)), 3),
            "avg_water": round(float(a.get("water_litres") or 0.0) / max(1, int(a.get("unique_days") or 1)), 3),
            "avg_fuel": round(float(a.get("fuel_litres") or 0.0) / max(1, int(a.get("unique_days") or 1)), 3),
            "avg_emissions": float(a.get("average_daily_emissions_kg") or 0.0),
            "emission_shares": {k: float(v) for k, v in (a.get("contribution_pct") or {}).items()},
            "fuel_types_used": [k for k in ("petrol", "diesel", "lpg") if a.get(f"{k}_litres")],
            "trend": "insufficient_data",
            "high_usage_alerts": [],
            "unit": "kg CO2e",
        },
        "created_at": now,
    }
    res = await database[RECOMMENDATIONS_COLLECTION_NAME].insert_one(rec_doc)
    rec_doc["id"] = str(res.inserted_id)
    rec_doc.pop("_id", None)
    return rec_doc


def _safe_xml(val: Any) -> str:
    text = str(val if val is not None else "-").replace("\u2082", "2").replace("\u2013", "-").replace("\u2014", "-")
    return escape(text)


async def export_dataset_analysis_excel(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    dataset_id: str,
) -> Tuple[str, bytes]:
    detail = await get_or_build_dataset_analysis(database, user, dataset_id)
    a = detail["analysis"]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dataset Summary"
    fill = PatternFill(start_color="0C512F", end_color="0C512F", fill_type="solid")
    font_w = Font(color="FFFFFF", bold=True)

    ws.append([f"EcoPulse Dataset Carbon Analysis - {a.get('original_filename')}"])
    ws["A1"].font = Font(bold=True, size=14, color="0C512F")
    for k, v in [
        ("Dataset ID", a.get("dataset_id")),
        ("Account Type", str(a.get("account_type")).title()),
        ("Reporting Period", a.get("reporting_label")),
        ("Date Range", f"{a.get('start_date')} to {a.get('end_date')}"),
        ("Imported Records", a.get("record_count")),
        ("Total CO2e (kg)", a.get("total_emissions_kg")),
        ("Average Daily CO2e (kg)", a.get("average_daily_emissions_kg")),
        ("Classification Status", a.get("classification_status")),
        ("Emission Factor Version", a.get("factor_version")),
    ]:
        ws.append([k, v])

    ws.append([])
    ws.append(["Category", "Consumption", "CO2e (kg)", "Share (%)"])
    hr = ws.max_row
    for ci in range(1, 5):
        ws.cell(hr, ci).fill = fill
        ws.cell(hr, ci).font = font_w

    pct = a.get("contribution_pct") or {}
    for label, qty, em, share in [
        ("Electricity (kWh)", a.get("electricity_kwh"), a.get("electricity_emissions_kg"), pct.get("electricity")),
        ("Water (Litres)", a.get("water_litres"), a.get("water_emissions_kg"), pct.get("water")),
        ("Petrol (Litres)", a.get("petrol_litres"), a.get("petrol_emissions_kg"), pct.get("petrol")),
        ("Diesel (Litres)", a.get("diesel_litres"), a.get("diesel_emissions_kg"), pct.get("diesel")),
    ]:
        ws.append([
            label,
            qty if qty is not None else "Unavailable",
            em if em is not None else "Unavailable",
            f"{share}%" if share is not None else "Unavailable",
        ])

    ws2 = wb.create_sheet("Daily Emissions")
    ws2.append(["Date", "Electricity CO2e (kg)", "Water CO2e (kg)", "Fuel CO2e (kg)", "Total CO2e (kg)"])
    for ci in range(1, 6):
        ws2.cell(1, ci).fill = fill
        ws2.cell(1, ci).font = font_w
    for d in a.get("daily_trend", []):
        ws2.append([d["date"], d["electricity_emissions_kg"], d["water_emissions_kg"], d["fuel_emissions_kg"], d["total_emissions_kg"]])

    buf = io.BytesIO()
    wb.save(buf)
    return f"ecopulse_dataset_{dataset_id[-6:]}.xlsx", buf.getvalue()


async def export_dataset_analysis_pdf(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    dataset_id: str,
) -> Tuple[str, bytes]:
    detail = await get_or_build_dataset_analysis(database, user, dataset_id)
    a = detail["analysis"]
    rec_doc = detail.get("recommendations")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("DH1", parent=styles["Heading1"], textColor=colors.HexColor("#0c512f"), fontSize=16, spaceAfter=6)
    h2 = ParagraphStyle("DH2", parent=styles["Heading2"], textColor=colors.HexColor("#168d48"), fontSize=12, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("DBody", parent=styles["Normal"], fontSize=9.2, leading=13)

    story: List[Any] = [
        Paragraph(_safe_xml(f"Dataset Carbon Analysis: {a.get('original_filename')}"), h1),
        Paragraph(_safe_xml(f"Dataset ID: {a.get('dataset_id')} | Period: {a.get('reporting_label')} ({a.get('start_date')} to {a.get('end_date')})"), body),
        Paragraph(_safe_xml(f"Records: {a.get('record_count')} | Total CO2e: {a.get('total_emissions_kg')} kg | Avg/Day: {a.get('average_daily_emissions_kg')} kg"), body),
        Paragraph(_safe_xml(f"Status: {a.get('classification_status')} | Factor Version: {a.get('factor_version')}"), body),
        Spacer(1, 8),
        Paragraph("Emissions Breakdown", h2),
    ]

    pct = a.get("contribution_pct") or {}
    t_rows = [
        ["Category", "Consumption", "Emissions (kg CO2e)", "Share (%)"],
        ["Electricity", _safe_xml(a.get("electricity_kwh") if a.get("electricity_kwh") is not None else "Unavailable"), _safe_xml(a.get("electricity_emissions_kg") if a.get("electricity_emissions_kg") is not None else "Unavailable"), _safe_xml(f"{pct['electricity']}%" if pct.get("electricity") is not None else "Unavailable")],
        ["Water", _safe_xml(a.get("water_litres") if a.get("water_litres") is not None else "Unavailable"), _safe_xml(a.get("water_emissions_kg") if a.get("water_emissions_kg") is not None else "Unavailable"), _safe_xml(f"{pct['water']}%" if pct.get("water") is not None else "Unavailable")],
        ["Fuel (Total)", _safe_xml(a.get("fuel_litres") if a.get("fuel_litres") is not None else "Unavailable"), _safe_xml(a.get("fuel_emissions_kg") if a.get("fuel_emissions_kg") is not None else "Unavailable"), _safe_xml(f"{pct['fuel']}%" if pct.get("fuel") is not None else "Unavailable")],
        ["Total CO2e", "-", _safe_xml(a.get("total_emissions_kg")), "100%"],
    ]
    tbl = Table(t_rows, colWidths=[45 * mm, 45 * mm, 50 * mm, 35 * mm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0c512f")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#effbf3")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d1e7d8")),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tbl)

    top5 = a.get("top_5_highest_days") or []
    if top5:
        story.append(Paragraph("Top 5 Highest-Emission Days", h2))
        t5_rows = [["Date", "Total Emissions (kg CO2e)"]] + [[x["date"], str(x["total_emissions_kg"])] for x in top5]
        t5 = Table(t5_rows, colWidths=[60 * mm, 60 * mm])
        t5.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#168d48")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1e7d8")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t5)

    if rec_doc and rec_doc.get("recommendations"):
        story.append(Paragraph("AI Sustainability Recommendations", h2))
        for r in rec_doc["recommendations"][:6]:
            story.append(Paragraph(f"<b>[{_safe_xml(r.get('priority'))}] {_safe_xml(r.get('title'))}</b>: {_safe_xml(r.get('description'))}", body))
            story.append(Spacer(1, 2))

    doc.build(story)
    return f"ecopulse_dataset_{dataset_id[-6:]}.pdf", buf.getvalue()
