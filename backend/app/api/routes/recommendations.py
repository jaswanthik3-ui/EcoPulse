"""API routes for AI-powered personalized sustainability recommendations."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError

from app.core.security import get_current_user, require_database
from app.schemas.auth import UserResponse
from app.schemas.recommendations import (
    RecommendationHistoryResponse,
    RecommendationSetResponse,
)
from app.services.recommendation_service import (
    NoUsageDataError,
    RecommendationConfigError,
    RecommendationRateLimitError,
    RecommendationUpstreamError,
    generate_and_save_recommendations,
    get_latest_recommendations,
    get_user_recommendations,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/recommendations", tags=["AI Recommendations"])


@router.post(
    "/generate",
    response_model=RecommendationSetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_recommendations(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> RecommendationSetResponse:
    """Analyze the authenticated user's usage history and generate AI recommendations."""
    try:
        return await generate_and_save_recommendations(
            database=database,
            user_id=current_user.id,
        )
    except NoUsageDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        )
    except RecommendationConfigError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        )
    except RecommendationRateLimitError as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(error),
        )
    except RecommendationUpstreamError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        )
    except PyMongoError as error:
        logger.error("Failed to save recommendations: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to access recommendation storage.",
        )


@router.get("", response_model=RecommendationHistoryResponse)
async def list_recommendations(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> RecommendationHistoryResponse:
    """Retrieve all saved recommendation sets for the authenticated user."""
    try:
        return await get_user_recommendations(
            database=database,
            user_id=current_user.id,
            limit=limit,
        )
    except PyMongoError as error:
        logger.error("Failed to retrieve recommendations: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve recommendation history.",
        )


@router.get("/latest", response_model=RecommendationSetResponse)
async def latest_recommendations(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> RecommendationSetResponse:
    """Retrieve the most recent recommendation set for the authenticated user."""
    try:
        latest = await get_latest_recommendations(
            database=database,
            user_id=current_user.id,
        )
    except PyMongoError as error:
        logger.error("Failed to retrieve latest recommendations: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve latest recommendations.",
        )

    if latest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No recommendations generated yet.",
        )
    return latest
