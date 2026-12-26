"""Pydantic schemas for the Sustainability Analytics Dashboard."""

from datetime import date as date_type
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


AnalyticsRangeKey = Literal["7d", "30d", "90d", "all", "custom"]
TrendDirection = Literal["increasing", "decreasing", "stable", "insufficient_data"]


class AnalyticsKPIs(BaseModel):
    """Headline KPI metrics computed deterministically from usage records & confirmed reports."""

    total_carbon_footprint: float = 0.0
    average_daily_emissions: float = 0.0
    total_electricity: float = 0.0
    total_water: float = 0.0
    total_fuel: float = 0.0
    carbon_reduction_percentage: Optional[float] = None
    record_count: int = 0
    daily_usage_count: int = 0
    monthly_report_count: int = 0
    active_days: int = 0
    unit: str = "kg CO2e"


class DailyAnalyticsPoint(BaseModel):
    """Daily aggregated resource consumption and carbon emissions."""

    date: str
    electricity: float = 0.0
    water: float = 0.0
    fuel: float = 0.0
    electricity_emissions: float = 0.0
    water_emissions: float = 0.0
    fuel_emissions: float = 0.0
    total_emissions: float = 0.0


class WeeklyComparisonPoint(BaseModel):
    """Weekly aggregated resource consumption and carbon emissions."""

    week_label: str
    week_start: str
    week_end: str
    electricity: float = 0.0
    water: float = 0.0
    fuel: float = 0.0
    total_emissions: float = 0.0
    entry_count: int = 0


class MonthlyComparisonPoint(BaseModel):
    """Monthly aggregated resource consumption and carbon emissions."""

    month_label: str
    month_key: str
    electricity: float = 0.0
    water: float = 0.0
    fuel: float = 0.0
    total_emissions: float = 0.0
    entry_count: int = 0


class SourceBreakdownItem(BaseModel):
    """Carbon emissions share by resource source."""

    source: Literal["electricity", "water", "fuel"]
    label: str
    emissions: float = 0.0
    percentage: float = 0.0


class HighestDayInfo(BaseModel):
    """Day with the highest total carbon emissions in the selected period."""

    date: str
    total_emissions: float
    electricity: float
    water: float
    fuel: float


class PeriodComparison(BaseModel):
    """Comparison against the immediately preceding equal-length period."""

    previous_start_date: str
    previous_end_date: str
    previous_total_emissions: float = 0.0
    previous_avg_daily_emissions: float = 0.0
    change_percentage: Optional[float] = None
    reduction_percentage: Optional[float] = None


class ResourceTrend(BaseModel):
    """Trend analysis for a single resource inside the selected date range."""

    resource: Literal["electricity", "water", "fuel"]
    label: str
    direction: TrendDirection
    change_percentage: Optional[float] = None
    summary: str


class AnalyticsInsights(BaseModel):
    """Deterministic insights derived strictly from the user's MongoDB data."""

    highest_emission_source: Optional[str] = None
    highest_emission_share: float = 0.0
    highest_consumption_day: Optional[HighestDayInfo] = None
    average_daily_emissions: float = 0.0
    period_comparison: PeriodComparison
    resource_trends: List[ResourceTrend] = Field(default_factory=list)
    reduction_opportunities: List[str] = Field(default_factory=list)


class AnalyticsResponse(BaseModel):
    """Complete analytics payload returned for a date range."""

    range_key: AnalyticsRangeKey
    start_date: str
    end_date: str
    period_days: int
    kpis: AnalyticsKPIs
    daily_trend: List[DailyAnalyticsPoint] = Field(default_factory=list)
    source_breakdown: List[SourceBreakdownItem] = Field(default_factory=list)
    weekly_comparison: List[WeeklyComparisonPoint] = Field(default_factory=list)
    monthly_comparison: List[MonthlyComparisonPoint] = Field(default_factory=list)
    insights: AnalyticsInsights
    account_type: Optional[str] = None
    data_sources: List[str] = Field(default_factory=list)
    available_date_start: Optional[str] = None
    available_date_end: Optional[str] = None


class AnalyticsAIInsightsRequest(BaseModel):
    """Optional date filter payload for AI-generated analytics explanations."""

    range: AnalyticsRangeKey = "30d"
    start_date: Optional[date_type] = None
    end_date: Optional[date_type] = None


class AnalyticsAIInsightsResponse(BaseModel):
    """Optional Groq AI narrative explanation grounded in computed analytics."""

    explanation: str
    highlights: List[str] = Field(default_factory=list)
    suggestions: List[str] = Field(default_factory=list)
    model: str
    disclaimer: str = (
        "All numerical values are calculated deterministically from your recorded usage. "
        "AI text is provided only for interpretation and suggestions, not guaranteed savings."
    )
