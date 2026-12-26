
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.carbon_service import calculate_carbon_footprint

router = APIRouter(prefix="/carbon", tags=["Carbon Footprint"])


class CarbonRequest(BaseModel):
    electricity: float = Field(ge=0)
    water: float = Field(ge=0)
    fuel: float = Field(ge=0)
    fuel_type: str = "petrol"


@router.post("/calculate")
def calculate_carbon(request: CarbonRequest):
    try:
        return calculate_carbon_footprint(
            electricity=request.electricity,
            water=request.water,
            fuel=request.fuel,
            fuel_type=request.fuel_type
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
