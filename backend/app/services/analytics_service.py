"""Deterministic analytics service using existing MongoDB usage records and carbon factors."""

from collections import defaultdict
from datetime import date as date_type, datetime, timedelta, timezone
import json
from typing import Any, Dict, List, Optional, Tuple

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.database import EMISSION_CALCULATIONS_COLLECTION_NAME, USAGE_COLLECTION_NAME
from app.schemas.analytics import (
    AnalyticsAIInsightsResponse,
    AnalyticsInsights,
    AnalyticsKPIs,
    AnalyticsRangeKey,
    AnalyticsResponse,
    DailyAnalyticsPoint,
    HighestDayInfo,
    MonthlyComparisonPoint,
    PeriodComparison,
    ResourceTrend,
    SourceBreakdownItem,
    TrendDirection,
    WeeklyComparisonPoint,
)
from app.services.carbon_service import calculate_carbon_footprint
from app.services.recommendation_service import (
    NoUsageDataError,
    RecommendationConfigError,
    RecommendationUpstreamError,
    call_groq_llm,
    is_groq_api_key_configured,
)
from app.core.config import get_settings

_RANGE_PRESET_DAYS: Dict[str, int] = {
    "7d": 7,
    "30d": 30,
    "90d": 90,
}

_SOURCE_LABELS: Dict[str, str] = {
    "electricity": "Electricity",
    "water": "Water",
    "fuel": "Fuel",
}

_SOURCE_UNITS: Dict[str, str] = {
    "electricity": "kWh",
    "water": "Litres",
    "fuel": "Litres",
}

_AI_DISCLAIMER = (
    "All numerical values are calculated deterministically from your recorded usage. "
    "AI text is provided only for interpretation and suggestions, not guaranteed savings."
)


def resolve_date_range(
    range_key: AnalyticsRangeKey = "30d",
    start_date: Optional[date_type] = None,
    end_date: Optional[date_type] = None,
    today: Optional[date_type] = None,
) -> Tuple[AnalyticsRangeKey, date_type, date_type, int]:
    """Validate and resolve the requested date range into concrete dates."""
    current_day = today or datetime.now(timezone.utc).date()

    if range_key == "custom" or (start_date is not None or end_date is not None):
        if start_date is None or end_date is None:
            raise ValueError(
                "Both start_date and end_date are required for a custom date range."
            )
        if start_date > end_date:
            raise ValueError("start_date cannot be after end_date.")
        period_days = (end_date - start_date).days + 1
        return "custom", start_date, end_date, period_days

    if range_key == "all":
        return "all", date_type(2000, 1, 1), current_day + timedelta(days=365), 1

    days = _RANGE_PRESET_DAYS.get(range_key, 30)
    resolved_end = current_day
    resolved_start = current_day - timedelta(days=days - 1)
    return range_key, resolved_start, resolved_end, days


def _compute_record_emissions(doc: Dict[str, Any]) -> Dict[str, float]:
    """Recalculate emissions deterministically via the existing carbon service or stored report math."""
    if doc.get("_record_source") == "monthly_report":
        return {
            "electricity_emissions": float(doc.get("electricity_emissions_kg") or 0.0),
            "water_emissions": float(doc.get("water_emissions_kg") or 0.0),
            "fuel_emissions": float(doc.get("fuel_emissions_kg") or 0.0),
            "total_emissions": float(doc.get("total_emissions_kg") or 0.0),
        }

    electricity = max(0.0, float(doc.get("electricity", 0.0)))
    water = max(0.0, float(doc.get("water", 0.0)))
    fuel = max(0.0, float(doc.get("fuel", 0.0)))
    fuel_type = str(doc.get("fuel_type", "petrol")).strip().lower()
    if fuel_type not in ("petrol", "diesel"):
        fuel_type = "petrol"

    return calculate_carbon_footprint(
        electricity=electricity,
        water=water,
        fuel=fuel,
        fuel_type=fuel_type,
    )


