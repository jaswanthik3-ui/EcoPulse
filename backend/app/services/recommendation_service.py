"""AI-powered sustainability recommendation service using Groq LLM."""

from datetime import datetime, timezone
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

import groq
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import get_settings
from app.core.database import (
    EMISSION_CALCULATIONS_COLLECTION_NAME,
    HOUSEHOLD_PROFILES_COLLECTION_NAME,
    ORGANIZATIONS_COLLECTION_NAME,
    RECOMMENDATIONS_COLLECTION_NAME,
)
from app.schemas.recommendations import (
    ConsumptionAnalysis,
    HighUsageAlert,
    RecommendationCategory,
    RecommendationHistoryResponse,
    RecommendationItem,
    RecommendationPriority,
    RecommendationSetResponse,
)
from app.schemas.usage import UsageHistoryResponse, UsageRecordResponse
from app.services.usage_service import get_usage_history

logger = logging.getLogger(__name__)

_PLACEHOLDER_GROQ_VALUES = (
    "",
    "your-groq-api-key",
    "replace-with-your-groq-api-key",
    "replace-with-groq-api-key",
)

_PRIORITY_RANK: Dict[str, int] = {"High": 0, "Medium": 1, "Low": 2}
_VALID_CATEGORIES = ("electricity", "water", "fuel", "waste", "lifestyle")
_DISCLAIMER = (
    "Recommendations are AI-generated from your recorded usage data. "
    "Expected benefits are estimates, not guaranteed savings."
)


class RecommendationError(Exception):
    """Base error for recommendation service failures."""


class NoUsageDataError(RecommendationError):
    """Raised when the user has no saved usage records to analyze."""


class RecommendationConfigError(RecommendationError):
    """Raised when Groq API key is missing, placeholder, or invalid."""


class RecommendationRateLimitError(RecommendationError):
    """Raised when the Groq API rate limit is exceeded."""


class RecommendationUpstreamError(RecommendationError):
    """Raised when the Groq API fails or returns invalid structured output."""


def is_groq_api_key_configured(api_key: Optional[str]) -> bool:
    """Return True if a non-placeholder Groq API key is configured."""
    cleaned = (api_key or "").strip()
    if not cleaned:
        return False
    lowered = cleaned.lower()
    return lowered not in _PLACEHOLDER_GROQ_VALUES and not lowered.startswith("your-")


def analyze_consumption(history: UsageHistoryResponse) -> ConsumptionAnalysis:
    """Analyze the authenticated user's actual usage records deterministically."""
    records = history.records
    count = len(records)

    if count == 0:
        return ConsumptionAnalysis(record_count=0)

    dates = sorted(record.date for record in records)
    total_elec = sum(r.electricity for r in records)
    total_water = sum(r.water for r in records)
    total_fuel = sum(r.fuel for r in records)

    total_elec_em = sum(r.emissions.electricity_emissions for r in records)
    total_water_em = sum(r.emissions.water_emissions for r in records)
    total_fuel_em = sum(r.emissions.fuel_emissions for r in records)
    total_em = sum(r.emissions.total_emissions for r in records)

    avg_elec = total_elec / count
    avg_water = total_water / count
    avg_fuel = total_fuel / count
    avg_em = total_em / count

    source_totals = {
        "electricity": total_elec_em,
        "water": total_water_em,
        "fuel": total_fuel_em,
    }
    dominant_source: Optional[str] = None
    if total_em > 0:
        dominant_source = max(source_totals, key=source_totals.get)

    emission_shares = {
        key: round((val / total_em) * 100, 1) if total_em > 0 else 0.0
        for key, val in source_totals.items()
    }

    fuel_types = sorted({r.fuel_type for r in records if r.fuel > 0})

    # Emissions trend comparing newer half vs older half (records are newest-first)
    trend = "insufficient_data"
    if count >= 4:
        midpoint = count // 2
        newer_avg = sum(r.emissions.total_emissions for r in records[:midpoint]) / midpoint
        older_slice = records[midpoint:]
        older_avg = sum(r.emissions.total_emissions for r in older_slice) / len(older_slice)
        if older_avg > 0:
            change_ratio = (newer_avg - older_avg) / older_avg
            if change_ratio >= 0.10:
                trend = "increasing"
            elif change_ratio <= -0.10:
                trend = "decreasing"
            else:
                trend = "stable"
        else:
            trend = "increasing" if newer_avg > 0 else "stable"

    # Detect unusually high usage (>= 1.25x average on the latest record)
    alerts: List[HighUsageAlert] = []
    if count >= 2:
        latest = records[0]
        checks = [
            ("electricity", latest.electricity, avg_elec, "kWh"),
            ("water", latest.water, avg_water, "Litres"),
            ("fuel", latest.fuel, avg_fuel, "Litres"),
        ]
        for resource, latest_val, avg_val, unit in checks:
            if avg_val > 0 and latest_val >= avg_val * 1.25:
                ratio = round(latest_val / avg_val, 2)
                pct_above = int(round((ratio - 1) * 100))
                alerts.append(
                    HighUsageAlert(
                        resource=resource,
                        latest_value=round(latest_val, 3),
                        average_value=round(avg_val, 3),
                        unit=unit,
                        ratio_to_average=ratio,
                        date=latest.date,
                        message=(
                            f"Latest {resource} usage ({round(latest_val, 3)} {unit} on "
                            f"{latest.date}) is {pct_above}% above your recorded average "
                            f"({round(avg_val, 3)} {unit})."
                        ),
                    )
                )

    return ConsumptionAnalysis(
        record_count=count,
        date_range_start=dates[0],
        date_range_end=dates[-1],
        total_electricity=round(total_elec, 3),
        total_water=round(total_water, 3),
        total_fuel=round(total_fuel, 3),
        total_emissions=round(total_em, 3),
        avg_electricity=round(avg_elec, 3),
        avg_water=round(avg_water, 3),
        avg_fuel=round(avg_fuel, 3),
        avg_emissions=round(avg_em, 3),
        dominant_emission_source=dominant_source,
        emission_shares=emission_shares,
        fuel_types_used=fuel_types,
        trend=trend,
        high_usage_alerts=alerts,
        unit="kg CO2e",
    )


