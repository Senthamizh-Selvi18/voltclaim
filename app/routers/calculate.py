from fastapi import APIRouter, Request

from app.schemas import CalculateRequest, CalculateResponse
from app.rule_engine import calculate_compensation
from app.rate_limit import limiter

router = APIRouter(prefix="/api", tags=["calculate"])


@router.post("/calculate", response_model=CalculateResponse)
@limiter.limit("30/minute")  # stateless and cheap, but still worth capping against scripted abuse
def calculate(req: CalculateRequest, request: Request):
    result = calculate_compensation(req.faultType, req.areaType, req.outageHours)
    return CalculateResponse(**result)
