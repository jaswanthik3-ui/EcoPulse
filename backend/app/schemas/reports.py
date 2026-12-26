"""Pydantic schemas for PDF Sustainability Report generation."""

from datetime import date as date_type
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.analytics import AnalyticsRangeKey


class ReportGenerateRequest(BaseModel):
    """Configuration payload for generating a downloadable PDF report."""

    range: AnalyticsRangeKey = "30d"
    start_date: Optional[date_type] = None
    end_date: Optional[date_type] = None
    title: str = Field(default="Sustainability Report", min_length=1, max_length=120)
    description: str = Field(default="", max_length=600)
    include_recommendations: bool = True
    include_goals: bool = True
    include_charts: bool = True

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        cleaned = value.strip()
        return cleaned or "Sustainability Report"

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str) -> str:
        return value.strip()