def build_recommendation_prompt(
    analysis: ConsumptionAnalysis,
    recent_records: List[UsageRecordResponse],
) -> Tuple[str, str]:
    """Build grounded system and user prompts from actual MongoDB usage data."""
    system_prompt = (
        "You are EcoPulse's sustainability advisor. Analyze the user's ACTUAL recorded "
        "resource consumption and carbon emissions, and return practical, personalized "
        "recommendations strictly as valid JSON.\n\n"
        "Strict rules:\n"
        "1. NEVER fabricate or invent usage numbers not present in the provided data.\n"
        "2. Frame all expected_benefit statements as potential estimates, NEVER guaranteed savings.\n"
        "3. Cover ALL five categories across the 'recommendations' array: "
        "'electricity', 'water', 'fuel', 'waste', and 'lifestyle'.\n"
        "4. Return a JSON object with exactly these keys:\n"
        "   - 'summary': concise 2-3 sentence sustainability summary referencing the user's actual numbers.\n"
        "   - 'top_actions': array of the 3 highest-impact recommendation objects.\n"
        "   - 'recommendations': array of 5 to 8 recommendation objects covering all 5 categories.\n"
        "5. Every recommendation object must have:\n"
        "   - 'title': short action-oriented title\n"
        "   - 'description': clear explanation tied to the user's consumption profile\n"
        "   - 'category': one of 'electricity', 'water', 'fuel', 'waste', 'lifestyle'\n"
        "   - 'priority': one of 'High', 'Medium', 'Low'\n"
        "   - 'expected_benefit': concise estimated benefit (non-guaranteed phrasing)\n"
        "   - 'action_steps': array of 2 to 4 concrete practical steps"
    )

    sample_slice = [
        {
            "date": r.date,
            "electricity_kwh": r.electricity,
            "water_litres": r.water,
            "fuel_litres": r.fuel,
            "fuel_type": r.fuel_type,
            "plastic_kg": r.plastic_kg,
            "food_waste_kg": r.food_waste_kg,
            "notes": r.notes,
            "electricity_emissions_kg_co2e": r.emissions.electricity_emissions,
            "water_emissions_kg_co2e": r.emissions.water_emissions,
            "fuel_emissions_kg_co2e": r.emissions.fuel_emissions,
            "total_emissions_kg_co2e": r.emissions.total_emissions,
        }
        for r in recent_records[:10]
    ]

    user_payload = {
        "analysis": analysis.model_dump(),
        "recent_records_newest_first": sample_slice,
    }
    user_prompt = (
        "Generate personalized sustainability recommendations based strictly on this "
        "authenticated user's recorded data:\n"
        + json.dumps(user_payload, indent=2)
    )
    return system_prompt, user_prompt