async def _fetch_unified_records(
    database: AsyncIOMotorDatabase,
    user_id: str,
    start_date: date_type,
    end_date: date_type,
    account_type: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], int, int]:
    """Unified aggregation merging daily usage_records and primary confirmed monthly reports.

    Strict anti-double-counting rules:
    - Excludes `dataset_import` emission_calculations (already stored in usage_records).
    - Excludes `supporting_document` utility bills (verification only).
    - Isolates organization vs household emission_calculations when account_type is known.
    """
    usage_docs = await _fetch_usage_docs(database, user_id, start_date, end_date)
    for u in usage_docs:
        u["_record_source"] = "daily_usage"

    monthly_docs: List[Dict[str, Any]] = []
    try:
        calc_col = database[EMISSION_CALCULATIONS_COLLECTION_NAME]
        query: Dict[str, Any] = {"user_id": user_id}
        if account_type in ("organization", "household"):
            query["account_type"] = account_type
        raw_calcs = await calc_col.find(query).to_list(length=500)
        for c in raw_calcs:
            # Skip CSV dataset imports (already in usage_records) and supporting docs
            if c.get("source_type") == "dataset_import":
                continue
            if c.get("document_role") == "supporting_document":
                continue
            rp = str(c.get("reporting_period") or "")
            anchor_str = c.get("end_date") or c.get("start_date") or (f"{rp}-01" if len(rp) == 7 else "")
            if not anchor_str:
                continue
            try:
                anchor = date_type.fromisoformat(str(anchor_str)[:10])
            except ValueError:
                continue
            if start_date <= anchor <= end_date:
                monthly_docs.append({
                    "_record_source": "monthly_report",
                    "date": anchor.isoformat(),
                    "electricity": float(c.get("electricity_kwh") or 0.0),
                    "water": float(c.get("water_litres") or 0.0),
                    "fuel": float(c.get("fuel_litres") or 0.0),
                    "fuel_type": c.get("fuel_type") or "petrol",
                    "electricity_emissions_kg": c.get("electricity_emissions_kg"),
                    "water_emissions_kg": c.get("water_emissions_kg"),
                    "fuel_emissions_kg": c.get("fuel_emissions_kg"),
                    "total_emissions_kg": c.get("total_emissions_kg"),
                    "factor_version": c.get("factor_version"),
                    "reporting_period": rp,
                })
    except Exception:
        # Keep backward compatibility for mock DBs missing emission_calculations
        monthly_docs = []

    combined = sorted(usage_docs + monthly_docs, key=lambda d: str(d.get("date", "")))
    return combined, len(usage_docs), len(monthly_docs)


async def _fetch_usage_docs(
    database: AsyncIOMotorDatabase,
    user_id: str,
    start_date: date_type,
    end_date: date_type,
) -> List[Dict[str, Any]]:
    """Fetch user-scoped usage documents inside an inclusive ISO date range."""
    collection = database[USAGE_COLLECTION_NAME]
    query = {
        "user_id": user_id,
        "date": {
            "$gte": start_date.isoformat(),
            "$lte": end_date.isoformat(),
        },
    }
    cursor = collection.find(query).sort([("date", 1), ("created_at", 1)])
    return await cursor.to_list(length=5000)


