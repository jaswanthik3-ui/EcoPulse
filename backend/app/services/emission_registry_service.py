"""Versioned emission factor registry, org threshold classifier, and household benchmark evaluator."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import get_settings
from app.core.database import (
    EMISSION_FACTORS_COLLECTION_NAME,
    HOUSEHOLD_BENCHMARKS_COLLECTION_NAME,
)

DEFAULT_FACTOR_VERSION = "v1.0-india-provisional"
LPG_FACTOR_PER_LITRE = 1.51  # Provisional illustrative kg CO2e per litre of LPG


def get_default_factor_registry() -> List[Dict[str, Any]]:
    """Build the default configurable emission factor registry from app settings."""
    settings = get_settings()
    return [
        {
            "resource_type": "electricity",
            "unit": "kWh",
            "emission_factor": float(settings.electricity_emission_factor),
            "emission_factor_unit": "kg CO2e / kWh",
            "geographic_applicability": "India (provisional grid average)",
            "source_reference": "CEA India baseline (provisional config; verify before statutory reporting)",
            "version": DEFAULT_FACTOR_VERSION,
            "effective_date": "2026-01-01",
            "is_provisional": True,
        },
        {
            "resource_type": "water",
            "unit": "Litres",
            "emission_factor": float(settings.water_emission_factor),
            "emission_factor_unit": "kg CO2e / Litre",
            "geographic_applicability": "Illustrative municipal supply estimate",
            "source_reference": "Provisional water pumping/treatment estimate (verify locally)",
            "version": DEFAULT_FACTOR_VERSION,
            "effective_date": "2026-01-01",
            "is_provisional": True,
        },
        {
            "resource_type": "petrol",
            "unit": "Litres",
            "emission_factor": float(settings.petrol_emission_factor),
            "emission_factor_unit": "kg CO2e / Litre",
            "geographic_applicability": "General combustion estimate",
            "source_reference": "IPCC / UK DEFRA provisional petrol combustion factor",
            "version": DEFAULT_FACTOR_VERSION,
            "effective_date": "2026-01-01",
            "is_provisional": True,
        },
        {
            "resource_type": "diesel",
            "unit": "Litres",
            "emission_factor": float(settings.diesel_emission_factor),
            "emission_factor_unit": "kg CO2e / Litre",
            "geographic_applicability": "General combustion estimate",
            "source_reference": "IPCC / UK DEFRA provisional diesel combustion factor",
            "version": DEFAULT_FACTOR_VERSION,
            "effective_date": "2026-01-01",
            "is_provisional": True,
        },
        {
            "resource_type": "lpg",
            "unit": "Litres",
            "emission_factor": LPG_FACTOR_PER_LITRE,
            "emission_factor_unit": "kg CO2e / Litre",
            "geographic_applicability": "General combustion estimate",
            "source_reference": "Provisional LPG liquid-litre combustion factor (verify locally)",
            "version": DEFAULT_FACTOR_VERSION,
            "effective_date": "2026-01-01",
            "is_provisional": True,
        },
    ]


async def ensure_factor_registry(database: AsyncIOMotorDatabase) -> List[Dict[str, Any]]:
    """Ensure the default versioned emission factors exist in MongoDB without overwriting updates."""
    col = database[EMISSION_FACTORS_COLLECTION_NAME]
    existing = await col.find({}, {"_id": 0}).sort([("version", -1), ("resource_type", 1)]).to_list(length=100)
    if existing:
        return existing

    defaults = get_default_factor_registry()
    now = datetime.now(timezone.utc)
    for item in defaults:
        await col.update_one(
            {"version": item["version"], "resource_type": item["resource_type"]},
            {"$setOnInsert": {**item, "created_at": now}},
            upsert=True,
        )
    loaded = await col.find({}, {"_id": 0}).sort([("version", -1), ("resource_type", 1)]).to_list(length=100)
    return loaded if (loaded and "emission_factor" in loaded[0]) else defaults


async def get_active_factors(
    database: AsyncIOMotorDatabase,
    version: Optional[str] = None,
) -> Tuple[str, Dict[str, float]]:
    """Return (version, {resource_type: factor_float}) for deterministic calculations."""
    registry = await ensure_factor_registry(database)
    target_version = version or registry[0]["version"]
    factors: Dict[str, float] = {}
    for entry in registry:
        if entry["version"] == target_version:
            factors[entry["resource_type"]] = float(entry["emission_factor"])

    if not factors:
        defaults = get_default_factor_registry()
        return DEFAULT_FACTOR_VERSION, {d["resource_type"]: float(d["emission_factor"]) for d in defaults}
    return target_version, factors


def calculate_partial_emissions(
    electricity_kwh: Optional[float],
    water_litres: Optional[float],
    fuel_litres: Optional[float],
    fuel_type: Optional[str],
    factors: Dict[str, float],
) -> Dict[str, Any]:
    """Calculate deterministic CO2e emissions strictly for available (non-None) categories.

    Unavailable categories are recorded as None and listed in `unavailable_categories`
    rather than being silently treated as zero measured consumption.
    """
    unavailable: List[str] = []
    factors_used: Dict[str, float] = {}

    elec_em: Optional[float] = None
    water_em: Optional[float] = None
    fuel_em: Optional[float] = None
    total = 0.0

    if electricity_kwh is not None:
        if electricity_kwh < 0:
            raise ValueError("Electricity consumption cannot be negative.")
        ef = float(factors.get("electricity", 0.716))
        elec_em = round(electricity_kwh * ef, 3)
        factors_used["electricity"] = ef
        total += elec_em
    else:
        unavailable.append("electricity")

    if water_litres is not None:
        if water_litres < 0:
            raise ValueError("Water consumption cannot be negative.")
        wf = float(factors.get("water", 0.0003))
        water_em = round(water_litres * wf, 3)
        factors_used["water"] = wf
        total += water_em
    else:
        unavailable.append("water")

    normalized_ft: Optional[str] = None
    if fuel_litres is not None:
        if fuel_litres < 0:
            raise ValueError("Fuel consumption cannot be negative.")
        normalized_ft = (fuel_type or "petrol").strip().lower()
        if normalized_ft not in ("petrol", "diesel", "lpg"):
            raise ValueError("Fuel type must be petrol, diesel, or lpg.")
        ff = float(factors.get(normalized_ft, 2.31))
        fuel_em = round(fuel_litres * ff, 3)
        factors_used[normalized_ft] = ff
        total += fuel_em
    else:
        unavailable.append("fuel")

    total = round(total, 3)
    contributions: Dict[str, float] = {}
    if total > 0:
        if elec_em is not None:
            contributions["electricity"] = round((elec_em / total) * 100.0, 1)
        if water_em is not None:
            contributions["water"] = round((water_em / total) * 100.0, 1)
        if fuel_em is not None:
            contributions["fuel"] = round((fuel_em / total) * 100.0, 1)

    return {
        "electricity_emissions_kg": elec_em,
        "water_emissions_kg": water_em,
        "fuel_emissions_kg": fuel_em,
        "fuel_type": normalized_ft,
        "total_emissions_kg": total,
        "unit": "kg CO2e",
        "contribution_pct": contributions,
        "unavailable_categories": unavailable,
        "factors_used": factors_used,
    }


def classify_org_threshold(
    total_emissions_kg: float,
    threshold_kg_co2e: Optional[float],
) -> Tuple[str, Optional[float]]:
    """Classify monthly organization emissions strictly against configured threshold.

    Returns (status, variance_pct). When no threshold is configured, returns
    ('NOT_CONFIGURED', None) without inventing a threshold.
    """
    if threshold_kg_co2e is None or threshold_kg_co2e <= 0:
        return "NOT_CONFIGURED", None

    # Allow tiny floating-point tolerance (0.001 kg) for exact equality
    diff = total_emissions_kg - threshold_kg_co2e
    variance_pct = round((diff / threshold_kg_co2e) * 100.0, 2)
    if abs(diff) <= 0.001:
        return "AT_THRESHOLD", 0.0
    if diff < 0:
        return "LOW", variance_pct
    return "HIGH", variance_pct


def compute_normalized_metrics(
    total_emissions_kg: float,
    occupants_count: Optional[int],
    occupant_label: Optional[str],
    building_area_sqm: Optional[float],
) -> Dict[str, Optional[float]]:
    """Compute optional normalized emission indicators for fair institutional comparison."""
    metrics: Dict[str, Optional[float]] = {
        "co2_per_occupant": None,
        "co2_per_sqm": None,
    }
    if occupants_count and occupants_count > 0:
        per_occ = round(total_emissions_kg / occupants_count, 3)
        metrics["co2_per_occupant"] = per_occ
        if occupant_label == "employees":
            metrics["co2_per_employee"] = per_occ
        elif occupant_label == "students":
            metrics["co2_per_student"] = per_occ
    if building_area_sqm and building_area_sqm > 0:
        metrics["co2_per_sqm"] = round(total_emissions_kg / building_area_sqm, 3)
    return metrics


async def evaluate_household_benchmark(
    database: AsyncIOMotorDatabase,
    total_emissions_kg: float,
    location: Optional[str],
    members_count: Optional[int],
    reporting_period: Optional[str],
) -> Tuple[str, Dict[str, Any]]:
    """Evaluate household emissions ONLY against scientifically stored comparable benchmarks.

    Never fabricates a benchmark or applies organization thresholds to households.
    Returns ('Insufficient Benchmark Data', details) when no valid benchmark exists.
    """
    if not members_count or members_count <= 0:
        return "Insufficient Benchmark Data", {
            "reason": "Complete your household profile (members count and location) to check benchmark availability.",
        }

    col = database[HOUSEHOLD_BENCHMARKS_COLLECTION_NAME]
    query: Dict[str, Any] = {
        "min_members": {"$lte": members_count},
        "max_members": {"$gte": members_count},
    }
    if location:
        # Case-insensitive substring match against regional benchmark scope
        import re
        query["location"] = {"$regex": re.escape(location.strip()), "$options": "i"}

    benchmark = await col.find_one(query, {"_id": 0})
    if not benchmark:
        # Also allow a verified national fallback ONLY if explicitly stored in MongoDB
        benchmark = await col.find_one(
            {
                "scope": "national",
                "min_members": {"$lte": members_count},
                "max_members": {"$gte": members_count},
            },
            {"_id": 0},
        )

    if not benchmark:
        return "Insufficient Benchmark Data", {
            "reason": (
                "No verified, comparable regional household benchmark record is loaded for "
                f"{location or 'your location'} ({members_count} members, {reporting_period or 'period'}). "
                "Your exact emissions are still calculated above."
            ),
        }

    low = float(benchmark["expected_low_kg_co2e"])
    high = float(benchmark["expected_high_kg_co2e"])
    if total_emissions_kg < low:
        status = "Below Benchmark"
    elif total_emissions_kg > high:
        status = "Above Benchmark"
    else:
        status = "Within Expected Range"

    return status, {
        "expected_low_kg_co2e": low,
        "expected_high_kg_co2e": high,
        "source_reference": benchmark.get("source_reference", "Configured household benchmark"),
        "location": benchmark.get("location", location),
        "effective_date": benchmark.get("effective_date"),
    }
