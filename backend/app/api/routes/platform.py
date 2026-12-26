"""Unified SaaS platform routes backed by real MongoDB data and JWT auth.

Covers: Sustainability Score, Predictions, Anomaly Detection, Dataset Import & Quality,
Notifications, Challenges & Achievements, Knowledge Hub, Settings, Report History & CSV Export.
"""

from collections import defaultdict
import csv
from datetime import date as date_type, datetime, timedelta, timezone
import hashlib
from io import StringIO
import logging
import math
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field
from pymongo.errors import PyMongoError

from app.core.config import get_settings
from app.core.database import (
    ANOMALY_ACKS_COLLECTION_NAME,
    DATASET_IMPORTS_COLLECTION_NAME,
    GOALS_COLLECTION_NAME,
    NOTIFICATION_READS_COLLECTION_NAME,
    RECOMMENDATIONS_COLLECTION_NAME,
    REPORT_HISTORY_COLLECTION_NAME,
    USAGE_COLLECTION_NAME,
    USERS_COLLECTION_NAME,
)
from app.core.security import get_current_user, require_database
from app.schemas.auth import UserResponse
from app.services.analytics_service import resolve_date_range
from app.services.carbon_service import calculate_carbon_footprint
from app.services.dataset_analysis_service import (
    compute_dataset_fingerprint,
    export_dataset_analysis_excel,
    export_dataset_analysis_pdf,
    generate_dataset_recommendations,
    get_or_build_dataset_analysis,
    persist_dataset_analysis,
    suggest_reporting_period,
)
from app.services.goals_service import list_goals

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Platform"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _calc_score_from_docs(
    docs: List[Dict[str, Any]],
    goals_total: int,
    goals_overall_pct: float,
) -> Dict[str, Any]:
    """Deterministic 0-100 sustainability score from real MongoDB records."""
    if not docs:
        return {
            "score": None,
            "tracking_score": 0.0,
            "emissions_score": 0.0,
            "goals_score": round((goals_overall_pct / 100.0) * 25.0, 1) if goals_total > 0 else 0.0,
            "active_days": 0,
            "avg_daily_emissions": 0.0,
            "total_emissions": 0.0,
        }

    active_days_set = {str(doc["date"]) for doc in docs if doc.get("date")}
    active_days = len(active_days_set)
    total_em = sum(float((doc.get("emissions") or {}).get("total_emissions", 0.0)) for doc in docs)
    avg_daily = total_em / active_days if active_days > 0 else 0.0

    # Weighted transparent scoring:
    # - Tracking consistency (0-30 pts): 5 days logged reaches max
    # - Daily carbon efficiency (0-45 pts): lower avg daily kg CO2e yields higher score
    # - Goals progress (0-25 pts): proportional to overall completion %
    tracking_pts = min(30.0, active_days * 6.0)
    emission_pts = max(0.0, min(45.0, 45.0 - (avg_daily / 40.0) * 35.0))
    goals_pts = (goals_overall_pct / 100.0) * 25.0 if goals_total > 0 else 10.0
    score = int(round(min(100.0, max(0.0, tracking_pts + emission_pts + goals_pts))))

    return {
        "score": score,
        "tracking_score": round(tracking_pts, 1),
        "emissions_score": round(emission_pts, 1),
        "goals_score": round(goals_pts, 1),
        "active_days": active_days,
        "avg_daily_emissions": round(avg_daily, 3),
        "total_emissions": round(total_em, 3),
    }


def _linear_forecast(values: List[float], horizon: int) -> List[Dict[str, float]]:
    """Simple transparent linear trend + mean fallback with 1-std confidence band."""
    n = len(values)
    mean_val = sum(values) / n
    variance = sum((v - mean_val) ** 2 for v in values) / max(1, n - 1)
    std_val = math.sqrt(variance)

    xs = list(range(n))
    x_mean = sum(xs) / n
    denom = sum((x - x_mean) ** 2 for x in xs)
    slope = sum((x - x_mean) * (y - mean_val) for x, y in zip(xs, values)) / denom if denom > 0 else 0.0
    intercept = mean_val - slope * x_mean

    # Dampen aggressive slopes when history is short so projections stay realistic
    damping = min(1.0, n / 14.0) * 0.5
    results: List[Dict[str, float]] = []
    for step in range(1, horizon + 1):
        raw = intercept + (slope * damping) * (n - 1 + step)
        pred = max(0.0, round(raw, 3))
        band = max(0.05 * pred, std_val * (1.0 + 0.04 * step))
        results.append(
            {
                "predicted": pred,
                "lower": max(0.0, round(pred - band, 3)),
                "upper": round(pred + band, 3),
            }
        )
    return results


def _aggregate_daily(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    buckets: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {
            "electricity": 0.0,
            "water": 0.0,
            "fuel": 0.0,
            "plastic_kg": 0.0,
            "food_waste_kg": 0.0,
            "total_emissions": 0.0,
        }
    )
    for doc in docs:
        d = str(doc.get("date", ""))
        if not d:
            continue
        b = buckets[d]
        b["electricity"] += max(0.0, float(doc.get("electricity", 0.0)))
        b["water"] += max(0.0, float(doc.get("water", 0.0)))
        b["fuel"] += max(0.0, float(doc.get("fuel", 0.0)))
        b["plastic_kg"] += max(0.0, float(doc.get("plastic_kg", 0.0)))
        b["food_waste_kg"] += max(0.0, float(doc.get("food_waste_kg", 0.0)))
        em = doc.get("emissions") or {}
        b["total_emissions"] += max(0.0, float(em.get("total_emissions", 0.0)))
    return [{"date": k, **{mk: round(mv, 3) for mk, mv in v.items()}} for k, v in sorted(buckets.items())]