def _compute_resource_trend(
    daily_points: List[DailyAnalyticsPoint],
    resource: str,
) -> ResourceTrend:
    label = _SOURCE_LABELS[resource]
    unit = _SOURCE_UNITS[resource]
    if len(daily_points) < 2:
        return ResourceTrend(
            resource=resource,  # type: ignore[arg-type]
            label=label,
            direction="insufficient_data",
            change_percentage=None,
            summary=f"Add more daily records to evaluate your {label.lower()} trend.",
        )

    midpoint = len(daily_points) // 2
    earlier_slice = daily_points[:midpoint]
    later_slice = daily_points[midpoint:]

    earlier_avg = sum(getattr(p, resource) for p in earlier_slice) / len(earlier_slice)
    later_avg = sum(getattr(p, resource) for p in later_slice) / len(later_slice)

    if earlier_avg <= 0:
        if later_avg <= 0:
            return ResourceTrend(
                resource=resource,  # type: ignore[arg-type]
                label=label,
                direction="stable",
                change_percentage=0.0,
                summary=f"{label} usage remained at 0 {unit} across this period.",
            )
        return ResourceTrend(
            resource=resource,  # type: ignore[arg-type]
            label=label,
            direction="increasing",
            change_percentage=None,
            summary=(
                f"{label} usage rose from 0 {unit}/day to an average of "
                f"{round(later_avg, 2)} {unit}/day in the later half of this period."
            ),
        )

    change_pct = round(((later_avg - earlier_avg) / earlier_avg) * 100.0, 1)
    if change_pct >= 5.0:
        direction: TrendDirection = "increasing"
        summary = (
            f"{label} usage increased by {abs(change_pct)}% comparing the second half "
            f"({round(later_avg, 2)} {unit}/day) to the first half "
            f"({round(earlier_avg, 2)} {unit}/day)."
        )
    elif change_pct <= -5.0:
        direction = "decreasing"
        summary = (
            f"{label} usage decreased by {abs(change_pct)}% comparing the second half "
            f"({round(later_avg, 2)} {unit}/day) to the first half "
            f"({round(earlier_avg, 2)} {unit}/day)."
        )
    else:
        direction = "stable"
        summary = (
            f"{label} usage stayed relatively stable (change: {change_pct:+.1f}%) "
            f"within this period."
        )

    return ResourceTrend(
        resource=resource,  # type: ignore[arg-type]
        label=label,
        direction=direction,
        change_percentage=change_pct,
        summary=summary,
    )


def _build_reduction_opportunities(
    source_breakdown: List[SourceBreakdownItem],
    highest_source: Optional[str],
    highest_day: Optional[HighestDayInfo],
    resource_trends: List[ResourceTrend],
    record_count: int,
) -> List[str]:
    if record_count == 0:
        return []

    opportunities: List[str] = []
    source_map = {item.source: item for item in source_breakdown}

    if highest_source and highest_source in source_map:
        top_item = source_map[highest_source]
        if highest_source == "electricity":
            opportunities.append(
                f"Electricity generates {top_item.percentage}% of your emissions "
                f"({top_item.emissions} kg CO2e). Prioritizing AC thermostat adjustments, "
                f"LED lighting, and switching off standby loads offers the highest impact."
            )
        elif highest_source == "fuel":
            opportunities.append(
                f"Fuel generates {top_item.percentage}% of your emissions "
                f"({top_item.emissions} kg CO2e). Combining short trips, carpooling, or "
                f"using public transit can meaningfully lower this share."
            )
        elif highest_source == "water":
            opportunities.append(
                f"Water represents {top_item.percentage}% of your emissions "
                f"({top_item.emissions} kg CO2e). Checking for leaks and installing "
                f"low-flow fixtures helps reduce daily consumption."
            )

    if highest_day is not None and record_count > 1:
        opportunities.append(
            f"Review activities on {highest_day.date}, your highest-emission day "
            f"({highest_day.total_emissions} kg CO2e: {highest_day.electricity} kWh, "
            f"{highest_day.water} L water, {highest_day.fuel} L fuel)."
        )

    for trend in resource_trends:
        if trend.direction == "increasing":
            opportunities.append(
                f"Your {trend.label.lower()} consumption is trending upward — setting a "
                f"daily reduction goal in My Goals can help reverse this trend."
            )

    return opportunities


