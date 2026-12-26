"""Pydantic schemas for AI-powered personalized sustainability recommendations."""

from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


RecommendationCategory = Literal["electricity", "water", "fuel", "waste", "lifestyle"]
RecommendationPriority = Literal["High", "Medium", "Low"]


class RecommendationItem(BaseModel):
    """Single actionable sustainability recommendation."""

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1000)
    category: RecommendationCategory
    priority: RecommendationPriority
    expected_benefit: str = Field(min_length=1, max_length=400)
    action_steps: List[str] = Field(default_factory=list)


class HighUsageAlert(BaseModel):
    """Detected spike comparing a recent resource entry to user history."""

    resource: Literal["electricity", "water", "fuel"]
    latest_value: float
    average_value: float
    unit: str
    ratio_to_average: float
    date: str
    message: str


class ConsumptionAnalysis(BaseModel):
    """Deterministic analysis computed from the user's MongoDB usage records."""

    record_count: int
    date_range_start: Optional[str] = None
    date_range_end: Optional[str] = None
    total_electricity: float = 0.0
    total_water: float = 0.0
    total_fuel: float = 0.0
    total_emissions: float = 0.0
    avg_electricity: float = 0.0
    avg_water: float = 0.0
    avg_fuel: float = 0.0
    avg_emissions: float = 0.0
    dominant_emission_source: Optional[str] = None
    emission_shares: Dict[str, float] = Field(default_factory=dict)
    fuel_types_used: List[str] = Field(default_factory=list)
    trend: Literal["increasing", "decreasing", "stable", "insufficient_data"] = (
        "insufficient_data"
    )
    high_usage_alerts: List[HighUsageAlert] = Field(default_factory=list)
    unit: str = "kg CO2e"


class RecommendationSetResponse(BaseModel):
    """Persisted AI recommendation snapshot scoped to one user."""

    id: str
    user_id: str
    model: str
    summary: str
    top_actions: List[RecommendationItem]
    recommendations: List[RecommendationItem]
    analysis: ConsumptionAnalysis
    created_at: datetime
    disclaimer: str = (
        "Recommendations are AI-generated from your recorded usage data. "
        "Expected benefits are estimates, not guaranteed savings."
    )


class RecommendationHistoryResponse(BaseModel):
    """Historical list of generated recommendation sets for a user."""

    items: List[RecommendationSetResponse]
    total_count: int
