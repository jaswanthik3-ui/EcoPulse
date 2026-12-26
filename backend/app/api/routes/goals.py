"""API routes for sustainability goals and progress tracking."""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError

from app.core.security import get_current_user, require_database
from app.schemas.auth import UserResponse
from app.schemas.goals import (
    GoalCategory,
    GoalCreateRequest,
    GoalProgressUpdateRequest,
    GoalResponse,
    GoalStatus,
    GoalsListResponse,
    GoalUpdateRequest,
)
from app.services.goals_service import (
    create_goal,
    delete_goal,
    get_goal_by_id,
    list_goals,
    update_goal,
    update_goal_progress,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/goals", tags=["Sustainability Goals"])


@router.post("", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
async def create_user_goal(
    payload: GoalCreateRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> GoalResponse:
    """Create a new sustainability goal for the authenticated user."""
    try:
        return await create_goal(
            database=database,
            user_id=current_user.id,
            payload=payload,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to create goal: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to save goal to database.",
        )


@router.get("", response_model=GoalsListResponse)
async def get_user_goals(
    category: Optional[GoalCategory] = Query(default=None),
    goal_status: Optional[GoalStatus] = Query(default=None, alias="status"),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> GoalsListResponse:
    """Retrieve sustainability goals, summary stats, and target suggestions."""
    try:
        return await list_goals(
            database=database,
            user_id=current_user.id,
            category=category,
            status_filter=goal_status,
        )
    except PyMongoError as error:
        logger.error("Failed to retrieve goals: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve goals from database.",
        )


@router.get("/{goal_id}", response_model=GoalResponse)
async def get_single_goal(
    goal_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> GoalResponse:
    """Retrieve a single goal owned by the authenticated user."""
    try:
        goal = await get_goal_by_id(
            database=database,
            user_id=current_user.id,
            goal_id=goal_id,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to retrieve goal: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve goal from database.",
        )

    if goal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Goal not found.",
        )
    return goal


@router.put("/{goal_id}", response_model=GoalResponse)
async def edit_goal(
    goal_id: str,
    payload: GoalUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> GoalResponse:
    """Update an existing goal owned by the authenticated user."""
    try:
        goal = await update_goal(
            database=database,
            user_id=current_user.id,
            goal_id=goal_id,
            payload=payload,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to update goal: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to update goal in database.",
        )

    if goal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Goal not found.",
        )
    return goal


@router.delete("/{goal_id}")
async def remove_goal(
    goal_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Delete a goal owned by the authenticated user."""
    try:
        deleted = await delete_goal(
            database=database,
            user_id=current_user.id,
            goal_id=goal_id,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to delete goal: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to delete goal from database.",
        )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Goal not found.",
        )
    return {"status": "deleted", "id": goal_id}


@router.patch("/{goal_id}/progress", response_model=GoalResponse)
async def patch_goal_progress(
    goal_id: str,
    payload: GoalProgressUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> GoalResponse:
    """Update a goal's current progress and automatically update status."""
    try:
        goal = await update_goal_progress(
            database=database,
            user_id=current_user.id,
            goal_id=goal_id,
            current_progress=payload.current_progress,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to update goal progress: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to update goal progress in database.",
        )

    if goal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Goal not found.",
        )
    return goal