def _normalize_category(value: Any) -> RecommendationCategory:
    cleaned = str(value or "").strip().lower()
    if cleaned in _VALID_CATEGORIES:
        return cleaned  # type: ignore[return-value]
    if "elec" in cleaned or "energy" in cleaned or "power" in cleaned:
        return "electricity"
    if "water" in cleaned:
        return "water"
    if "fuel" in cleaned or "transport" in cleaned or "driv" in cleaned:
        return "fuel"
    if "waste" in cleaned or "recycl" in cleaned or "plastic" in cleaned:
        return "waste"
    return "lifestyle"


def _normalize_priority(value: Any) -> RecommendationPriority:
    cleaned = str(value or "").strip().lower()
    if cleaned == "high":
        return "High"
    if cleaned == "low":
        return "Low"
    return "Medium"


def _coerce_item(raw_item: Any) -> Optional[RecommendationItem]:
    if not isinstance(raw_item, dict):
        return None
    title = str(raw_item.get("title", "")).strip()
    description = str(raw_item.get("description", "")).strip()
    if not title or not description:
        return None

    expected_benefit = str(
        raw_item.get("expected_benefit")
        or "Potential reduction in resource usage and associated emissions."
    ).strip()

    raw_steps = raw_item.get("action_steps") or []
    action_steps = [str(step).strip() for step in raw_steps if str(step).strip()]
    if not action_steps:
        action_steps = [description]

    return RecommendationItem(
        title=title[:200],
        description=description[:1000],
        category=_normalize_category(raw_item.get("category")),
        priority=_normalize_priority(raw_item.get("priority")),
        expected_benefit=expected_benefit[:400],
        action_steps=action_steps[:6],
    )


def _sanitize_error_detail(raw: Any, secret: str = "", max_chars: int = 240) -> str:
    """Redact API keys, bearer tokens, and control noise before logging upstream errors."""
    text = str(raw or "")
    if secret:
        text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"gsk_[A-Za-z0-9_-]+", "[REDACTED_KEY]", text)
    text = re.sub(r"(?i)bearer\s+[A-Za-z0-9._-]+", "Bearer [REDACTED]", text)
    text = " ".join(text.split())
    if len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def _extract_groq_error_info(exc: Exception, secret: str = "") -> str:
    """Return a concise, secret-safe summary of a Groq SDK exception."""
    status_code = getattr(exc, "status_code", None)
    body = getattr(exc, "body", None)
    detail_source: Any = exc
    if isinstance(body, dict):
        err_obj = body.get("error")
        if isinstance(err_obj, dict):
            code = err_obj.get("code") or err_obj.get("type") or ""
            msg = err_obj.get("message") or ""
            detail_source = f"{code}: {msg}" if code and msg else (msg or code or body)
        else:
            detail_source = body
    sanitized = _sanitize_error_detail(detail_source, secret=secret)
    if status_code is not None:
        return f"status={status_code} detail={sanitized}"
    return f"detail={sanitized}"


def extract_json_object(raw_text: str) -> Any:
    """Parse JSON safely, including responses wrapped in Markdown code fences or prose."""
    if not isinstance(raw_text, str):
        raise ValueError("LLM response content is not a string.")

    cleaned = raw_text.strip()
    if not cleaned:
        raise ValueError("LLM response content is empty.")

    # 1. Direct JSON parse
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # 2. Markdown fenced code block (```json ... ``` or ``` ... ```)
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, flags=re.IGNORECASE)
    if fence_match:
        fenced_body = fence_match.group(1).strip()
        try:
            return json.loads(fenced_body)
        except json.JSONDecodeError:
            cleaned = fenced_body

    # 3. Extract the first balanced JSON object {...} from surrounding text
    start = cleaned.find("{")
    if start != -1:
        depth = 0
        in_string = False
        escape = False
        for idx in range(start, len(cleaned)):
            ch = cleaned[idx]
            if in_string:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
            else:
                if ch == '"':
                    in_string = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = cleaned[start : idx + 1]
                        return json.loads(candidate)

    raise json.JSONDecodeError("No valid JSON object found in LLM response.", cleaned, 0)


