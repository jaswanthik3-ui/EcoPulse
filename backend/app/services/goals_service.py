"""Business logic and MongoDB persistence for sustainability goals."""

from datetime import date as date_type, datetime, timezone
from typing import Any, Dict, List, Optional

from bson import ObjectId
from bson.errors import InvalidId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.database import GOALS_COLLECTION_NAME
from app.schemas.goals import (
    GoalCategory,
    GoalCreateRequest,
    GoalResponse,
    GoalStatus,
    GoalsListResponse,
    GoalsSummary,
    GoalUpdateRequest,
    RelatedRecommendation,
    TargetSuggestion,
)
from app.services.recommendation_service import get_latest_recommendations
from app.services.usage_service import get_usage_history

_GOAL_TO_REC_CATEGORIES: Dict[GoalCategory, List[str]] = {
    "electricity_reduction": ["electricity"],
    "water_conservation": ["water"],
    "fuel_reduction": ["fuel"],
    "waste_reduction": ["waste"],
    "lifestyle_improvement": ["lifestyle"],
    "carbon_reduction": ["electricity", "fuel", "water"],
}


def compute_goal_metrics(
    current_progress: float,
    target_value: float,
    deadline_str: str,
    today: Optional[date_type] = None,
) -> tuple[float, float, GoalStatus]:
    """Compute completion percentage, remaining target value, and goal status."""
    safe_target = max(0.0, float(target_value))
    safe_progress = max(0.0, float(current_progress))

    if safe_target <= 0:
        completion = 0.0
        remaining = 0.0
    else:
        completion = round(min(100.0, (safe_progress / safe_target) * 100.0), 1)
        remaining = round(max(0.0, safe_target - safe_progress), 3)

    if safe_target > 0 and safe_progress >= safe_target:
        status: GoalStatus = "Completed"
    else:
        current_day = today or datetime.now(timezone.utc).date()
        deadline_date = date_type.fromisoformat(deadline_str)
        status = "Overdue" if deadline_date < current_day else "Active"

    return completion, remaining, status


def _build_target_suggestions_from_usage(
    record_count: int,
    total_electricity: float,
    total_water: float,
    total_fuel: float,
    total_emissions: float,
) -> List[TargetSuggestion]:
    """Compute realistic reduction suggestions strictly from real recorded usage."""
    if record_count <= 0:
        return []

    suggestions: List[TargetSuggestion] = []

    avg_elec = total_electricity / record_count
    if avg_elec > 0:
        suggestions.append(
            TargetSuggestion(
                category="electricity_reduction",
                suggested_target=round(max(0.1, avg_elec * 0.15), 2),
                unit="kWh/day",
                basis=(
                    f"15% reduction from your recorded average of "
                    f"{round(avg_elec, 2)} kWh/day ({record_count} "
                    f"{'record' if record_count == 1 else 'records'})."
                ),
            )
        )

    avg_water = total_water / record_count
    if avg_water > 0:
        suggestions.append(
            TargetSuggestion(
                category="water_conservation",
                suggested_target=round(max(1.0, avg_water * 0.15), 2),
                unit="Litres/day",
                basis=(
                    f"15% reduction from your recorded average of "
                    f"{round(avg_water, 2)} Litres/day ({record_count} "
                    f"{'record' if record_count == 1 else 'records'})."
                ),
            )
        )

    avg_fuel = total_fuel / record_count
    if avg_fuel > 0:
        suggestions.append(
            TargetSuggestion(
                category="fuel_reduction",
                suggested_target=round(max(0.1, avg_fuel * 0.20), 2),
                unit="Litres/day",
                basis=(
                    f"20% reduction from your recorded average of "
                    f"{round(avg_fuel, 2)} Litres/day ({record_count} "
                    f"{'record' if record_count == 1 else 'records'})."
                ),
            )
        )

    avg_emissions = total_emissions / record_count
    if avg_emissions > 0:
        suggestions.append(
            TargetSuggestion(
                category="carbon_reduction",
                suggested_target=round(max(0.1, avg_emissions * 0.15), 2),
                unit="kg CO2e/day",
                basis=(
                    f"15% reduction from your recorded average of "
                    f"{round(avg_emissions, 2)} kg CO2e/day ({record_count} "
                    f"{'record' if record_count == 1 else 'records'})."
                ),
            )
        )

    return suggestions


