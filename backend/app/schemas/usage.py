"""Pydantic schemas for daily usage tracking and carbon footprint history."""

from datetime import date as date_type, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


FuelType = Literal["petrol", "diesel"]


class EmissionsBreakdown(BaseModel):
    """Calculated carbon emissions breakdown in kg CO2e."""

    electricity_emissions: float = Field(ge=0)
    water_emissions: float = Field(ge=0)
    fuel_emissions: float = Field(ge=0)
    total_emissions: float = Field(ge=0)
    unit: str = "kg CO2e"


class UsageRecordCreate(BaseModel):
    """Request payload for creating a daily usage record."""

    electricity: float = Field(default=0, ge=0, allow_inf_nan=False)
    water: float = Field(default=0, ge=0, allow_inf_nan=False)
    fuel: float = Field(default=0, ge=0, allow_inf_nan=False)
    fuel_type: FuelType = "petrol"
    plastic_kg: float = Field(default=0, ge=0, allow_inf_nan=False)
    food_waste_kg: float = Field(default=0, ge=0, allow_inf_nan=False)
    notes: str = Field(default="", max_length=500)
    date: Optional[date_type] = None

    @field_validator("fuel_type", mode="before")
    @classmethod
    def normalize_fuel_type(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("notes")
    @classmethod
    def strip_notes(cls, value: str) -> str:
        return value.strip()


class UsageRecordUpdate(BaseModel):
    """Request payload for updating an existing daily usage record."""

    electricity: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    water: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    fuel: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    fuel_type: Optional[FuelType] = None
    plastic_kg: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    food_waste_kg: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    notes: Optional[str] = Field(default=None, max_length=500)
    date: Optional[date_type] = None

    @field_validator("fuel_type", mode="before")
    @classmethod
    def normalize_optional_fuel(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("notes")
    @classmethod
    def strip_optional_notes(cls, value: Optional[str]) -> Optional[str]:
        return value.strip() if value is not None else None


class UsageRecordResponse(BaseModel):
    """Serialized daily usage record returned by the API."""

    id: str
    user_id: str
    date: str
    electricity: float
    water: float
    fuel: float
    fuel_type: FuelType
    plastic_kg: float = 0.0
    food_waste_kg: float = 0.0
    notes: str = ""
    emissions: EmissionsBreakdown
    created_at: datetime


class UsageSummary(BaseModel):
    """Aggregated usage and emissions totals across matching records."""

    total_electricity: float = 0.0
    total_water: float = 0.0
    total_fuel: float = 0.0
    total_plastic_kg: float = 0.0
    total_food_waste_kg: float = 0.0
    total_emissions: float = 0.0
    unit: str = "kg CO2e"


class UsageHistoryResponse(BaseModel):
    """Paginated/filtered usage history response with aggregated totals."""

    records: List[UsageRecordResponse]
    total_count: int
    summary: UsageSummary
