"""Persistence service for daily usage tracking and carbon footprint history."""

from datetime import date as date_type, datetime, timezone
from typing import Any, Dict, List, Optional

from bson import ObjectId
from bson.errors import InvalidId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.database import USAGE_COLLECTION_NAME
from app.schemas.usage import (
    EmissionsBreakdown,
    UsageHistoryResponse,
    UsageRecordCreate,
    UsageRecordResponse,
    UsageRecordUpdate,
    UsageSummary,
)
from app.services.carbon_service import calculate_carbon_footprint


def _serialize_record(doc: Dict[str, Any]) -> UsageRecordResponse:
    """Convert a MongoDB document into a UsageRecordResponse."""
    emissions_doc = doc.get("emissions") or {}
    return UsageRecordResponse(
        id=str(doc["_id"]),
        user_id=str(doc["user_id"]),
        date=str(doc["date"]),
        electricity=float(doc.get("electricity", 0.0)),
        water=float(doc.get("water", 0.0)),
        fuel=float(doc.get("fuel", 0.0)),
        fuel_type=doc.get("fuel_type", "petrol"),
        plastic_kg=float(doc.get("plastic_kg", 0.0)),
        food_waste_kg=float(doc.get("food_waste_kg", 0.0)),
        notes=str(doc.get("notes", "")),
        emissions=EmissionsBreakdown(
            electricity_emissions=float(emissions_doc.get("electricity_emissions", 0.0)),
            water_emissions=float(emissions_doc.get("water_emissions", 0.0)),
            fuel_emissions=float(emissions_doc.get("fuel_emissions", 0.0)),
            total_emissions=float(emissions_doc.get("total_emissions", 0.0)),
            unit=emissions_doc.get("unit", "kg CO2e"),
        ),
        created_at=doc["created_at"],
    )


def _build_query(
    user_id: str,
    start_date: Optional[date_type] = None,
    end_date: Optional[date_type] = None,
) -> Dict[str, Any]:
    """Build a MongoDB filter document for user usage records."""
    query: Dict[str, Any] = {"user_id": user_id}
    if start_date or end_date:
        date_filter: Dict[str, str] = {}
        if start_date:
            date_filter["$gte"] = start_date.isoformat()
        if end_date:
            date_filter["$lte"] = end_date.isoformat()
        query["date"] = date_filter
    return query


async def create_usage_record(
    database: AsyncIOMotorDatabase,
    payload: UsageRecordCreate,
    user_id: str,
) -> UsageRecordResponse:
    """Calculate emissions using the carbon service and persist a usage record."""
    emissions = calculate_carbon_footprint(
        electricity=payload.electricity,
        water=payload.water,
        fuel=payload.fuel,
        fuel_type=payload.fuel_type,
    )

    record_date = (payload.date or datetime.now(timezone.utc).date()).isoformat()
    now = datetime.now(timezone.utc)

    document: Dict[str, Any] = {
        "user_id": user_id,
        "date": record_date,
        "electricity": round(float(payload.electricity), 3),
        "water": round(float(payload.water), 3),
        "fuel": round(float(payload.fuel), 3),
        "fuel_type": payload.fuel_type,
        "plastic_kg": round(float(payload.plastic_kg), 3),
        "food_waste_kg": round(float(payload.food_waste_kg), 3),
        "notes": payload.notes.strip(),
        "emissions": emissions,
        "created_at": now,
    }

    collection = database[USAGE_COLLECTION_NAME]
    result = await collection.insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize_record(document)


async def get_usage_history(
    database: AsyncIOMotorDatabase,
    user_id: str,
    start_date: Optional[date_type] = None,
    end_date: Optional[date_type] = None,
    limit: int = 50,
) -> UsageHistoryResponse:
    """Retrieve historical usage records and aggregated summary totals."""
    collection = database[USAGE_COLLECTION_NAME]
    query = _build_query(user_id=user_id, start_date=start_date, end_date=end_date)

    cursor = (
        collection.find(query)
        .sort([("date", -1), ("created_at", -1)])
        .limit(limit)
    )
    docs = await cursor.to_list(length=limit)
    records: List[UsageRecordResponse] = [_serialize_record(doc) for doc in docs]

    pipeline = [
        {"$match": query},
        {
            "$group": {
                "_id": None,
                "total_count": {"$sum": 1},
                "total_electricity": {"$sum": "$electricity"},
                "total_water": {"$sum": "$water"},
                "total_fuel": {"$sum": "$fuel"},
                "total_plastic_kg": {"$sum": {"$ifNull": ["$plastic_kg", 0]}},
                "total_food_waste_kg": {"$sum": {"$ifNull": ["$food_waste_kg", 0]}},
                "total_emissions": {"$sum": "$emissions.total_emissions"},
            }
        },
    ]
    agg_results = await collection.aggregate(pipeline).to_list(length=1)

    if agg_results:
        row = agg_results[0]
        total_count = int(row.get("total_count", 0))
        summary = UsageSummary(
            total_electricity=round(float(row.get("total_electricity", 0.0)), 3),
            total_water=round(float(row.get("total_water", 0.0)), 3),
            total_fuel=round(float(row.get("total_fuel", 0.0)), 3),
            total_plastic_kg=round(float(row.get("total_plastic_kg", 0.0)), 3),
            total_food_waste_kg=round(float(row.get("total_food_waste_kg", 0.0)), 3),
            total_emissions=round(float(row.get("total_emissions", 0.0)), 3),
            unit="kg CO2e",
        )
    else:
        total_count = 0
        summary = UsageSummary()

    return UsageHistoryResponse(
        records=records,
        total_count=total_count,
        summary=summary,
    )