async def _load_user_context(
    database: AsyncIOMotorDatabase,
    user_id: str,
) -> tuple[List[RelatedRecommendation], Dict[GoalCategory, TargetSuggestion]]:
    """Fetch user's latest AI recommendations and usage-derived target suggestions."""
    latest_recs = await get_latest_recommendations(database=database, user_id=user_id)
    rec_items: List[RelatedRecommendation] = []
    if latest_recs is not None:
        rec_items = [
            RelatedRecommendation(
                title=item.title,
                description=item.description,
                category=item.category,
                priority=item.priority,
                expected_benefit=item.expected_benefit,
            )
            for item in latest_recs.recommendations
        ]

    history = await get_usage_history(database=database, user_id=user_id, limit=90)
    suggestions = _build_target_suggestions_from_usage(
        record_count=history.total_count,
        total_electricity=history.summary.total_electricity,
        total_water=history.summary.total_water,
        total_fuel=history.summary.total_fuel,
        total_emissions=history.summary.total_emissions,
    )
    suggestion_map: Dict[GoalCategory, TargetSuggestion] = {
        s.category: s for s in suggestions
    }
    return rec_items, suggestion_map


def _match_recommendations(
    category: GoalCategory,
    all_recommendations: List[RelatedRecommendation],
) -> List[RelatedRecommendation]:
    allowed = set(_GOAL_TO_REC_CATEGORIES.get(category, []))
    matched = [rec for rec in all_recommendations if rec.category in allowed]
    if category == "carbon_reduction":
        priority_order = {"High": 0, "Medium": 1, "Low": 2}
        matched.sort(key=lambda rec: priority_order.get(rec.priority, 1))
    return matched[:3]