def _detect_anomalies_from_daily(
    daily: List[Dict[str, Any]],
    acked_ids: set[str],
) -> List[Dict[str, Any]]:
    """Detect real statistical anomalies across daily resource totals."""
    if len(daily) < 2:
        return []

    resources = [
        ("electricity", "Electricity", "kWh"),
        ("water", "Water", "Litres"),
        ("fuel", "Fuel", "Litres"),
        ("plastic_kg", "Plastic Waste", "kg"),
        ("food_waste_kg", "Food Waste", "kg"),
    ]
    anomalies: List[Dict[str, Any]] = []
    for key, label, unit in resources:
        vals = [float(day[key]) for day in daily]
        non_zero = [v for v in vals if v > 0]
        if len(non_zero) < 2:
            continue
        mean_val = sum(vals) / len(vals)
        if mean_val <= 0:
            continue
        variance = sum((v - mean_val) ** 2 for v in vals) / len(vals)
        std_val = math.sqrt(variance)

        for day in daily:
            actual = float(day[key])
            if actual <= 0:
                continue
            ratio = actual / mean_val
            z_score = (actual - mean_val) / std_val if std_val > 0 else 0.0
            if ratio >= 1.35 or z_score >= 1.6:
                dev_pct = round((ratio - 1.0) * 100.0, 1)
                low_exp = max(0.0, round(mean_val - std_val, 2))
                high_exp = round(mean_val + std_val, 2)
                if ratio >= 1.8 or z_score >= 2.2:
                    severity = "High"
                elif ratio >= 1.5 or z_score >= 1.8:
                    severity = "Medium"
                else:
                    severity = "Low"
                aid = hashlib.sha1(f"{key}:{day['date']}".encode("utf-8")).hexdigest()[:12]
                anomalies.append(
                    {
                        "id": aid,
                        "resource": key,
                        "resource_label": label,
                        "date": day["date"],
                        "actual_value": round(actual, 3),
                        "expected_low": low_exp,
                        "expected_high": high_exp,
                        "average_value": round(mean_val, 3),
                        "unit": unit,
                        "deviation_percentage": dev_pct,
                        "severity": severity,
                        "acknowledged": aid in acked_ids,
                        "explanation": (
                            f"{label} usage of {round(actual, 2)} {unit} on {day['date']} is "
                            f"{dev_pct}% above your recorded average ({round(mean_val, 2)} {unit})."
                        ),
                    }
                )
    anomalies.sort(key=lambda a: (a["acknowledged"], {"High": 0, "Medium": 1, "Low": 2}[a["severity"]], a["date"]))
    return anomalies


# ---------------------------------------------------------------------------
# 1. Sustainability Score
# ---------------------------------------------------------------------------

