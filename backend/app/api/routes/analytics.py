"""API routes for the Sustainability Analytics Dashboard."""

from datetime import date as date_type
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError

from app.core.security import get_current_user, require_database
from app.schemas.analytics import (
    AnalyticsAIInsightsRequest,
    AnalyticsAIInsightsResponse,
    AnalyticsRangeKey,
    AnalyticsResponse,
)
from app.schemas.auth import UserResponse
from app.services.analytics_service import (
    compute_analytics,
    generate_analytics_ai_insights,
)
from app.services.recommendation_service import (
    NoUsageDataError,
    RecommendationConfigError,
    RecommendationRateLimitError,
    RecommendationUpstreamError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("", response_model=AnalyticsResponse)
async def get_analytics(
    range_key: AnalyticsRangeKey = Query(default="30d", alias="range"),
    start_date: Optional[date_type] = Query(default=None),
    end_date: Optional[date_type] = Query(default=None),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> AnalyticsResponse:
    """Return deterministic sustainability KPIs, chart series, and insights."""
    try:
        return await compute_analytics(
            database=database,
            user_id=current_user.id,
            range_key=range_key,
            start_date=start_date,
            end_date=end_date,
            account_type=current_user.account_type,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        )
    except PyMongoError as error:
        logger.error("Failed to compute analytics: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve analytics data from database.",
        )


@router.post("/ai-insights", response_model=AnalyticsAIInsightsResponse)
async def get_analytics_ai_insights(
    payload: AnalyticsAIInsightsRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> AnalyticsAIInsightsResponse:
    """Generate an optional Groq AI narrative grounded in computed analytics."""
    try:
        return await generate_analytics_ai_insights(
            database=database,
            user_id=current_user.id,
            range_key=payload.range,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
    except (ValueError, NoUsageDataError) as error:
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
        logger.error("Failed to generate AI analytics insights: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve analytics data from database.",
        )
