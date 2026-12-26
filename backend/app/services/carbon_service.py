
"""
Carbon footprint calculation service.

All emissions are calculated in kg CO2e.
Emission factors are provisional estimates and should be
updated with verified India-specific factors before reporting.
"""

from app.core.config import get_settings

# Provisional emission factor defaults (also configurable via environment variables)
ELECTRICITY_FACTOR = 0.716  # kg CO2e per kWh
PETROL_FACTOR = 2.31        # kg CO2 per litre
DIESEL_FACTOR = 2.68        # kg CO2 per litre

# Illustrative water-supply estimate (not a universal factor)
WATER_FACTOR = 0.0003       # kg CO2e per litre


def calculate_carbon_footprint(
    electricity: float,
    water: float,
    fuel: float,
    fuel_type: str = "petrol"
) -> dict:
    """
    Calculate estimated emissions from daily resource usage using configured factors.
    """

    if min(electricity, water, fuel) < 0:
        raise ValueError("Usage values cannot be negative.")

    settings = get_settings()
    electricity_factor = settings.electricity_emission_factor
    water_factor = settings.water_emission_factor
    fuel_type = fuel_type.lower()

    if fuel_type == "petrol":
        fuel_factor = settings.petrol_emission_factor
    elif fuel_type == "diesel":
        fuel_factor = settings.diesel_emission_factor
    else:
        raise ValueError("Fuel type must be petrol or diesel.")

    electricity_emissions = electricity * electricity_factor
    water_emissions = water * water_factor
    fuel_emissions = fuel * fuel_factor

    total_emissions = (
        electricity_emissions
        + water_emissions
        + fuel_emissions
    )

    return {
        "electricity_emissions": round(electricity_emissions, 3),
        "water_emissions": round(water_emissions, 3),
        "fuel_emissions": round(fuel_emissions, 3),
        "total_emissions": round(total_emissions, 3),
        "unit": "kg CO2e"
    }
