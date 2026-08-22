from typing import List, Optional
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from app.services.opportunity_service import opportunity_service
from app.core.logging import request_id_ctx

router = APIRouter(tags=["Analysis"])

class OpportunityCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=255, examples=["Senior Cloud Architect"])
    company: str = Field(..., min_length=2, max_length=255, examples=["Enterprise AI Labs"])
    description: str = Field(..., min_length=10, examples=["Seeking experienced cloud architect with deep Kubernetes, Python, and PostgreSQL knowledge."])

class OpportunityAnalyzeResponse(BaseModel):
    opportunity_id: int = Field(..., examples=[42])
    title: str = Field(..., examples=["Senior Cloud Architect"])
    company: str = Field(..., examples=["Enterprise AI Labs"])
    match_score: int = Field(..., examples=[92])
    summary: str = Field(..., examples=["Automated AI assessment completed. High match."])
    skills: List[str] = Field(..., examples=[["Python", "FastAPI", "PostgreSQL", "Docker"]])
    processing_mode: str = Field(..., examples=["broken"])
    downstream_processing_time_ms: Optional[float] = Field(None, examples=[820.5])

@router.post("/analyze", response_model=OpportunityAnalyzeResponse, status_code=200)
async def analyze_opportunity(
    req: OpportunityCreateRequest,
    request: Request
):
    request_id = request_id_ctx.get() or request.headers.get("X-Request-ID")
    try:
        result = await opportunity_service.process_opportunity(
            title=req.title,
            company=req.company,
            description=req.description,
            request_id=request_id
        )
        return OpportunityAnalyzeResponse(**result)
    except Exception as exc:
        # FastAPI global exception handler or middleware will capture details, but we ensure structured propagation
        raise HTTPException(
            status_code=500,
            detail=f"Failed to complete opportunity analysis: {str(exc)}"
        )
