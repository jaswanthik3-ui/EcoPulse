"""Pydantic schemas for sustainability goals and progress tracking."""

from datetime import date as date_type, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


GoalCategory = Literal[
    "electricity_reduction",
    "water_conservation",
    "fuel_reduction",
    "waste_reduction",
    "carbon_reduction",
    "lifestyle_improvement",
]

GoalStatus = Literal["Active", "Completed", "Overdue"]


class RelatedRecommendation(BaseModel):
    """Compact recommendation snapshot linked to a goal category."""

    title: str
    description: str
    category: str
    priority: str
    expected_benefit: str


class TargetSuggestion(BaseModel):
    """Goal target suggestion derived strictly from the user's real usage data."""

    category: GoalCategory
    suggested_target: float = Field(gt=0)
    unit: str
    basis: str


class GoalCreateRequest(BaseModel):
    """Payload for creating a new sustainability goal."""

    title: str = Field(min_length=1, max_length=150)
    description: str = Field(default="", max_length=1000)
    category: GoalCategory
    target_value: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=40)
    start_date: date_type
    deadline: date_type
    current_progress: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    source_recommendation_title: Optional[str] = Field(default=None, max_length=200)
    source_recommendation_id: Optional[str] = Field(default=None, max_length=100)

    @field_validator("title", "unit")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def check_date_order(self):
        if self.deadline < self.start_date:
            raise ValueError("Deadline cannot be before start date.")
        return self


class GoalUpdateRequest(BaseModel):
    """Payload for updating an existing sustainability goal."""

    title: Optional[str] = Field(default=None, min_length=1, max_length=150)
    description: Optional[str] = Field(default=None, max_length=1000)
    category: Optional[GoalCategory] = None
    target_value: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    unit: Optional[str] = Field(default=None, min_length=1, max_length=40)
    start_date: Optional[date_type] = None
    deadline: Optional[date_type] = None
    current_progress: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)

    @field_validator("title", "unit")
    @classmethod
    def strip_optional_required(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("description")
    @classmethod
    def strip_optional_description(cls, value: Optional[str]) -> Optional[str]:
        return value.strip() if value is not None else None


class GoalProgressUpdateRequest(BaseModel):
    """Payload for updating a goal's current progress value."""

    current_progress: float = Field(ge=0, allow_inf_nan=False)


class GoalResponse(BaseModel):
    """Serialized sustainability goal with derived progress and status metrics."""

    id: str
    user_id: str
    title: str
    description: str
    category: GoalCategory
    target_value: float
    unit: str
    start_date: str
    deadline: str
    current_progress: float
    completion_percentage: float
    remaining_value: float
    status: GoalStatus
    completed_at: Optional[datetime] = None
    source_recommendation_title: Optional[str] = None
    source_recommendation_id: Optional[str] = None
    related_recommendations: List[RelatedRecommendation] = Field(default_factory=list)
    suggested_target: Optional[TargetSuggestion] = None
    created_at: datetime
    updated_at: datetime


class GoalsSummary(BaseModel):
    """Overall summary metrics across all of a user's goals."""

    total_goals: int = 0
    active_goals: int = 0
    completed_goals: int = 0
    overdue_goals: int = 0
    overall_completion_percentage: float = 0.0


class GoalsListResponse(BaseModel):
    """List of user goals with summary stats and real-data target suggestions."""

    goals: List[GoalResponse]
    summary: GoalsSummary
    target_suggestions: List[TargetSuggestion] = Field(default_factory=list)