def _serialize_goal(
    doc: Dict[str, Any],
    all_recommendations: Optional[List[RelatedRecommendation]] = None,
    suggestion_map: Optional[Dict[GoalCategory, TargetSuggestion]] = None,
) -> GoalResponse:
    """Serialize a MongoDB goal document with live progress and status fields."""
    category: GoalCategory = doc["category"]
    deadline_str = str(doc["deadline"])
    target_value = float(doc["target_value"])
    current_progress = float(doc.get("current_progress", 0.0))

    completion, remaining, status = compute_goal_metrics(
        current_progress=current_progress,
        target_value=target_value,
        deadline_str=deadline_str,
    )

    related = (
        _match_recommendations(category, all_recommendations)
        if all_recommendations
        else []
    )
    suggested = suggestion_map.get(category) if suggestion_map else None

    return GoalResponse(
        id=str(doc["_id"]),
        user_id=str(doc["user_id"]),
        title=doc["title"],
        description=doc.get("description", ""),
        category=category,
        target_value=round(target_value, 3),
        unit=doc["unit"],
        start_date=str(doc["start_date"]),
        deadline=deadline_str,
        current_progress=round(current_progress, 3),
        completion_percentage=completion,
        remaining_value=remaining,
        status=status,
        completed_at=doc.get("completed_at"),
        source_recommendation_title=doc.get("source_recommendation_title"),
        source_recommendation_id=doc.get("source_recommendation_id"),
        related_recommendations=related,
        suggested_target=suggested,
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


def _compute_summary(goals: List[GoalResponse]) -> GoalsSummary:
    total = len(goals)
    if total == 0:
        return GoalsSummary()

    active = sum(1 for g in goals if g.status == "Active")
    completed = sum(1 for g in goals if g.status == "Completed")
    overdue = sum(1 for g in goals if g.status == "Overdue")
    overall = round(sum(g.completion_percentage for g in goals) / total, 1)

    return GoalsSummary(
        total_goals=total,
        active_goals=active,
        completed_goals=completed,
        overdue_goals=overdue,
        overall_completion_percentage=overall,
    )


def _parse_object_id(goal_id: str) -> ObjectId:
    try:
        return ObjectId(goal_id)
    except (InvalidId, TypeError) as exc:
        raise ValueError("Invalid goal ID format.") from exc


async def create_goal(
    database: AsyncIOMotorDatabase,
    user_id: str,
    payload: GoalCreateRequest,
) -> GoalResponse:
    """Create and persist a sustainability goal for the authenticated user."""
    now = datetime.now(timezone.utc)
    _, _, status = compute_goal_metrics(
        current_progress=payload.current_progress,
        target_value=payload.target_value,
        deadline_str=payload.deadline.isoformat(),
    )

    document: Dict[str, Any] = {
        "user_id": user_id,
        "title": payload.title,
        "description": payload.description,
        "category": payload.category,
        "target_value": round(float(payload.target_value), 3),
        "unit": payload.unit,
        "start_date": payload.start_date.isoformat(),
        "deadline": payload.deadline.isoformat(),
        "current_progress": round(float(payload.current_progress), 3),
        "status": status,
        "completed_at": now if status == "Completed" else None,
        "source_recommendation_title": payload.source_recommendation_title,
        "source_recommendation_id": payload.source_recommendation_id,
        "created_at": now,
        "updated_at": now,
    }

    collection = database[GOALS_COLLECTION_NAME]
    result = await collection.insert_one(document)
    document["_id"] = result.inserted_id

    rec_items, suggestion_map = await _load_user_context(database, user_id)
    return _serialize_goal(document, rec_items, suggestion_map)


async def list_goals(
    database: AsyncIOMotorDatabase,
    user_id: str,
    category: Optional[GoalCategory] = None,
    status_filter: Optional[GoalStatus] = None,
) -> GoalsListResponse:
    """Retrieve all goals for the authenticated user with summary and suggestions."""
    collection = database[GOALS_COLLECTION_NAME]
    cursor = (
        collection.find({"user_id": user_id})
        .sort([("created_at", -1)])
    )
    docs = await cursor.to_list(length=500)

    rec_items, suggestion_map = await _load_user_context(database, user_id)
    all_goals = [_serialize_goal(doc, rec_items, suggestion_map) for doc in docs]
    summary = _compute_summary(all_goals)

    filtered = all_goals
    if category:
        filtered = [g for g in filtered if g.category == category]
    if status_filter:
        filtered = [g for g in filtered if g.status == status_filter]

    return GoalsListResponse(
        goals=filtered,
        summary=summary,
        target_suggestions=list(suggestion_map.values()),
    )


async def get_goal_by_id(
    database: AsyncIOMotorDatabase,
    user_id: str,
    goal_id: str,
) -> Optional[GoalResponse]:
    """Retrieve a single goal owned by the authenticated user."""
    object_id = _parse_object_id(goal_id)
    collection = database[GOALS_COLLECTION_NAME]
    doc = await collection.find_one({"_id": object_id, "user_id": user_id})
    if doc is None:
        return None

    rec_items, suggestion_map = await _load_user_context(database, user_id)
    return _serialize_goal(doc, rec_items, suggestion_map)


async def update_goal(
    database: AsyncIOMotorDatabase,
    user_id: str,
    goal_id: str,
    payload: GoalUpdateRequest,
) -> Optional[GoalResponse]:
    """Update fields of a goal owned by the authenticated user."""
    object_id = _parse_object_id(goal_id)
    collection = database[GOALS_COLLECTION_NAME]
    existing = await collection.find_one({"_id": object_id, "user_id": user_id})
    if existing is None:
        return None

    updates: Dict[str, Any] = payload.model_dump(exclude_unset=True)
    merged_start = (
        updates["start_date"].isoformat()
        if "start_date" in updates and updates["start_date"] is not None
        else str(existing["start_date"])
    )
    merged_deadline = (
        updates["deadline"].isoformat()
        if "deadline" in updates and updates["deadline"] is not None
        else str(existing["deadline"])
    )
    if date_type.fromisoformat(merged_deadline) < date_type.fromisoformat(merged_start):
        raise ValueError("Deadline cannot be before start date.")

    merged_target = (
        round(float(updates["target_value"]), 3)
        if "target_value" in updates and updates["target_value"] is not None
        else float(existing["target_value"])
    )
    merged_progress = (
        round(float(updates["current_progress"]), 3)
        if "current_progress" in updates and updates["current_progress"] is not None
        else float(existing.get("current_progress", 0.0))
    )

    _, _, new_status = compute_goal_metrics(
        current_progress=merged_progress,
        target_value=merged_target,
        deadline_str=merged_deadline,
    )
    now = datetime.now(timezone.utc)
    completed_at = existing.get("completed_at")
    if new_status == "Completed":
        completed_at = completed_at or now
    else:
        completed_at = None

    set_fields: Dict[str, Any] = {
        "start_date": merged_start,
        "deadline": merged_deadline,
        "target_value": merged_target,
        "current_progress": merged_progress,
        "status": new_status,
        "completed_at": completed_at,
        "updated_at": now,
    }
    for field in ("title", "description", "category", "unit"):
        if field in updates and updates[field] is not None:
            set_fields[field] = updates[field]

    await collection.update_one(
        {"_id": object_id, "user_id": user_id},
        {"$set": set_fields},
    )
    updated_doc = {**existing, **set_fields}
    rec_items, suggestion_map = await _load_user_context(database, user_id)
    return _serialize_goal(updated_doc, rec_items, suggestion_map)


async def update_goal_progress(
    database: AsyncIOMotorDatabase,
    user_id: str,
    goal_id: str,
    current_progress: float,
) -> Optional[GoalResponse]:
    """Update only the progress value of a goal and recompute its status."""
    return await update_goal(
        database=database,
        user_id=user_id,
        goal_id=goal_id,
        payload=GoalUpdateRequest(current_progress=current_progress),
    )


async def delete_goal(
    database: AsyncIOMotorDatabase,
    user_id: str,
    goal_id: str,
) -> bool:
    """Delete a goal owned by the authenticated user."""
    object_id = _parse_object_id(goal_id)
    collection = database[GOALS_COLLECTION_NAME]
    result = await collection.delete_one({"_id": object_id, "user_id": user_id})
    return result.deleted_count > 0
