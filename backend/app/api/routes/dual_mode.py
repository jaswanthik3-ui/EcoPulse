"""API routes for Organization & Household dual-mode carbon intelligence platform."""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
import io
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError

from app.core.security import get_current_user, require_database
from app.schemas.auth import UserResponse
from app.schemas.dual_mode import (
    CreateWorkspaceRequest,
    DocumentConfirmRequest,
    HouseholdProfileUpsertRequest,
    ManualHouseholdEntryRequest,
    OrganizationUpsertRequest,
    OrgMemberRequest,
    SwitchWorkspaceRequest,
    ThresholdUpdateRequest,
)
from app.services.document_extraction_service import MAX_UPLOAD_BYTES
from app.services.dual_mode_report_service import (
    build_dual_mode_excel,
    build_dual_mode_pdf,
    build_single_document_excel,
    build_single_document_pdf,
)
from app.services.dual_mode_service import (
    add_org_member,
    confirm_document_and_calculate,
    create_manual_household_report,
    create_user_workspace,
    ensure_user_workspaces,
    generate_document_recommendations,
    get_document_detail,
    get_emissions_overview,
    get_household_profile,
    get_organization_for_user,
    get_threshold_with_history,
    list_documents,
    process_and_stage_document,
    remove_org_member,
    switch_user_workspace,
    update_org_threshold,
    upsert_household_profile,
    upsert_organization,
)
from app.services.emission_registry_service import ensure_factor_registry

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Organization & Household"])


# ---------------------------------------------------------------------------
# Emission Factor Registry
# ---------------------------------------------------------------------------