def parse_llm_response(raw_text: str) -> Tuple[str, List[RecommendationItem], List[RecommendationItem]]:
    """Parse and validate structured JSON returned by Groq LLM."""
    try:
        parsed = extract_json_object(raw_text)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        logger.error(
            "Failed to parse Groq recommendation JSON: %s (len=%d)",
            type(exc).__name__,
            len(raw_text or "") if isinstance(raw_text, str) else 0,
        )
        raise RecommendationUpstreamError(
            "AI service returned an invalid JSON response. Please try again."
        ) from exc

    if not isinstance(parsed, dict):
        raise RecommendationUpstreamError(
            "AI service returned an unexpected response structure."
        )

    summary = str(parsed.get("summary", "")).strip()
    if not summary:
        raise RecommendationUpstreamError(
            "AI service response was missing a sustainability summary."
        )

    raw_recs = parsed.get("recommendations") or []
    recommendations = [
        item for item in (_coerce_item(r) for r in raw_recs) if item is not None
    ]
    if not recommendations:
        raise RecommendationUpstreamError(
            "AI service did not return any valid recommendations."
        )

    raw_top = parsed.get("top_actions") or []
    top_actions = [
        item for item in (_coerce_item(r) for r in raw_top) if item is not None
    ][:3]

    if not top_actions:
        top_actions = sorted(
            recommendations, key=lambda item: _PRIORITY_RANK.get(item.priority, 1)
        )[:3]

    return summary, top_actions, recommendations


async def call_groq_llm(system_prompt: str, user_prompt: str) -> Tuple[str, str]:
    """Send a structured completion request to Groq using configured model."""
    settings = get_settings()
    api_key = (settings.groq_api_key or "").strip()
    model = (settings.groq_model or "").strip()

    if not is_groq_api_key_configured(api_key):
        raise RecommendationConfigError(
            "Groq API key is not configured. Set a valid GROQ_API_KEY in backend/.env."
        )
    if not model:
        raise RecommendationConfigError(
            "Groq model is not configured. Set GROQ_MODEL in backend/.env."
        )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    client = groq.AsyncGroq(api_key=api_key, timeout=30.0, max_retries=1)
    try:
        try:
            completion = await client.chat.completions.create(
                model=model,
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.4,
                max_tokens=4096,
            )
        except groq.BadRequestError as exc:
            err_info = _extract_groq_error_info(exc, secret=api_key)
            lowered_info = err_info.lower()
            if "json_validate_failed" in lowered_info or "response_format" in lowered_info:
                logger.warning(
                    "Groq rejected strict json_object format for model=%s (%s); retrying without response_format.",
                    model,
                    err_info,
                )
                completion = await client.chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=0.4,
                    max_tokens=4096,
                )
            else:
                logger.error(
                    "Groq bad request for model=%s: %s",
                    model,
                    err_info,
                )
                raise RecommendationUpstreamError(
                    "AI service rejected the request. Check the configured GROQ_MODEL and try again."
                ) from exc
    except RecommendationUpstreamError:
        raise
    except groq.AuthenticationError as exc:
        logger.error(
            "Groq authentication failed for model=%s: %s",
            model,
            _extract_groq_error_info(exc, secret=api_key),
        )
        raise RecommendationConfigError(
            "Groq API authentication failed. Verify GROQ_API_KEY in backend/.env."
        ) from exc
    except groq.RateLimitError as exc:
        logger.warning(
            "Groq rate limit reached for model=%s: %s",
            model,
            _extract_groq_error_info(exc, secret=api_key),
        )
        raise RecommendationRateLimitError(
            "AI recommendation service rate limit reached. Please try again shortly."
        ) from exc
    except (groq.APITimeoutError, groq.APIConnectionError) as exc:
        logger.error(
            "Groq connection failure (%s) for model=%s: %s",
            type(exc).__name__,
            model,
            _extract_groq_error_info(exc, secret=api_key),
        )
        raise RecommendationUpstreamError(
            "Unable to reach the Groq AI service. Please try again later."
        ) from exc
    except groq.NotFoundError as exc:
        logger.error(
            "Groq model or endpoint not found for model=%s: %s",
            model,
            _extract_groq_error_info(exc, secret=api_key),
        )
        raise RecommendationUpstreamError(
            "Configured GROQ_MODEL was not found on Groq. Please verify GROQ_MODEL."
        ) from exc
    except groq.APIError as exc:
        logger.error(
            "Groq API error (%s) for model=%s: %s",
            type(exc).__name__,
            model,
            _extract_groq_error_info(exc, secret=api_key),
        )
        raise RecommendationUpstreamError(
            "AI recommendation service encountered an error. Please try again later."
        ) from exc
    finally:
        await client.close()

    content = ""
    if completion.choices and completion.choices[0].message:
        content = completion.choices[0].message.content or ""

    if not content.strip():
        finish_reason = (
            completion.choices[0].finish_reason if completion.choices else None
        )
        logger.error(
            "Groq returned empty content for model=%s (finish_reason=%s)",
            model,
            finish_reason,
        )
        raise RecommendationUpstreamError(
            "AI service returned an empty response. Please try again."
        )

    return content, model


