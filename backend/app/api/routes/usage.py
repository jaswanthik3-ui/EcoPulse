"""API routes for persistent daily usage tracking and carbon footprint history."""

from datetime import date as date_type
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError

from app.core.security import get_current_user, require_database
from app.schemas.auth import UserResponse
from app.schemas.usage import (
    UsageHistoryResponse,
    UsageRecordCreate,
    UsageRecordResponse,
    UsageRecordUpdate,
)
from app.services.usage_service import (
    create_usage_record,
    delete_usage_record,
    get_usage_history,
    get_usage_record_by_id,
    update_usage_record,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/usage", tags=["Usage Tracking"])


@router.post(
    "",
    response_model=UsageRecordResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_usage_record(
    payload: UsageRecordCreate,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> UsageRecordResponse:
    """Save a daily usage entry for the authenticated user."""
    try:
        return await create_usage_record(
            database=database,
            payload=payload,
            user_id=current_user.id,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to save usage record: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to save usage record to database.",
        )


@router.get("", response_model=UsageHistoryResponse)
async def list_usage_records(
    start_date: Optional[date_type] = Query(default=None),
    end_date: Optional[date_type] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> UsageHistoryResponse:
    """Retrieve historical usage records and totals for the authenticated user."""
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date cannot be after end_date.",
        )

    try:
        return await get_usage_history(
            database=database,
            user_id=current_user.id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    except PyMongoError as error:
        logger.error("Failed to retrieve usage records: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve usage records from database.",
        )


@router.get("/{record_id}", response_model=UsageRecordResponse)
async def retrieve_usage_record(
    record_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> UsageRecordResponse:
    """Retrieve a single usage record owned by the authenticated user."""
    try:
        record = await get_usage_record_by_id(
            database=database,
            record_id=record_id,
            user_id=current_user.id,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to retrieve usage record: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve usage record from database.",
        )

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usage record not found.",
        )
    return record


@router.put("/{record_id}", response_model=UsageRecordResponse)
async def edit_usage_record(
    record_id: str,
    payload: UsageRecordUpdate,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> UsageRecordResponse:
    """Update a usage record owned by the authenticated user."""
    try:
        record = await update_usage_record(
            database=database,
            record_id=record_id,
            user_id=current_user.id,
            payload=payload,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to update usage record: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to update usage record in database.",
        )

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usage record not found.",
        )
    return record


@router.delete("/{record_id}")
async def remove_usage_record(
    record_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Delete a usage record owned by the authenticated user."""
    try:
        deleted = await delete_usage_record(
            database=database,
            record_id=record_id,
            user_id=current_user.id,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to delete usage record: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to delete usage record from database.",
        )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usage record not found.",
        )
    return {"status": "deleted", "id": record_id}