@router.get("/emission-factors")
async def list_emission_factors(
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Return the versioned configurable emission factor registry."""
    try:
        factors = await ensure_factor_registry(database)
        return {"factors": factors}
    except PyMongoError as exc:
        logger.error("Failed to fetch emission factors: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Unable to retrieve emission factor registry.")


# ---------------------------------------------------------------------------
# Organization Endpoints
# ---------------------------------------------------------------------------

@router.post("/organizations", status_code=status.HTTP_201_CREATED)
async def create_or_update_organization(
    payload: OrganizationUpsertRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    try:
        return await upsert_organization(database, current_user, payload)
    except PyMongoError as exc:
        logger.error("Failed to save organization: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Unable to save organization profile.")


@router.get("/organizations/me")
async def get_my_organization(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    org = await get_organization_for_user(database, current_user)
    if not org:
        raise HTTPException(status_code=404, detail="Organization profile not configured yet.")
    return org


@router.put("/organizations/me")
async def update_my_organization(
    payload: OrganizationUpsertRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    try:
        return await upsert_organization(database, current_user, payload)
    except PyMongoError as exc:
        logger.error("Failed to update organization: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Unable to update organization profile.")


@router.get("/organizations/threshold")
async def read_org_threshold(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    org = await get_organization_for_user(database, current_user)
    if not org:
        raise HTTPException(status_code=404, detail="Create your organization profile first.")
    return await get_threshold_with_history(database, org["id"])


@router.put("/organizations/threshold")
async def write_org_threshold(
    payload: ThresholdUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    org = await get_organization_for_user(database, current_user)
    if not org:
        raise HTTPException(status_code=404, detail="Create your organization profile first.")
    try:
        return await update_org_threshold(database, current_user, org, payload)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/organizations/upload-report", status_code=status.HTTP_201_CREATED)
async def upload_organization_report(
    file: UploadFile = File(...),
    reporting_period: Optional[str] = Form(default=None),
    reporting_frequency: str = Form(default="monthly"),
    start_date: Optional[str] = Form(default=None),
    end_date: Optional[str] = Form(default=None),
    document_role: str = Form(default="primary_report"),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    org = await get_organization_for_user(database, current_user)
    if not org:
        raise HTTPException(
            status_code=400,
            detail="Please complete your Organization Profile before uploading monthly reports.",
        )

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 10 MB limit.")

    safe_role = document_role if document_role in ("primary_report", "supporting_document") else "primary_report"
    safe_freq = reporting_frequency if reporting_frequency in ("monthly", "quarterly", "annual", "custom") else "monthly"

    try:
        return await process_and_stage_document(
            database=database,
            user=current_user,
            account_type="organization",
            filename=file.filename or "report",
            mime_type=file.content_type or "application/octet-stream",
            content=content,
            organization_id=org["id"],
            reporting_period_override=(reporting_period or "").strip() or None,
            reporting_frequency=safe_freq,
            start_date=(start_date or "").strip() or None,
            end_date=(end_date or "").strip() or None,
            document_role=safe_role,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Org report extraction error: %s", type(exc).__name__)
        raise HTTPException(status_code=422, detail="Unable to parse uploaded report file.")


@router.post("/organizations/members")
async def add_organization_member(
    payload: OrgMemberRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    org = await get_organization_for_user(database, current_user)
    if not org:
        raise HTTPException(status_code=404, detail="Create your organization profile first.")
    try:
        return await add_org_member(database, current_user, org, payload.email, payload.role)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/organizations/members/{member_email}")
async def remove_organization_member(
    member_email: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    org = await get_organization_for_user(database, current_user)
    if not org:
        raise HTTPException(status_code=404, detail="Create your organization profile first.")
    try:
        return await remove_org_member(database, current_user, org, member_email)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/organizations/reports")
async def list_organization_reports(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    org = await get_organization_for_user(database, current_user)
    if not org:
        return {"documents": []}
    docs = await list_documents(
        database=database,
        user=current_user,
        account_type="organization",
        organization_id=org["id"],
    )
    return {"documents": docs}


@router.get("/organizations/emissions")
async def get_organization_emissions(
    group_by: str = Query(default="monthly", pattern="^(monthly|quarterly|yearly)$"),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    org = await get_organization_for_user(database, current_user)
    overview = await get_emissions_overview(
        database=database,
        user=current_user,
        account_type="organization",
        organization_id=org["id"] if org else None,
        group_by=group_by,
    )
    overview["organization"] = org
    overview["threshold_configured"] = bool(org and org.get("monthly_threshold_kg_co2e"))
    return overview


# ---------------------------------------------------------------------------
# Household Endpoints
# ---------------------------------------------------------------------------

@router.post("/household/profile", status_code=status.HTTP_201_CREATED)
async def create_household_profile(
    payload: HouseholdProfileUpsertRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    return await upsert_household_profile(database, current_user.id, payload)


@router.get("/household/profile")
async def read_household_profile(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    hh = await get_household_profile(database, current_user.id)
    if not hh:
        raise HTTPException(status_code=404, detail="Household profile not configured yet.")
    return hh


@router.put("/household/profile")
async def update_household_profile(
    payload: HouseholdProfileUpsertRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    return await upsert_household_profile(database, current_user.id, payload)


@router.post("/household/upload-bill", status_code=status.HTTP_201_CREATED)
async def upload_household_bill(
    file: UploadFile = File(...),
    reporting_period: Optional[str] = Form(default=None),
    reporting_frequency: str = Form(default="monthly"),
    start_date: Optional[str] = Form(default=None),
    end_date: Optional[str] = Form(default=None),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 10 MB limit.")

    safe_freq = reporting_frequency if reporting_frequency in ("monthly", "quarterly", "annual", "custom") else "monthly"

    try:
        return await process_and_stage_document(
            database=database,
            user=current_user,
            account_type="household",
            filename=file.filename or "utility_bill",
            mime_type=file.content_type or "application/octet-stream",
            content=content,
            organization_id=None,
            reporting_period_override=(reporting_period or "").strip() or None,
            reporting_frequency=safe_freq,
            start_date=(start_date or "").strip() or None,
            end_date=(end_date or "").strip() or None,
            document_role="primary_report",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Household bill extraction error: %s", type(exc).__name__)
        raise HTTPException(status_code=422, detail="Unable to parse uploaded utility bill.")


@router.post("/household/manual-entry", status_code=status.HTTP_201_CREATED)
async def submit_household_manual_entry(
    payload: ManualHouseholdEntryRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    try:
        return await create_manual_household_report(database, current_user, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/household/bills")
async def list_household_bills(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    docs = await list_documents(
        database=database,
        user=current_user,
        account_type="household",
        organization_id=None,
    )
    return {"documents": docs}


@router.get("/household/emissions")
async def get_household_emissions(
    group_by: str = Query(default="monthly", pattern="^(monthly|quarterly|yearly)$"),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    hh = await get_household_profile(database, current_user.id)
    overview = await get_emissions_overview(
        database=database,
        user=current_user,
        account_type="household",
        organization_id=None,
        group_by=group_by,
    )
    overview["household_profile"] = hh
    return overview


# ---------------------------------------------------------------------------
# Shared Document Confirmation, Emissions History & Exports
# ---------------------------------------------------------------------------

@router.get("/documents/{document_id}")
async def read_document_detail(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Return full individual report analysis strictly by document_id."""
    try:
        return await get_document_detail(database, current_user, document_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/documents/{document_id}/confirm")
async def confirm_document(
    document_id: str,
    payload: DocumentConfirmRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Confirm extracted consumption (with corrections) and compute deterministic CO2e."""
    try:
        return await confirm_document_and_calculate(database, current_user, document_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/documents/{document_id}/recommendations", status_code=status.HTTP_201_CREATED)
async def create_document_recommendations(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    try:
        return await generate_document_recommendations(database, current_user, document_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Document recommendation error: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Unable to generate AI recommendations for this report.")


@router.get("/documents/{document_id}/export-pdf")
async def export_single_document_pdf(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> StreamingResponse:
    try:
        filename, pdf_bytes = await build_single_document_pdf(database, current_user, document_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Report-Filename": filename},
    )


@router.get("/documents/{document_id}/export-excel")
async def export_single_document_excel(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> StreamingResponse:
    try:
        filename, xlsx_bytes = await build_single_document_excel(database, current_user, document_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Report-Filename": filename},
    )


# ---------------------------------------------------------------------------
# Multi-Workspace Endpoints (One Auth System, Isolated Workspaces)
# ---------------------------------------------------------------------------

@router.get("/workspaces")
async def list_workspaces(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    workspaces = await ensure_user_workspaces(database, current_user)
    return {"workspaces": workspaces}


@router.post("/workspaces", status_code=status.HTTP_201_CREATED)
async def add_workspace(
    payload: CreateWorkspaceRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    ws = await create_user_workspace(database, current_user, payload.account_type, payload.label)
    return ws


@router.put("/workspaces/switch")
async def switch_workspace(
    payload: SwitchWorkspaceRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    try:
        return await switch_user_workspace(database, current_user, payload.workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/emissions/history")
async def get_shared_emissions_history(
    group_by: str = Query(default="monthly", pattern="^(monthly|quarterly|yearly)$"),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    account_type = current_user.account_type or "household"
    org = await get_organization_for_user(database, current_user) if account_type == "organization" else None
    return await get_emissions_overview(
        database=database,
        user=current_user,
        account_type=account_type,
        organization_id=org["id"] if org else None,
        group_by=group_by,
    )


@router.get("/emissions/summary")
async def get_shared_emissions_summary(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    account_type = current_user.account_type or "household"
    org = await get_organization_for_user(database, current_user) if account_type == "organization" else None
    overview = await get_emissions_overview(
        database=database,
        user=current_user,
        account_type=account_type,
        organization_id=org["id"] if org else None,
        group_by="monthly",
    )
    return {
        "account_type": account_type,
        "latest": overview.get("latest"),
        "comparison": overview.get("comparison"),
        "total_calculations": overview.get("total_calculations", 0),
    }


@router.get("/reports/export-excel")
async def export_dual_mode_excel_report(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> StreamingResponse:
    account_type = current_user.account_type or "household"
    xlsx_bytes = await build_dual_mode_excel(database, current_user, account_type)
    filename = f"ecopulse_{account_type}_emissions.xlsx"
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Report-Filename": filename,
        },
    )


@router.post("/reports/generate-account-pdf")
async def export_dual_mode_pdf_report(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> StreamingResponse:
    account_type = current_user.account_type or "household"
    pdf_bytes = await build_dual_mode_pdf(database, current_user, account_type)
    filename = f"ecopulse_{account_type}_report.pdf"
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Report-Filename": filename,
        },
    )
