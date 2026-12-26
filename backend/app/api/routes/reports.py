"""API routes for generating downloadable PDF Sustainability Reports."""

from datetime import datetime, timezone
from io import BytesIO
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError

from app.core.database import REPORT_HISTORY_COLLECTION_NAME
from app.core.security import get_current_user, require_database
from app.schemas.auth import UserResponse
from app.schemas.reports import ReportGenerateRequest
from app.services.analytics_service import resolve_date_range
from app.services.report_service import generate_sustainability_report

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.post("/generate")
async def generate_pdf_report(
    payload: ReportGenerateRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> StreamingResponse:
    """Generate and stream a downloadable PDF sustainability report."""
    try:
        pdf_bytes, filename = await generate_sustainability_report(
            database=database,
            user=current_user,
            request=payload,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        )
    except PyMongoError as error:
        logger.error("Database failure during PDF report generation: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to load report data from the database.",
        )
    except Exception as error:
        logger.error("PDF generation failed: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to generate PDF report right now.",
        )

    # Save lightweight report metadata for Report History tab (never fails the download)
    try:
        _, s_date, e_date, _ = resolve_date_range(
            range_key=payload.range,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        await database[REPORT_HISTORY_COLLECTION_NAME].insert_one(
            {
                "user_id": current_user.id,
                "title": payload.title,
                "range": payload.range,
                "start_date": s_date.isoformat(),
                "end_date": e_date.isoformat(),
                "filename": filename,
                "size_bytes": len(pdf_bytes),
                "include_recommendations": payload.include_recommendations,
                "include_goals": payload.include_goals,
                "include_charts": payload.include_charts,
                "created_at": datetime.now(timezone.utc),
            }
        )
    except Exception:
        pass

    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Report-Filename": filename,
        },
    )