async def get_usage_record_by_id(
    database: AsyncIOMotorDatabase,
    record_id: str,
    user_id: str,
) -> Optional[UsageRecordResponse]:
    """Retrieve a single usage record owned by the specified user."""
    try:
        object_id = ObjectId(record_id)
    except (InvalidId, TypeError) as exc:
        raise ValueError("Invalid record ID format.") from exc

    query: Dict[str, Any] = {"_id": object_id, "user_id": user_id}

    collection = database[USAGE_COLLECTION_NAME]
    doc = await collection.find_one(query)
    if doc is None:
        return None
    return _serialize_record(doc)


async def update_usage_record(
    database: AsyncIOMotorDatabase,
    record_id: str,
    user_id: str,
    payload: UsageRecordUpdate,
) -> Optional[UsageRecordResponse]:
    """Update a usage record owned by the authenticated user and recompute emissions."""
    try:
        object_id = ObjectId(record_id)
    except (InvalidId, TypeError) as exc:
        raise ValueError("Invalid record ID format.") from exc

    collection = database[USAGE_COLLECTION_NAME]
    existing = await collection.find_one({"_id": object_id, "user_id": user_id})
    if existing is None:
        return None

    updates = payload.model_dump(exclude_unset=True)
    merged_elec = (
        round(float(updates["electricity"]), 3)
        if updates.get("electricity") is not None
        else float(existing.get("electricity", 0.0))
    )
    merged_water = (
        round(float(updates["water"]), 3)
        if updates.get("water") is not None
        else float(existing.get("water", 0.0))
    )
    merged_fuel = (
        round(float(updates["fuel"]), 3)
        if updates.get("fuel") is not None
        else float(existing.get("fuel", 0.0))
    )
    merged_fuel_type = (
        str(updates["fuel_type"]).lower()
        if updates.get("fuel_type") is not None
        else str(existing.get("fuel_type", "petrol")).lower()
    )
    merged_plastic = (
        round(float(updates["plastic_kg"]), 3)
        if updates.get("plastic_kg") is not None
        else float(existing.get("plastic_kg", 0.0))
    )
    merged_food_waste = (
        round(float(updates["food_waste_kg"]), 3)
        if updates.get("food_waste_kg") is not None
        else float(existing.get("food_waste_kg", 0.0))
    )
    merged_notes = (
        str(updates["notes"]).strip()
        if updates.get("notes") is not None
        else str(existing.get("notes", ""))
    )
    merged_date = (
        updates["date"].isoformat()
        if updates.get("date") is not None
        else str(existing["date"])
    )

    emissions = calculate_carbon_footprint(
        electricity=merged_elec,
        water=merged_water,
        fuel=merged_fuel,
        fuel_type=merged_fuel_type,
    )

    set_fields: Dict[str, Any] = {
        "date": merged_date,
        "electricity": merged_elec,
        "water": merged_water,
        "fuel": merged_fuel,
        "fuel_type": merged_fuel_type,
        "plastic_kg": merged_plastic,
        "food_waste_kg": merged_food_waste,
        "notes": merged_notes,
        "emissions": emissions,
        "updated_at": datetime.now(timezone.utc),
    }

    await collection.update_one(
        {"_id": object_id, "user_id": user_id},
        {"$set": set_fields},
    )
    updated_doc = {**existing, **set_fields}
    return _serialize_record(updated_doc)


async def delete_usage_record(
    database: AsyncIOMotorDatabase,
    record_id: str,
    user_id: str,
) -> bool:
    """Delete a usage record owned by the authenticated user."""
    try:
        object_id = ObjectId(record_id)
    except (InvalidId, TypeError) as exc:
        raise ValueError("Invalid record ID format.") from exc

    collection = database[USAGE_COLLECTION_NAME]
    result = await collection.delete_one({"_id": object_id, "user_id": user_id})
    return result.deleted_count > 0
