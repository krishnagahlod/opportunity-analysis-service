import os
import random
import time
import asyncio
from typing import List
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(
    title="Mock AI Opportunity Analyzer",
    description="Simulates an external downstream LLM analysis service with realistic latency",
    version="1.0.0"
)

MIN_DELAY_MS = float(os.getenv("ANALYZER_MIN_DELAY_MS", "500"))
MAX_DELAY_MS = float(os.getenv("ANALYZER_MAX_DELAY_MS", "1500"))
FAILURE_RATE = float(os.getenv("ANALYZER_FAILURE_RATE", "0.0"))

class OpportunityRequest(BaseModel):
    title: str = Field(..., examples=["Senior Backend Engineer"])
    company: str = Field(..., examples=["Acme Corp"])
    description: str = Field(..., examples=["Looking for Python, PostgreSQL, and distributed systems experience."])

class AnalysisResponse(BaseModel):
    match_score: int = Field(..., examples=[88])
    summary: str = Field(..., examples=["Strong alignment with modern cloud backend requirements."])
    skills: List[str] = Field(..., examples=[["Python", "FastAPI", "PostgreSQL", "Docker", "Distributed Systems"]])
    processing_time_ms: float = Field(..., examples=[752.4])

SKILL_KEYWORDS = [
    "Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes", "Prometheus",
    "Grafana", "Distributed Systems", "AsyncIO", "REST APIs", "CI/CD",
    "SQLAlchemy", "Redis", "Microservices", "System Design"
]

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "mock-ai-analyzer",
        "min_delay_ms": MIN_DELAY_MS,
        "max_delay_ms": MAX_DELAY_MS
    }

@app.post("/analyze", response_model=AnalysisResponse)
async def analyze_opportunity(req: OpportunityRequest):
    start_time = time.perf_counter()

    # Optional simulated upstream failure rate (default 0.0)
    if FAILURE_RATE > 0 and random.random() < FAILURE_RATE:
        raise HTTPException(status_code=502, detail="Upstream AI inference provider error")

    # Simulate realistic LLM inference / network latency
    delay_sec = random.uniform(MIN_DELAY_MS, MAX_DELAY_MS) / 1000.0
    await asyncio.sleep(delay_sec)

    # Extract or match sample skills based on description / random selection
    matched_skills = [s for s in SKILL_KEYWORDS if s.lower() in req.description.lower()]
    if not matched_skills:
        matched_skills = random.sample(SKILL_KEYWORDS, k=min(4, len(SKILL_KEYWORDS)))

    elapsed_ms = (time.perf_counter() - start_time) * 1000.0

    return AnalysisResponse(
        match_score=random.randint(75, 98),
        summary=f"Automated AI assessment completed for {req.title} at {req.company}. Profile demonstrates high alignment.",
        skills=matched_skills,
        processing_time_ms=round(elapsed_ms, 2)
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
