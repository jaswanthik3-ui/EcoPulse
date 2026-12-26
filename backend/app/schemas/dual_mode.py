"""Pydantic schemas for dual-mode Organization & Household carbon intelligence."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

OrgType = Literal[
    "college_university",
    "school",
    "hospital",
    "it_company",
    "factory",
    "corporate_office",
    "other",
]
OccupantLabel = Literal["employees", "students", "occupants"]
SupportedFuelType = Literal["petrol", "diesel", "lpg"]
ThresholdStatus = Literal["LOW", "AT_THRESHOLD", "HIGH", "NOT_CONFIGURED"]
BenchmarkStatus = Literal[
    "Below Benchmark",
    "Above Benchmark",
    "Within Expected Range",
    "Insufficient Benchmark Data",
]
ConfidenceLevel = Literal["high", "medium", "low"]
ReportingFrequency = Literal["monthly", "quarterly", "annual", "custom"]
DocumentRole = Literal["primary_report", "supporting_document"]
MemberRole = Literal["owner", "admin", "member"]


class CreateWorkspaceRequest(BaseModel):
    account_type: Literal["organization", "household"]
    label: str = Field(min_length=2, max_length=100)


class SwitchWorkspaceRequest(BaseModel):
    workspace_id: str = Field(min_length=1, max_length=100)


class OrgMemberRequest(BaseModel):
    email: str = Field(min_length=5, max_length=160)
    role: Literal["admin", "member"] = "member"


class ManualHouseholdEntryRequest(BaseModel):
    reporting_frequency: ReportingFrequency = "monthly"
    reporting_period: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    start_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    electricity_kwh: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    water_litres: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    fuel_litres: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    fuel_type: Optional[SupportedFuelType] = None
    notes: str = Field(default="", max_length=500)


# ---------------------------------------------------------------------------
# Emission Factor Registry
# ---------------------------------------------------------------------------

class EmissionFactorEntry(BaseModel):
    resource_type: str
    unit: str
    emission_factor: float = Field(gt=0)
    emission_factor_unit: str
    geographic_applicability: str
    source_reference: str
    version: str
    effective_date: str
    is_provisional: bool = True


# ---------------------------------------------------------------------------
# Organization Profile & Threshold
# ---------------------------------------------------------------------------

class OrganizationUpsertRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    organization_type: OrgType = "other"
    location: str = Field(min_length=2, max_length=160)
    occupants_count: int = Field(gt=0, le=1_000_000)
    occupant_label: OccupantLabel = "employees"
    building_area_sqm: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    reporting_frequency: ReportingFrequency = "monthly"
    reporting_period: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    threshold_period: Literal["monthly", "annual"] = "monthly"
    monthly_threshold_kg_co2e: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    threshold_notes: str = Field(default="", max_length=500)

    @field_validator("name", "location", "threshold_notes")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class ThresholdUpdateRequest(BaseModel):
    monthly_threshold_kg_co2e: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    reporting_period: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    explanation: str = Field(default="", max_length=500)

    @field_validator("explanation")
    @classmethod
    def strip_explanation(cls, value: str) -> str:
        return value.strip()


class ThresholdConfigResponse(BaseModel):
    id: Optional[str] = None
    organization_id: str
    monthly_threshold_kg_co2e: Optional[float] = None
    reporting_period: Optional[str] = None
    explanation: str = ""
    updated_by: Optional[str] = None
    created_at: Optional[datetime] = None


class OrganizationResponse(BaseModel):
    id: str
    owner_user_id: str
    admin_email: str
    name: str
    organization_type: str
    location: str
    occupants_count: int
    occupant_label: str
    building_area_sqm: Optional[float] = None
    reporting_period: Optional[str] = None
    monthly_threshold_kg_co2e: Optional[float] = None
    threshold_notes: str = ""
    authorized_members: List[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Household Profile
# ---------------------------------------------------------------------------

class HouseholdProfileUpsertRequest(BaseModel):
    location: str = Field(min_length=2, max_length=160)
    members_count: int = Field(gt=0, le=50)
    house_type: Optional[str] = Field(default="", max_length=80)
    house_area_sqm: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    reporting_period: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")

    @field_validator("location", "house_type")
    @classmethod
    def strip_hh_text(cls, value: Optional[str]) -> str:
        return (value or "").strip()


class HouseholdProfileResponse(BaseModel):
    id: str
    user_id: str
    location: str
    members_count: int
    house_type: str = ""
    reporting_period: Optional[str] = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Uploaded Document & Extraction Confirmation
# ---------------------------------------------------------------------------

class ExtractedConsumptionValues(BaseModel):
    reporting_period: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    electricity_kwh: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    water_litres: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    fuel_litres: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    fuel_type: Optional[SupportedFuelType] = None
    bill_issue_date: Optional[str] = Field(default=None, max_length=40)
    utility_provider: Optional[str] = Field(default=None, max_length=120)
    billing_amount_detected: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    notes: str = Field(default="", max_length=500)


class DocumentConfirmRequest(BaseModel):
    reporting_period: str = Field(pattern=r"^\d{4}-\d{2}$")
    reporting_frequency: ReportingFrequency = "monthly"
    start_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    document_role: DocumentRole = "primary_report"
    electricity_kwh: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    water_litres: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    fuel_litres: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    fuel_type: Optional[SupportedFuelType] = None
    notes: str = Field(default="", max_length=500)
    recalculate: bool = False

    @field_validator("notes")
    @classmethod
    def strip_notes(cls, value: str) -> str:
        return value.strip()


class UploadedDocumentResponse(BaseModel):
    id: str
    user_id: str
    organization_id: Optional[str] = None
    account_type: Literal["organization", "household"]
    filename: str
    file_type: str
    mime_type: str
    size_bytes: int
    extraction_method: str
    confidence: ConfidenceLevel
    validation_status: Literal["pending_confirmation", "confirmed", "needs_manual_input"]
    duplicate_warning: bool = False
    warnings: List[str] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)
    extracted_values: Dict[str, Any] = Field(default_factory=dict)
    confirmed_values: Optional[Dict[str, Any]] = None
    reporting_period: Optional[str] = None
    row_count_detected: int = 0
    calculation_id: Optional[str] = None
    calculation_summary: Optional[Dict[str, Any]] = None
    created_at: datetime
    confirmed_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Emission Calculations & Summary Responses
# ---------------------------------------------------------------------------

class EmissionCalculationResult(BaseModel):
    id: str
    user_id: str
    organization_id: Optional[str] = None
    account_type: Literal["organization", "household"]
    document_id: Optional[str] = None
    reporting_period: str
    electricity_kwh: Optional[float] = None
    water_litres: Optional[float] = None
    fuel_litres: Optional[float] = None
    fuel_type: Optional[str] = None
    electricity_emissions_kg: Optional[float] = None
    water_emissions_kg: Optional[float] = None
    fuel_emissions_kg: Optional[float] = None
    total_emissions_kg: float
    unit: str = "kg CO2e"
    contribution_pct: Dict[str, float] = Field(default_factory=dict)
    unavailable_categories: List[str] = Field(default_factory=list)
    factor_version: str
    factors_used: Dict[str, float] = Field(default_factory=dict)
    threshold_kg_co2e: Optional[float] = None
    threshold_status: Optional[ThresholdStatus] = None
    threshold_variance_pct: Optional[float] = None
    benchmark_status: Optional[BenchmarkStatus] = None
    benchmark_details: Optional[Dict[str, Any]] = None
    normalized_metrics: Dict[str, Optional[float]] = Field(default_factory=dict)
    is_partial_period: bool = False
    created_at: datetime