async def compute_analytics(
    database: AsyncIOMotorDatabase,
    user_id: str,
    range_key: AnalyticsRangeKey = "30d",
    start_date: Optional[date_type] = None,
    end_date: Optional[date_type] = None,
    account_type: Optional[str] = None,
) -> AnalyticsResponse:
    """Compute complete sustainability analytics strictly from the user's unified MongoDB records."""
    resolved_key, resolved_start, resolved_end, period_days = resolve_date_range(
        range_key=range_key,
        start_date=start_date,
        end_date=end_date,
    )

    docs, daily_count, monthly_count = await _fetch_unified_records(
        database, user_id, resolved_start, resolved_end, account_type=account_type
    )

    # For range='all', tighten displayed bounds & period_days to actual data coverage
    if resolved_key == "all" and docs:
        actual_dates = sorted(str(d["date"]) for d in docs if d.get("date"))
        resolved_start = date_type.fromisoformat(actual_dates[0])
        resolved_end = date_type.fromisoformat(actual_dates[-1])
        period_days = max(1, (resolved_end - resolved_start).days + 1)

    prev_end = resolved_start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=period_days - 1)
    prev_docs, _, _ = (
        ([], 0, 0)
        if resolved_key == "all"
        else await _fetch_unified_records(
            database, user_id, prev_start, prev_end, account_type=account_type
        )
    )

    # Compute available date span across ALL user data so UI can offer a quick hint when 30d is empty
    avail_start: Optional[str] = None
    avail_end: Optional[str] = None
    if not docs and resolved_key != "all":
        all_docs, _, _ = await _fetch_unified_records(
            database,
            user_id,
            date_type(2000, 1, 1),
            date_type.today() + timedelta(days=365),
            account_type=account_type,
        )
        if all_docs:
            all_dates = sorted(str(d["date"]) for d in all_docs if d.get("date"))
            avail_start = all_dates[0]
            avail_end = all_dates[-1]

    daily_buckets: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {
            "electricity": 0.0,
            "water": 0.0,
            "fuel": 0.0,
            "electricity_emissions": 0.0,
            "water_emissions": 0.0,
            "fuel_emissions": 0.0,
            "total_emissions": 0.0,
        }
    )
    weekly_buckets: Dict[Tuple[int, int], Dict[str, Any]] = {}
    monthly_buckets: Dict[str, Dict[str, Any]] = {}

    total_elec = 0.0
    total_water = 0.0
    total_fuel = 0.0
    total_elec_em = 0.0
    total_water_em = 0.0
    total_fuel_em = 0.0
    total_em = 0.0

    for doc in docs:
        d_str = str(doc["date"])
        d_obj = date_type.fromisoformat(d_str)
        elec = max(0.0, float(doc.get("electricity", 0.0)))
        water = max(0.0, float(doc.get("water", 0.0)))
        fuel = max(0.0, float(doc.get("fuel", 0.0)))
        em = _compute_record_emissions(doc)

        total_elec += elec
        total_water += water
        total_fuel += fuel
        total_elec_em += em["electricity_emissions"]
        total_water_em += em["water_emissions"]
        total_fuel_em += em["fuel_emissions"]
        total_em += em["total_emissions"]

        day_bucket = daily_buckets[d_str]
        day_bucket["electricity"] += elec
        day_bucket["water"] += water
        day_bucket["fuel"] += fuel
        day_bucket["electricity_emissions"] += em["electricity_emissions"]
        day_bucket["water_emissions"] += em["water_emissions"]
        day_bucket["fuel_emissions"] += em["fuel_emissions"]
        day_bucket["total_emissions"] += em["total_emissions"]

        iso_year, iso_week, _ = d_obj.isocalendar()
        week_start = d_obj - timedelta(days=d_obj.weekday())
        week_end = week_start + timedelta(days=6)
        w_key = (iso_year, iso_week)
        if w_key not in weekly_buckets:
            weekly_buckets[w_key] = {
                "week_label": f"{week_start.strftime('%b %d')}",
                "week_start": week_start.isoformat(),
                "week_end": week_end.isoformat(),
                "electricity": 0.0,
                "water": 0.0,
                "fuel": 0.0,
                "total_emissions": 0.0,
                "entry_count": 0,
            }
        wb = weekly_buckets[w_key]
        wb["electricity"] += elec
        wb["water"] += water
        wb["fuel"] += fuel
        wb["total_emissions"] += em["total_emissions"]
        wb["entry_count"] += 1

        m_key = d_obj.strftime("%Y-%m")
        if m_key not in monthly_buckets:
            monthly_buckets[m_key] = {
                "month_label": d_obj.strftime("%b %Y"),
                "month_key": m_key,
                "electricity": 0.0,
                "water": 0.0,
                "fuel": 0.0,
                "total_emissions": 0.0,
                "entry_count": 0,
            }
        mb = monthly_buckets[m_key]
        mb["electricity"] += elec
        mb["water"] += water
        mb["fuel"] += fuel
        mb["total_emissions"] += em["total_emissions"]
        mb["entry_count"] += 1

    # Previous period emissions computed deterministically
    prev_active_days = set()
    prev_total_em = 0.0
    for doc in prev_docs:
        prev_active_days.add(str(doc["date"]))
        prev_em = _compute_record_emissions(doc)
        prev_total_em += prev_em["total_emissions"]

    daily_trend = [
        DailyAnalyticsPoint(
            date=d_str,
            electricity=round(vals["electricity"], 3),
            water=round(vals["water"], 3),
            fuel=round(vals["fuel"], 3),
            electricity_emissions=round(vals["electricity_emissions"], 3),
            water_emissions=round(vals["water_emissions"], 3),
            fuel_emissions=round(vals["fuel_emissions"], 3),
            total_emissions=round(vals["total_emissions"], 3),
        )
        for d_str, vals in sorted(daily_buckets.items())
    ]

    weekly_comparison = [
        WeeklyComparisonPoint(
            week_label=wb["week_label"],
            week_start=wb["week_start"],
            week_end=wb["week_end"],
            electricity=round(wb["electricity"], 3),
            water=round(wb["water"], 3),
            fuel=round(wb["fuel"], 3),
            total_emissions=round(wb["total_emissions"], 3),
            entry_count=wb["entry_count"],
        )
        for _, wb in sorted(weekly_buckets.items())
    ]

    monthly_comparison = [
        MonthlyComparisonPoint(
            month_label=mb["month_label"],
            month_key=mb["month_key"],
            electricity=round(mb["electricity"], 3),
            water=round(mb["water"], 3),
            fuel=round(mb["fuel"], 3),
            total_emissions=round(mb["total_emissions"], 3),
            entry_count=mb["entry_count"],
        )
        for _, mb in sorted(monthly_buckets.items())
    ]

    active_days = len(daily_trend)
    avg_daily_emissions = round(total_em / active_days, 3) if active_days > 0 else 0.0
    prev_avg_daily = (
        round(prev_total_em / len(prev_active_days), 3)
        if prev_active_days
        else 0.0
    )

    change_pct: Optional[float] = None
    reduction_pct: Optional[float] = None
    if prev_total_em > 0:
        change_pct = round(((total_em - prev_total_em) / prev_total_em) * 100.0, 1)
        reduction_pct = round(((prev_total_em - total_em) / prev_total_em) * 100.0, 1)

    source_totals = [
        ("electricity", total_elec_em),
        ("water", total_water_em),
        ("fuel", total_fuel_em),
    ]
    source_breakdown = [
        SourceBreakdownItem(
            source=src,  # type: ignore[arg-type]
            label=_SOURCE_LABELS[src],
            emissions=round(val, 3),
            percentage=round((val / total_em) * 100.0, 1) if total_em > 0 else 0.0,
        )
        for src, val in source_totals
    ]

    highest_source: Optional[str] = None
    highest_share = 0.0
    if total_em > 0:
        top_src = max(source_breakdown, key=lambda item: item.emissions)
        highest_source = top_src.source
        highest_share = top_src.percentage

    highest_day: Optional[HighestDayInfo] = None
    if daily_trend:
        peak = max(daily_trend, key=lambda pt: pt.total_emissions)
        highest_day = HighestDayInfo(
            date=peak.date,
            total_emissions=peak.total_emissions,
            electricity=peak.electricity,
            water=peak.water,
            fuel=peak.fuel,
        )

    resource_trends = [
        _compute_resource_trend(daily_trend, "electricity"),
        _compute_resource_trend(daily_trend, "water"),
        _compute_resource_trend(daily_trend, "fuel"),
    ]

    reduction_opportunities = _build_reduction_opportunities(
        source_breakdown=source_breakdown,
        highest_source=highest_source,
        highest_day=highest_day,
        resource_trends=resource_trends,
        record_count=len(docs),
    )

    kpis = AnalyticsKPIs(
        total_carbon_footprint=round(total_em, 3),
        average_daily_emissions=avg_daily_emissions,
        total_electricity=round(total_elec, 3),
        total_water=round(total_water, 3),
        total_fuel=round(total_fuel, 3),
        carbon_reduction_percentage=reduction_pct,
        record_count=len(docs),
        daily_usage_count=daily_count,
        monthly_report_count=monthly_count,
        active_days=active_days,
        unit="kg CO2e",
    )

    insights = AnalyticsInsights(
        highest_emission_source=highest_source,
        highest_emission_share=highest_share,
        highest_consumption_day=highest_day,
        average_daily_emissions=avg_daily_emissions,
        period_comparison=PeriodComparison(
            previous_start_date=prev_start.isoformat(),
            previous_end_date=prev_end.isoformat(),
            previous_total_emissions=round(prev_total_em, 3),
            previous_avg_daily_emissions=prev_avg_daily,
            change_percentage=change_pct,
            reduction_percentage=reduction_pct,
        ),
        resource_trends=resource_trends,
        reduction_opportunities=reduction_opportunities,
    )

    data_sources: List[str] = []
    if daily_count > 0:
        data_sources.append("daily_usage")
    if monthly_count > 0:
        data_sources.append("monthly_report")

    return AnalyticsResponse(
        range_key=resolved_key,
        start_date=resolved_start.isoformat(),
        end_date=resolved_end.isoformat(),
        period_days=period_days,
        kpis=kpis,
        daily_trend=daily_trend,
        source_breakdown=source_breakdown,
        weekly_comparison=weekly_comparison,
        monthly_comparison=monthly_comparison,
        insights=insights,
        account_type=account_type,
        data_sources=data_sources,
        available_date_start=avail_start,
        available_date_end=avail_end,
    )