@router.get("/score")
async def get_sustainability_score(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Compute real Sustainability Score (0-100) and compare against previous 30 days."""
    today = datetime.now(timezone.utc).date()
    curr_start = (today - timedelta(days=29)).isoformat()
    curr_end = today.isoformat()
    prev_end = (today - timedelta(days=30)).isoformat()
    prev_start = (today - timedelta(days=59)).isoformat()

    col = database[USAGE_COLLECTION_NAME]
    curr_docs = await col.find(
        {"user_id": current_user.id, "date": {"$gte": curr_start, "$lte": curr_end}}
    ).to_list(length=2000)
    prev_docs = await col.find(
        {"user_id": current_user.id, "date": {"$gte": prev_start, "$lte": prev_end}}
    ).to_list(length=2000)

    goals_data = await list_goals(database=database, user_id=current_user.id)
    curr = _calc_score_from_docs(
        curr_docs,
        goals_data.summary.total_goals,
        goals_data.summary.overall_completion_percentage,
    )
    prev = _calc_score_from_docs(
        prev_docs,
        goals_data.summary.total_goals,
        goals_data.summary.overall_completion_percentage,
    )

    improvement_pct: Optional[float] = None
    if curr["score"] is not None and prev["score"] is not None and prev["score"] > 0:
        improvement_pct = round(((curr["score"] - prev["score"]) / prev["score"]) * 100.0, 1)

    return {
        **curr,
        "period_start": curr_start,
        "period_end": curr_end,
        "previous_score": prev["score"],
        "improvement_percentage": improvement_pct,
        "methodology": (
            "Weighted score: 30 pts tracking consistency, 45 pts daily CO2e efficiency, "
            "25 pts sustainability goals completion."
        ),
    }


# ---------------------------------------------------------------------------
# 2. Predictions (Real Historical Trend Forecast)
# ---------------------------------------------------------------------------

@router.get("/predictions")
async def get_predictions(
    horizon: int = Query(default=7, ge=1, le=30),
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Forecast next 7 or 30 days strictly from actual MongoDB usage history."""
    col = database[USAGE_COLLECTION_NAME]
    docs = await col.find({"user_id": current_user.id}).sort([("date", 1)]).to_list(length=2000)
    daily = _aggregate_daily(docs)

    if len(daily) < 3:
        return {
            "sufficient_data": False,
            "horizon_days": horizon,
            "historical_days": len(daily),
            "minimum_required_days": 3,
            "message": (
                f"At least 3 distinct days of recorded usage are needed to generate "
                f"reliable forecasts. You currently have {len(daily)} "
                f"{'day' if len(daily) == 1 else 'days'}."
            ),
            "methodology": "Damped linear trend regression with 1-std confidence bands.",
            "forecast": [],
            "history": daily[-14:],
            "totals": None,
        }

    elec_fc = _linear_forecast([d["electricity"] for d in daily], horizon)
    water_fc = _linear_forecast([d["water"] for d in daily], horizon)
    fuel_fc = _linear_forecast([d["fuel"] for d in daily], horizon)

    last_date = date_type.fromisoformat(daily[-1]["date"])
    forecast_points: List[Dict[str, Any]] = []
    tot_elec = tot_water = tot_fuel = tot_em = 0.0

    for idx in range(horizon):
        target_date = (last_date + timedelta(days=idx + 1)).isoformat()
        em = calculate_carbon_footprint(
            electricity=elec_fc[idx]["predicted"],
            water=water_fc[idx]["predicted"],
            fuel=fuel_fc[idx]["predicted"],
            fuel_type="petrol",
        )
        tot_elec += elec_fc[idx]["predicted"]
        tot_water += water_fc[idx]["predicted"]
        tot_fuel += fuel_fc[idx]["predicted"]
        tot_em += em["total_emissions"]
        forecast_points.append(
            {
                "date": target_date,
                "electricity": elec_fc[idx]["predicted"],
                "electricity_lower": elec_fc[idx]["lower"],
                "electricity_upper": elec_fc[idx]["upper"],
                "water": water_fc[idx]["predicted"],
                "water_lower": water_fc[idx]["lower"],
                "water_upper": water_fc[idx]["upper"],
                "fuel": fuel_fc[idx]["predicted"],
                "fuel_lower": fuel_fc[idx]["lower"],
                "fuel_upper": fuel_fc[idx]["upper"],
                "estimated_emissions": round(em["total_emissions"], 3),
            }
        )

    confidence = "High" if len(daily) >= 21 else ("Medium" if len(daily) >= 7 else "Low")
    return {
        "sufficient_data": True,
        "horizon_days": horizon,
        "historical_days": len(daily),
        "minimum_required_days": 3,
        "confidence": confidence,
        "methodology": (
            "Damped linear trend regression computed strictly from your recorded daily usage "
            "with 1-standard-deviation uncertainty bands. Emissions are calculated via "
            "EcoPulse deterministic Python emission factors (assuming petrol baseline for forecast)."
        ),
        "history": daily[-14:],
        "forecast": forecast_points,
        "totals": {
            "electricity": round(tot_elec, 2),
            "water": round(tot_water, 2),
            "fuel": round(tot_fuel, 2),
            "estimated_emissions": round(tot_em, 3),
            "unit": "kg CO2e",
        },
    }


# ---------------------------------------------------------------------------
# 3. Intelligent Anomaly Detection
# ---------------------------------------------------------------------------

@router.get("/anomalies")
async def list_anomalies(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Detect statistical spikes across the user's real usage history."""
    docs = await database[USAGE_COLLECTION_NAME].find({"user_id": current_user.id}).sort([("date", 1)]).to_list(length=2000)
    daily = _aggregate_daily(docs)

    ack_docs = await database[ANOMALY_ACKS_COLLECTION_NAME].find({"user_id": current_user.id}).to_list(length=500)
    acked_ids = {str(d["anomaly_id"]) for d in ack_docs}
    anomalies = _detect_anomalies_from_daily(daily, acked_ids)

    return {
        "anomalies": anomalies,
        "total_count": len(anomalies),
        "unacknowledged_count": sum(1 for a in anomalies if not a["acknowledged"]),
    }


@router.post("/anomalies/{anomaly_id}/acknowledge")
async def acknowledge_anomaly(
    anomaly_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Persist acknowledgement for a detected anomaly alert."""
    await database[ANOMALY_ACKS_COLLECTION_NAME].update_one(
        {"user_id": current_user.id, "anomaly_id": anomaly_id},
        {"$set": {"acknowledged_at": datetime.now(timezone.utc)}},
        upsert=True,
    )
    return {"status": "acknowledged", "anomaly_id": anomaly_id}


# ---------------------------------------------------------------------------
# 4. Dataset Import & Quality
# ---------------------------------------------------------------------------

class DatasetRow(BaseModel):
    date: str
    electricity: float = 0.0
    water: float = 0.0
    fuel: float = 0.0
    fuel_type: str = "petrol"
    plastic_kg: float = 0.0
    food_waste_kg: float = 0.0
    notes: str = ""


class DatasetImportRequest(BaseModel):
    dataset_name: str = Field(min_length=1, max_length=120)
    original_filename: Optional[str] = Field(default=None, max_length=200)
    source: str = Field(default="CSV Upload", max_length=120)
    category: Literal["mixed", "electricity", "water", "fuel"] = "mixed"
    reporting_frequency: Literal["monthly", "quarterly", "annual", "custom"] = "custom"
    reporting_period: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    start_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    allow_duplicate: bool = False
    rows: List[DatasetRow] = Field(min_length=1, max_length=1000)


@router.post("/datasets/import", status_code=status.HTTP_201_CREATED)
async def import_dataset(
    payload: DatasetImportRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Validate, import, calculate deterministic CO2e, classify & persist individual analysis."""
    if payload.start_date and payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="Reporting end date cannot be earlier than start date.")

    fingerprint = compute_dataset_fingerprint([r.model_dump() for r in payload.rows])
    if not payload.allow_duplicate:
        try:
            dup_imp = await database[DATASET_IMPORTS_COLLECTION_NAME].find_one(
                {"user_id": current_user.id, "content_sha256": fingerprint, "status": "completed"},
                {"_id": 1, "dataset_name": 1},
            )
            if dup_imp:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"This exact CSV dataset was already imported as '{dup_imp.get('dataset_name')}'. Open its analysis or enable re-import.",
                )
        except HTTPException:
            raise
        except Exception:
            pass

    existing_dates = set()
    cursor = database[USAGE_COLLECTION_NAME].find(
        {"user_id": current_user.id}, {"date": 1}
    )
    for d in await cursor.to_list(length=5000):
        if d.get("date"):
            existing_dates.add(str(d["date"]))

    valid_docs: List[Dict[str, Any]] = []
    seen_in_batch: set[str] = set()
    missing_rows = 0
    duplicate_rows = 0
    invalid_rows = 0
    warnings: List[str] = []
    errors: List[str] = []
    now = datetime.now(timezone.utc)

    for idx, row in enumerate(payload.rows, start=1):
        try:
            parsed_date = date_type.fromisoformat(row.date.strip()).isoformat()
        except ValueError:
            invalid_rows += 1
            errors.append(f"Row {idx}: invalid date '{row.date}'.")
            continue

        if min(row.electricity, row.water, row.fuel, row.plastic_kg, row.food_waste_kg) < 0:
            invalid_rows += 1
            errors.append(f"Row {idx}: negative reading detected on {parsed_date}.")
            continue

        if row.electricity == 0 and row.water == 0 and row.fuel == 0 and row.plastic_kg == 0 and row.food_waste_kg == 0:
            missing_rows += 1
            warnings.append(f"Row {idx} ({parsed_date}): all resource values are 0.")

        if parsed_date in existing_dates or parsed_date in seen_in_batch:
            duplicate_rows += 1
            warnings.append(f"Row {idx} ({parsed_date}): duplicate date already present; imported as separate entry.")

        seen_in_batch.add(parsed_date)
        ft = row.fuel_type.strip().lower()
        if ft not in ("petrol", "diesel", "lpg"):
            ft = "petrol"
            warnings.append(f"Row {idx} ({parsed_date}): unknown fuel_type normalized to petrol.")

        em_ft = "petrol" if ft == "lpg" else ft
        em = calculate_carbon_footprint(row.electricity, row.water, row.fuel, em_ft)
        valid_docs.append(
            {
                "user_id": current_user.id,
                "date": parsed_date,
                "electricity": round(float(row.electricity), 3),
                "water": round(float(row.water), 3),
                "fuel": round(float(row.fuel), 3),
                "fuel_type": ft,
                "plastic_kg": round(float(row.plastic_kg), 3),
                "food_waste_kg": round(float(row.food_waste_kg), 3),
                "notes": (row.notes.strip() or f"Imported: {payload.dataset_name}")[:500],
                "emissions": em,
                "dataset_name": payload.dataset_name.strip(),
                "created_at": now,
            }
        )

    dates = sorted(d["date"] for d in valid_docs)
    total = len(payload.rows)
    completeness = round((len(valid_docs) / total) * 100.0, 1) if total > 0 else 0.0
    suggested = suggest_reporting_period(dates)
    rep_freq = payload.reporting_frequency or suggested["reporting_frequency"]
    rep_start = payload.start_date or suggested["start_date"]
    rep_end = payload.end_date or suggested["end_date"]
    rep_period = payload.reporting_period or (rep_start[:7] if rep_start else suggested["reporting_period"])
    orig_fname = (payload.original_filename or f"{payload.dataset_name.strip()}.csv")[:200]

    import_record = {
        "user_id": current_user.id,
        "account_type": current_user.account_type or "household",
        "dataset_name": payload.dataset_name.strip(),
        "original_filename": orig_fname,
        "source": payload.source.strip(),
        "category": payload.category,
        "content_sha256": fingerprint,
        "reporting_frequency": rep_freq,
        "reporting_period": rep_period,
        "start_date": rep_start,
        "end_date": rep_end,
        "total_records": total,
        "valid_records": len(valid_docs),
        "missing_records": missing_rows,
        "duplicate_records": duplicate_rows,
        "invalid_records": invalid_rows,
        "date_coverage_start": dates[0] if dates else None,
        "date_coverage_end": dates[-1] if dates else None,
        "completeness_pct": completeness,
        "status": "completed" if valid_docs else "failed",
        "warnings": warnings[:25],
        "errors": errors[:25],
        "created_at": now,
    }
    res = await database[DATASET_IMPORTS_COLLECTION_NAME].insert_one(import_record)
    dataset_id = str(res.inserted_id)

    if valid_docs:
        for vd in valid_docs:
            vd["dataset_import_id"] = dataset_id
        await database[USAGE_COLLECTION_NAME].insert_many(valid_docs)

    analysis = None
    if valid_docs:
        try:
            analysis = await persist_dataset_analysis(
                database=database,
                user=current_user,
                dataset_id=dataset_id,
                original_filename=orig_fname,
                rows=valid_docs,
                reporting_frequency=rep_freq,
                reporting_period=rep_period,
                start_date=rep_start,
                end_date=rep_end,
                now=now,
            )
            import_record["analysis_id"] = analysis["id"]
            import_record["total_emissions_kg"] = analysis["total_emissions_kg"]
            import_record["classification_status"] = analysis["classification_status"]
            import_record["factor_version"] = analysis["factor_version"]
            import_record["reporting_label"] = analysis["reporting_label"]
        except Exception as exc:
            logger.error("Dataset analysis calculation error: %s", type(exc).__name__)
            warnings.append(f"Automatic emission analysis could not be saved: {type(exc).__name__}")

    import_record["id"] = dataset_id
    import_record.pop("_id", None)
    import_record["analysis"] = analysis
    return import_record


@router.get("/datasets/{dataset_id}/analysis")
async def read_dataset_analysis(
    dataset_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    try:
        return await get_or_build_dataset_analysis(database, current_user, dataset_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/datasets/{dataset_id}/recommendations", status_code=status.HTTP_201_CREATED)
async def create_dataset_recommendations(
    dataset_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    try:
        return await generate_dataset_recommendations(database, current_user, dataset_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except Exception as exc:
        logger.error("Dataset AI recommendation failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Unable to generate AI recommendations for this dataset.")


@router.get("/datasets/{dataset_id}/export-pdf")
async def download_dataset_pdf(
    dataset_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> StreamingResponse:
    import io as _io
    try:
        fname, pdf_bytes = await export_dataset_analysis_pdf(database, current_user, dataset_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return StreamingResponse(
        _io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"', "X-Report-Filename": fname},
    )


@router.get("/datasets/{dataset_id}/export-excel")
async def download_dataset_excel(
    dataset_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> StreamingResponse:
    import io as _io
    try:
        fname, xlsx_bytes = await export_dataset_analysis_excel(database, current_user, dataset_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return StreamingResponse(
        _io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"', "X-Report-Filename": fname},
    )


@router.get("/datasets")
async def list_dataset_imports(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Return import history and overall data quality metrics for the user."""
    imports_cursor = (
        database[DATASET_IMPORTS_COLLECTION_NAME]
        .find({"user_id": current_user.id})
        .sort([("created_at", -1)])
        .limit(50)
    )
    imports = []
    for doc in await imports_cursor.to_list(length=50):
        doc["id"] = str(doc.pop("_id"))
        imports.append(doc)

    usage_docs = await database[USAGE_COLLECTION_NAME].find({"user_id": current_user.id}).to_list(length=5000)
    date_counts: Dict[str, int] = defaultdict(int)
    missing_fields = 0
    for u in usage_docs:
        if u.get("date"):
            date_counts[str(u["date"])] += 1
        if float(u.get("electricity", 0)) == 0 and float(u.get("water", 0)) == 0 and float(u.get("fuel", 0)) == 0:
            missing_fields += 1

    all_dates = sorted(date_counts.keys())
    span_days = (
        (date_type.fromisoformat(all_dates[-1]) - date_type.fromisoformat(all_dates[0])).days + 1
        if len(all_dates) >= 2
        else len(all_dates)
    )
    coverage_pct = round((len(all_dates) / span_days) * 100.0, 1) if span_days > 0 else 0.0
    duplicate_dates = sum(1 for c in date_counts.values() if c > 1)
    daily = _aggregate_daily(usage_docs)
    outliers = len(_detect_anomalies_from_daily(daily, set()))

    return {
        "imports": imports,
        "quality": {
            "total_records": len(usage_docs),
            "unique_days": len(all_dates),
            "date_coverage_start": all_dates[0] if all_dates else None,
            "date_coverage_end": all_dates[-1] if all_dates else None,
            "completeness_pct": coverage_pct,
            "duplicate_dates": duplicate_dates,
            "zero_reading_records": missing_fields,
            "outlier_alerts": outliers,
        },
    }


# ---------------------------------------------------------------------------
# 5. Notifications Center
# ---------------------------------------------------------------------------

@router.get("/notifications")
async def get_notifications(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Build real notifications from anomalies, goals, missing records, and reports."""
    read_docs = await database[NOTIFICATION_READS_COLLECTION_NAME].find({"user_id": current_user.id}).to_list(length=500)
    read_ids = {str(d["notification_id"]) for d in read_docs}
    now = datetime.now(timezone.utc)
    today = now.date()

    items: List[Dict[str, Any]] = []

    # 1. Usage anomalies
    usage_docs = await database[USAGE_COLLECTION_NAME].find({"user_id": current_user.id}).sort([("date", -1)]).to_list(length=500)
    daily = _aggregate_daily(usage_docs)
    for anom in _detect_anomalies_from_daily(daily, set())[:5]:
        nid = f"anom-{anom['id']}"
        items.append(
            {
                "id": nid,
                "type": "high_electricity" if anom["resource"] == "electricity" else "anomaly",
                "title": f"{anom['severity']} {anom['resource_label']} Usage Alert",
                "message": anom["explanation"],
                "timestamp": anom["date"],
                "read": nid in read_ids,
                "severity": anom["severity"],
            }
        )

    # 2. Missing historical records reminder
    if not usage_docs:
        nid = "missing-no-records"
        items.append(
            {
                "id": nid,
                "type": "missing_records",
                "title": "Start Tracking Your Consumption",
                "message": "No daily resource records found yet. Log usage or import a CSV dataset to unlock analytics and predictions.",
                "timestamp": today.isoformat(),
                "read": nid in read_ids,
                "severity": "Medium",
            }
        )
    else:
        latest_date = date_type.fromisoformat(str(usage_docs[0]["date"]))
        gap = (today - latest_date).days
        if gap >= 3:
            nid = f"missing-gap-{latest_date.isoformat()}"
            items.append(
                {
                    "id": nid,
                    "type": "missing_records",
                    "title": "Missing Recent Records",
                    "message": f"Your last logged entry was {gap} days ago ({latest_date.isoformat()}). Keep your streak alive!",
                    "timestamp": today.isoformat(),
                    "read": nid in read_ids,
                    "severity": "Low",
                }
            )

    # 3. Goal milestones & approaching deadlines
    goals_data = await list_goals(database=database, user_id=current_user.id)
    for g in goals_data.goals:
        if g.status == "Completed":
            nid = f"goal-done-{g.id}"
            items.append(
                {
                    "id": nid,
                    "type": "goal_completed",
                    "title": f"Goal Completed: {g.title}",
                    "message": f"Congratulations! You achieved your target of {g.target_value} {g.unit}.",
                    "timestamp": (g.completed_at or g.updated_at).isoformat(),
                    "read": nid in read_ids,
                    "severity": "Low",
                }
            )
        elif g.status == "Overdue":
            nid = f"goal-overdue-{g.id}"
            items.append(
                {
                    "id": nid,
                    "type": "goal_deadline",
                    "title": f"Goal Overdue: {g.title}",
                    "message": f"Deadline ({g.deadline}) has passed with {g.remaining_value} {g.unit} remaining.",
                    "timestamp": g.deadline,
                    "read": nid in read_ids,
                    "severity": "High",
                }
            )
        else:
            days_left = (date_type.fromisoformat(g.deadline) - today).days
            if 0 <= days_left <= 7:
                nid = f"goal-soon-{g.id}"
                items.append(
                    {
                        "id": nid,
                        "type": "goal_deadline",
                        "title": f"Goal Deadline Approaching: {g.title}",
                        "message": f"Due in {days_left} {'day' if days_left == 1 else 'days'} ({g.completion_percentage:.1f}% complete).",
                        "timestamp": g.deadline,
                        "read": nid in read_ids,
                        "severity": "Medium",
                    }
                )

    # 4. Recent reports
    rep_cursor = database[REPORT_HISTORY_COLLECTION_NAME].find({"user_id": current_user.id}).sort([("created_at", -1)]).limit(3)
    for rep in await rep_cursor.to_list(length=3):
        nid = f"report-{rep['_id']}"
        items.append(
            {
                "id": nid,
                "type": "report_generated",
                "title": f"Report Generated: {rep.get('title', 'Sustainability Report')}",
                "message": f"Period {rep.get('start_date')} to {rep.get('end_date')} ({rep.get('record_count', 0)} records).",
                "timestamp": rep["created_at"].isoformat(),
                "read": nid in read_ids,
                "severity": "Low",
            }
        )

    unread = sum(1 for item in items if not item["read"])
    return {"notifications": items, "total_count": len(items), "unread_count": unread}


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    await database[NOTIFICATION_READS_COLLECTION_NAME].update_one(
        {"user_id": current_user.id, "notification_id": notification_id},
        {"$set": {"read_at": datetime.now(timezone.utc)}},
        upsert=True,
    )
    return {"status": "read", "id": notification_id}


class BulkReadRequest(BaseModel):
    notification_ids: List[str] = Field(default_factory=list)


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    payload: BulkReadRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    now = datetime.now(timezone.utc)
    for nid in payload.notification_ids[:200]:
        await database[NOTIFICATION_READS_COLLECTION_NAME].update_one(
            {"user_id": current_user.id, "notification_id": nid},
            {"$set": {"read_at": now}},
            upsert=True,
        )
    return {"status": "all_read", "count": len(payload.notification_ids[:200])}


# ---------------------------------------------------------------------------
# 6. Challenges, Achievements & Environmental Impact Savings
# ---------------------------------------------------------------------------

@router.get("/achievements")
async def get_achievements_and_impact(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    """Compute real challenges, badges, and measured impact strictly from MongoDB."""
    usage_docs = await database[USAGE_COLLECTION_NAME].find({"user_id": current_user.id}).sort([("date", -1)]).to_list(length=2000)
    goals_data = await list_goals(database=database, user_id=current_user.id)
    recs_count = await database[RECOMMENDATIONS_COLLECTION_NAME].count_documents({"user_id": current_user.id})
    reports_count = await database[REPORT_HISTORY_COLLECTION_NAME].count_documents({"user_id": current_user.id})

    daily = _aggregate_daily(usage_docs)
    days_logged = len(daily)
    zero_plastic_days = sum(1 for d in daily if d["plastic_kg"] == 0 and (d["electricity"] > 0 or d["water"] > 0 or d["fuel"] > 0))
    low_water_days = sum(1 for d in daily if 0 < d["water"] <= 120)
    low_elec_days = sum(1 for d in daily if 0 < d["electricity"] <= 12)
    low_fuel_days = sum(1 for d in daily if d["fuel"] <= 1.5 and (d["electricity"] > 0 or d["water"] > 0))

    challenges = [
        {
            "id": "plastic-free",
            "title": "Plastic-Free Challenge",
            "description": "Log 7 active days with 0 kg recorded plastic waste.",
            "current": min(7, zero_plastic_days),
            "target": 7,
            "unit": "days",
            "progress_pct": round(min(100.0, (zero_plastic_days / 7.0) * 100.0), 1),
            "completed": zero_plastic_days >= 7,
        },
        {
            "id": "water-saver",
            "title": "Water Saver Challenge",
            "description": "Maintain daily water usage at or below 120 Litres for 7 days.",
            "current": min(7, low_water_days),
            "target": 7,
            "unit": "days",
            "progress_pct": round(min(100.0, (low_water_days / 7.0) * 100.0), 1),
            "completed": low_water_days >= 7,
        },
        {
            "id": "energy-saver",
            "title": "Energy Saver Challenge",
            "description": "Keep daily electricity usage at or below 12 kWh for 7 days.",
            "current": min(7, low_elec_days),
            "target": 7,
            "unit": "days",
            "progress_pct": round(min(100.0, (low_elec_days / 7.0) * 100.0), 1),
            "completed": low_elec_days >= 7,
        },
        {
            "id": "fuel-reduction",
            "title": "Fuel Reduction Challenge",
            "description": "Limit daily fuel consumption to 1.5 Litres or less for 5 days.",
            "current": min(5, low_fuel_days),
            "target": 5,
            "unit": "days",
            "progress_pct": round(min(100.0, (low_fuel_days / 5.0) * 100.0), 1),
            "completed": low_fuel_days >= 5,
        },
    ]

    badges = [
        {
            "id": "first-step",
            "title": "Green Starter",
            "description": "Record your first daily consumption entry.",
            "earned": days_logged >= 1,
        },
        {
            "id": "week-tracker",
            "title": "Consistency Hero",
            "description": "Track usage across 7 distinct days.",
            "earned": days_logged >= 7,
        },
        {
            "id": "ai-planner",
            "title": "AI Eco-Planner",
            "description": "Generate personalized Groq AI sustainability recommendations.",
            "earned": recs_count >= 1,
        },
        {
            "id": "goal-achiever",
            "title": "Goal Achiever",
            "description": "Complete at least one personal sustainability goal.",
            "earned": goals_data.summary.completed_goals >= 1,
        },
        {
            "id": "report-author",
            "title": "Impact Reporter",
            "description": "Generate your first PDF sustainability report.",
            "earned": reports_count >= 1,
        },
    ]

    # Measured Environmental Impact Savings (only when comparable baseline exists!)
    today = datetime.now(timezone.utc).date()
    curr_start = (today - timedelta(days=29)).isoformat()
    prev_end = (today - timedelta(days=30)).isoformat()
    prev_start = (today - timedelta(days=59)).isoformat()
    curr_period = [d for d in daily if curr_start <= d["date"] <= today.isoformat()]
    prev_period = [d for d in daily if prev_start <= d["date"] <= prev_end]

    impact: Dict[str, Any] = {"has_baseline": False}
    if curr_period and prev_period:
        c_em = sum(d["total_emissions"] for d in curr_period)
        p_em = sum(d["total_emissions"] for d in prev_period)
        c_el = sum(d["electricity"] for d in curr_period)
        p_el = sum(d["electricity"] for d in prev_period)
        c_wa = sum(d["water"] for d in curr_period)
        p_wa = sum(d["water"] for d in prev_period)
        c_fu = sum(d["fuel"] for d in curr_period)
        p_fu = sum(d["fuel"] for d in prev_period)
        impact = {
            "has_baseline": True,
            "co2e_avoided": round(p_em - c_em, 3),
            "electricity_saved": round(p_el - c_el, 2),
            "water_saved": round(p_wa - c_wa, 2),
            "fuel_saved": round(p_fu - c_fu, 2),
            "baseline_emissions": round(p_em, 3),
            "current_emissions": round(c_em, 3),
            "improvement_pct": round(((p_em - c_em) / p_em) * 100.0, 1) if p_em > 0 else None,
        }

    return {
        "challenges": challenges,
        "badges": badges,
        "earned_count": sum(1 for b in badges if b["earned"]),
        "impact": impact,
    }


# ---------------------------------------------------------------------------
# 7. Knowledge Hub (Real RAG Markdown Docs)
# ---------------------------------------------------------------------------

@router.get("/knowledge")
async def list_knowledge_hub(
    _current_user: UserResponse = Depends(get_current_user),
) -> dict:
    """Serve actual curated RAG knowledge documents — zero fabricated external links."""
    settings = get_settings()
    docs_dir = Path(settings.rag_documents_dir)
    if not docs_dir.is_absolute():
        docs_dir = Path(__file__).resolve().parents[3] / docs_dir

    articles: List[Dict[str, Any]] = []
    if docs_dir.exists():
        for fp in sorted(docs_dir.iterdir()):
            if not fp.is_file() or fp.suffix.lower() != ".md" or fp.name.lower() == "readme.md":
                continue
            raw = fp.read_text(encoding="utf-8").strip()
            lines = raw.splitlines()
            title = lines[0].lstrip("# ").strip() if lines else fp.stem.replace("_", " ").title()
            body_lines = [ln.strip() for ln in lines[1:] if ln.strip() and not ln.strip().startswith("#")]
            summary = " ".join(body_lines)[:210].rstrip() + "..."
            articles.append(
                {
                    "id": fp.stem,
                    "filename": fp.name,
                    "title": title,
                    "summary": summary,
                    "content": raw,
                    "category": fp.stem.split("_")[0].title(),
                }
            )

    quick_facts = [
        "Grid electricity default factor in EcoPulse is 0.716 kg CO2e per kWh (provisional estimate).",
        "Petrol tailpipe combustion uses 2.31 kg CO2e/litre; diesel uses 2.68 kg CO2e/litre.",
        "Raising AC thermostats to 24-26 °C with ceiling fans reduces compressor energy demand.",
        "Washing laundry in cold water with full loads cuts energy spent heating water.",
        "Checking your water meter overnight helps detect silent leaks early.",
        "Home composting keeps organic food scraps out of landfills and avoids methane buildup.",
    ]

    quizzes = [
        {
            "id": "q1",
            "question": "Which EcoPulse default fuel factor is higher per litre?",
            "options": ["Petrol (2.31)", "Diesel (2.68)", "Both are identical"],
            "answer_index": 1,
            "source": "carbon_accounting_methodology.md",
        },
        {
            "id": "q2",
            "question": "What AC temperature range is recommended in EcoPulse's energy guide to cut cooling load?",
            "options": ["16-18 °C", "24-26 °C", "30-32 °C"],
            "answer_index": 1,
            "source": "electricity_efficiency.md",
        },
        {
            "id": "q3",
            "question": "Why should ethylene-producing fruits like bananas be stored separately?",
            "options": ["They freeze faster", "They accelerate ripening and spoilage in nearby produce", "They absorb water"],
            "answer_index": 1,
            "source": "food_waste_reduction.md",
        },
    ]

    return {"articles": articles, "quick_facts": quick_facts, "quizzes": quizzes}


# ---------------------------------------------------------------------------
# 8. Settings & Preferences
# ---------------------------------------------------------------------------

class UserPreferencesUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    email_alerts: bool = True
    anomaly_alerts: bool = True
    goal_reminders: bool = True
    monthly_report_digest: bool = False
    electricity_unit: str = "kWh"
    water_unit: str = "Litres"
    fuel_unit: str = "Litres"
    preferred_fuel_type: Literal["petrol", "diesel"] = "petrol"
    daily_carbon_target: float = Field(default=15.0, ge=0, le=1000)


@router.get("/settings/preferences")
async def get_user_preferences(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    doc = await database[USERS_COLLECTION_NAME].find_one(
        {"_id": ObjectId(current_user.id)}, {"password_hash": 0}
    )
    prefs = (doc or {}).get("preferences") or {}
    return {
        "name": current_user.name,
        "email": current_user.email,
        "email_alerts": bool(prefs.get("email_alerts", True)),
        "anomaly_alerts": bool(prefs.get("anomaly_alerts", True)),
        "goal_reminders": bool(prefs.get("goal_reminders", True)),
        "monthly_report_digest": bool(prefs.get("monthly_report_digest", False)),
        "electricity_unit": prefs.get("electricity_unit", "kWh"),
        "water_unit": prefs.get("water_unit", "Litres"),
        "fuel_unit": prefs.get("fuel_unit", "Litres"),
        "preferred_fuel_type": prefs.get("preferred_fuel_type", "petrol"),
        "daily_carbon_target": float(prefs.get("daily_carbon_target", 15.0)),
    }


@router.put("/settings/preferences")
async def update_user_preferences(
    payload: UserPreferencesUpdate,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    prefs = {
        "email_alerts": payload.email_alerts,
        "anomaly_alerts": payload.anomaly_alerts,
        "goal_reminders": payload.goal_reminders,
        "monthly_report_digest": payload.monthly_report_digest,
        "electricity_unit": payload.electricity_unit,
        "water_unit": payload.water_unit,
        "fuel_unit": payload.fuel_unit,
        "preferred_fuel_type": payload.preferred_fuel_type,
        "daily_carbon_target": payload.daily_carbon_target,
    }
    update_doc: Dict[str, Any] = {"preferences": prefs}
    if payload.name and payload.name.strip():
        update_doc["name"] = payload.name.strip()

    await database[USERS_COLLECTION_NAME].update_one(
        {"_id": ObjectId(current_user.id)}, {"$set": update_doc}
    )
    return {
        "name": update_doc.get("name", current_user.name),
        "email": current_user.email,
        **prefs,
    }


# ---------------------------------------------------------------------------
# 9. Report History & CSV Export
# ---------------------------------------------------------------------------

@router.get("/reports/history")
async def list_report_history(
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> dict:
    cursor = (
        database[REPORT_HISTORY_COLLECTION_NAME]
        .find({"user_id": current_user.id})
        .sort([("created_at", -1)])
        .limit(30)
    )
    reports = []
    for doc in await cursor.to_list(length=30):
        doc["id"] = str(doc.pop("_id"))
        reports.append(doc)
    return {"reports": reports}


class CsvExportRequest(BaseModel):
    range: Literal["7d", "30d", "90d", "custom"] = "30d"
    start_date: Optional[date_type] = None
    end_date: Optional[date_type] = None


@router.post("/reports/export-csv")
async def export_usage_csv(
    payload: CsvExportRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> StreamingResponse:
    """Export the authenticated user's usage records for a period as CSV."""
    try:
        _, s_date, e_date, _ = resolve_date_range(
            range_key=payload.range,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))

    docs = await database[USAGE_COLLECTION_NAME].find(
        {
            "user_id": current_user.id,
            "date": {"$gte": s_date.isoformat(), "$lte": e_date.isoformat()},
        }
    ).sort([("date", 1)]).to_list(length=5000)

    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "date", "electricity_kwh", "water_litres", "fuel_litres", "fuel_type",
        "plastic_kg", "food_waste_kg", "electricity_emissions_kg_co2e",
        "water_emissions_kg_co2e", "fuel_emissions_kg_co2e", "total_emissions_kg_co2e", "notes"
    ])
    for doc in docs:
        em = doc.get("emissions") or {}
        writer.writerow([
            doc.get("date", ""),
            doc.get("electricity", 0),
            doc.get("water", 0),
            doc.get("fuel", 0),
            doc.get("fuel_type", "petrol"),
            doc.get("plastic_kg", 0),
            doc.get("food_waste_kg", 0),
            em.get("electricity_emissions", 0),
            em.get("water_emissions", 0),
            em.get("fuel_emissions", 0),
            em.get("total_emissions", 0),
            doc.get("notes", ""),
        ])

    filename = f"ecopulse_usage_{s_date.isoformat()}_to_{e_date.isoformat()}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Report-Filename": filename,
        },
    )
