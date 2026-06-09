from fastapi import APIRouter, HTTPException

from app.schemas.optimize_schema import OptimizeRequest, OptimizeResponse
from app.services.prompt_optimizer import optimize_prompt


router = APIRouter(prefix="/api", tags=["optimize"])


@router.post("/optimize", response_model=OptimizeResponse)
def optimize(request: OptimizeRequest):
    if not request.raw_prompt.strip():
        raise HTTPException(status_code=400, detail="raw_prompt cannot be empty")

    return optimize_prompt(request)