async def generate_analytics_ai_insights(
    database: AsyncIOMotorDatabase,
    user_id: str,
    range_key: AnalyticsRangeKey = "30d",
    start_date: Optional[date_type] = None,
    end_date: Optional[date_type] = None,
) -> AnalyticsAIInsightsResponse:
    """Use Groq AI strictly to explain precomputed deterministic analytics."""
    analytics = await compute_analytics(
        database=database,
        user_id=user_id,
        range_key=range_key,
        start_date=start_date,
        end_date=end_date,
    )
    if analytics.kpis.record_count == 0:
        raise NoUsageDataError(
            "No usage records found in the selected date range to explain."
        )

    settings = get_settings()
    if not is_groq_api_key_configured(settings.groq_api_key):
        raise RecommendationConfigError(
            "Groq API key is not configured. Set a valid GROQ_API_KEY in backend/.env."
        )

    system_prompt = (
        "You are EcoPulse's sustainability analytics assistant. Interpret the user's "
        "PRECOMPUTED deterministic analytics and return strictly valid JSON.\n\n"
        "Strict rules:\n"
        "1. NEVER invent, recalculate, or alter any numerical figure. Quote only numbers "
        "present in the provided JSON.\n"
        "2. Do not promise guaranteed savings; phrase benefits as potential estimates.\n"
        "3. Return a JSON object with exactly these keys:\n"
        "   - 'explanation': 2-3 clear sentences explaining what the numbers show.\n"
        "   - 'highlights': array of 2-4 concise bullet observations.\n"
        "   - 'suggestions': array of 2-4 practical reduction suggestions."
    )

    facts_payload = {
        "date_range": f"{analytics.start_date} to {analytics.end_date}",
        "kpis": analytics.kpis.model_dump(),
        "source_breakdown": [s.model_dump() for s in analytics.source_breakdown],
        "insights": analytics.insights.model_dump(),
    }
    user_prompt = (
        "Explain these precomputed sustainability analytics faithfully:\n"
        + json.dumps(facts_payload, indent=2)
    )

    raw_text, model_used = await call_groq_llm(system_prompt, user_prompt)
    try:
        parsed = json.loads(raw_text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise RecommendationUpstreamError(
            "AI service returned an invalid JSON response. Please try again."
        ) from exc

    if not isinstance(parsed, dict) or not str(parsed.get("explanation", "")).strip():
        raise RecommendationUpstreamError(
            "AI service response was missing an analytics explanation."
        )

    highlights = [
        str(item).strip()
        for item in (parsed.get("highlights") or [])
        if str(item).strip()
    ][:5]
    suggestions = [
        str(item).strip()
        for item in (parsed.get("suggestions") or [])
        if str(item).strip()
    ][:5]

    return AnalyticsAIInsightsResponse(
        explanation=str(parsed["explanation"]).strip(),
        highlights=highlights,
        suggestions=suggestions,
        model=model_used,
        disclaimer=_AI_DISCLAIMER,
    )
