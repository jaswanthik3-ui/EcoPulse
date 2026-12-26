# EcoPulse Carbon Accounting Methodology and Assumptions

## Deterministic Carbon Footprint Calculations
EcoPulse computes all carbon footprint figures deterministically in Python—never using a language model (LLM) to perform arithmetic or invent emission values. Each daily usage record multiplies verified user-entered quantities by configurable emission factors stored in the backend configuration.

## Provisional Emission Factors Used by Default
- Grid Electricity: 0.716 kg CO2e per kWh (provisional estimate; replace with verified regional grid emission factor such as CEA India data before formal reporting).
- Petrol: 2.31 kg CO2e per litre (provisional tailpipe combustion factor).
- Diesel: 2.68 kg CO2e per litre (provisional tailpipe combustion factor).
- Municipal Water Supply: 0.0003 kg CO2e per litre (illustrative supply/treatment estimate, not a universal factor).

## Calculation Scope and Limitations
All emissions are expressed in kilograms of carbon dioxide equivalent (kg CO2e). Current direct calculations cover electricity, water, and petrol/diesel fuel. Plastic waste (kg), food waste (kg), and daily activity notes are tracked for behavioral analytics, AI recommendations, and reduction goals without applying unverified blanket waste emission factors.

## Updating Factors
Administrators can override default factors using environment variables in `backend/.env`: `ELECTRICITY_EMISSION_FACTOR`, `PETROL_EMISSION_FACTOR`, `DIESEL_EMISSION_FACTOR`, and `WATER_EMISSION_FACTOR`.