def _serialize_recommendation_set(doc: Dict[str, Any]) -> RecommendationSetResponse:
    """Convert a MongoDB recommendation document into a response schema safely."""
    raw_analysis = doc.get("analysis")
    if isinstance(raw_analysis, dict):
        analysis = ConsumptionAnalysis(**raw_analysis)
    else:
        # Backward compatibility for document/dataset recommendation records stored without `analysis`.
        analysis = ConsumptionAnalysis(
            record_count=int(doc.get("record_count") or (1 if doc.get("document_id") else 0)),
            date_range_start=doc.get("reporting_period"),
            date_range_end=doc.get("reporting_period"),
        )
    return RecommendationSetResponse(
        id=str(doc["_id"]),
        user_id=str(doc["user_id"]),
        model=doc.get("model", "unknown"),
        summary=doc.get("summary", ""),
        top_actions=[RecommendationItem(**item) for item in doc.get("top_actions", [])],
        recommendations=[
            RecommendationItem(**item) for item in doc.get("recommendations", [])
        ],
        analysis=analysis,
        created_at=doc["created_at"],
        disclaimer=doc.get("disclaimer", _DISCLAIMER),
    )


async def generate_and_save_recommendations(
    database: AsyncIOMotorDatabase,
    user_id: str,
) -> RecommendationSetResponse:
    """Analyze user usage records & confirmed dual-mode calculations, generate Groq AI recommendations, and save to MongoDB."""
    history = await get_usage_history(database=database, user_id=user_id, limit=90)

    # Check dual-mode confirmed emission calculations if available
    latest_calc = None
    org_profile = None
    hh_profile = None
    try:
        latest_calc = await database[EMISSION_CALCULATIONS_COLLECTION_NAME].find_one(
            {"user_id": user_id},
            sort=[("reporting_period", -1), ("created_at", -1)],
        )
        if latest_calc:
            if latest_calc.get("account_type") == "organization":
                org_profile = await database[ORGANIZATIONS_COLLECTION_NAME].find_one({"owner_user_id": user_id})
            else:
                hh_profile = await database[HOUSEHOLD_PROFILES_COLLECTION_NAME].find_one({"user_id": user_id})
    except Exception:
        latest_calc = None

    if (history.total_count == 0 or not history.records) and not latest_calc:
        raise NoUsageDataError(
            "No usage records or confirmed reports found. Record usage or upload & confirm a report/bill first."
        )

    settings = get_settings()
    if not is_groq_api_key_configured(settings.groq_api_key):
        raise RecommendationConfigError(
            "Groq API key is not configured. Set a valid GROQ_API_KEY in backend/.env."
        )

    if history.total_count > 0 and history.records:
        analysis = analyze_consumption(history)
    else:
        # Build deterministic ConsumptionAnalysis directly from latest confirmed dual-mode calculation
        elec = float(latest_calc.get("electricity_kwh") or 0.0)
        water = float(latest_calc.get("water_litres") or 0.0)
        fuel = float(latest_calc.get("fuel_litres") or 0.0)
        total_em = float(latest_calc.get("total_emissions_kg") or 0.0)
        shares = latest_calc.get("contribution_pct") or {}
        dominant = max(shares, key=shares.get) if shares else None
        rp = str(latest_calc.get("reporting_period") or "")
        analysis = ConsumptionAnalysis(
            record_count=1,
            date_range_start=f"{rp}-01" if rp else None,
            date_range_end=f"{rp}-01" if rp else None,
            total_electricity=round(elec, 3),
            total_water=round(water, 3),
            total_fuel=round(fuel, 3),
            total_emissions=round(total_em, 3),
            avg_electricity=round(elec, 3),
            avg_water=round(water, 3),
            avg_fuel=round(fuel, 3),
            avg_emissions=round(total_em, 3),
            dominant_emission_source=dominant,
            emission_shares={k: float(v) for k, v in shares.items()},
            fuel_types_used=[latest_calc["fuel_type"]] if latest_calc.get("fuel_type") else [],
            trend="insufficient_data",
            high_usage_alerts=[],
            unit="kg CO2e",
        )

    system_prompt, user_prompt = build_recommendation_prompt(
        analysis=analysis,
        recent_records=history.records,
    )

    if latest_calc:
        extra_context = {
            "account_type": latest_calc.get("account_type"),
            "reporting_period": latest_calc.get("reporting_period"),
            "factor_version": latest_calc.get("factor_version"),
            "unavailable_categories": latest_calc.get("unavailable_categories", []),
            "threshold_kg_co2e": latest_calc.get("threshold_kg_co2e"),
            "threshold_status": latest_calc.get("threshold_status"),
            "threshold_variance_pct": latest_calc.get("threshold_variance_pct"),
            "benchmark_status": latest_calc.get("benchmark_status"),
            "organization_type": org_profile.get("organization_type") if org_profile else None,
            "occupants_count": org_profile.get("occupants_count") if org_profile else None,
            "household_members": hh_profile.get("members_count") if hh_profile else None,
        }
        system_prompt += (
            "\n6. NEVER invent emission factors, thresholds, or benchmarks. "
            "Do NOT modify backend-calculated emissions. Explicitly note unavailable categories "
            "and distinguish measured consumption from estimated benefits. Tailor advice specifically "
            "to the account_type ('organization' vs 'household') and its status ('HIGH', 'LOW', "
            "'AT_THRESHOLD', 'NOT_CONFIGURED', 'Above Benchmark', 'Below Benchmark', or "
            "'Insufficient Benchmark Data')."
        )
        user_prompt += "\n\nConfirmed Monthly Carbon Report Context:\n" + json.dumps(extra_context, indent=2)

    raw_content, model_used = await call_groq_llm(system_prompt, user_prompt)
    summary, top_actions, recommendations = parse_llm_response(raw_content)

    now = datetime.now(timezone.utc)
    document: Dict[str, Any] = {
        "user_id": user_id,
        "model": model_used,
        "summary": summary,
        "top_actions": [item.model_dump() for item in top_actions],
        "recommendations": [item.model_dump() for item in recommendations],
        "analysis": analysis.model_dump(),
        "disclaimer": _DISCLAIMER,
        "created_at": now,
    }

    collection = database[RECOMMENDATIONS_COLLECTION_NAME]
    result = await collection.insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize_recommendation_set(document)


async def get_user_recommendations(
    database: AsyncIOMotorDatabase,
    user_id: str,
    limit: int = 20,
) -> RecommendationHistoryResponse:
    """Retrieve previously generated recommendation sets for the authenticated user."""
    collection = database[RECOMMENDATIONS_COLLECTION_NAME]
    query = {"user_id": user_id}

    cursor = collection.find(query).sort([("created_at", -1)]).limit(limit)
    docs = await cursor.to_list(length=limit)
    items = [_serialize_recommendation_set(doc) for doc in docs]
    total_count = await collection.count_documents(query)

    return RecommendationHistoryResponse(items=items, total_count=total_count)


async def get_latest_recommendations(
    database: AsyncIOMotorDatabase,
    user_id: str,
) -> Optional[RecommendationSetResponse]:
    """Retrieve the most recent recommendation set for the authenticated user."""
    collection = database[RECOMMENDATIONS_COLLECTION_NAME]
    cursor = collection.find({"user_id": user_id}).sort([("created_at", -1)]).limit(1)
    docs = await cursor.to_list(length=1)
    if not docs:
        return None
    return _serialize_recommendation_set(docs[0])
