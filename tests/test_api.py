import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select
from app.main import app
from app.core.config import settings
from app.db.database import get_db_session, init_db
from app.db.models import Opportunity, Analysis

@pytest.fixture(autouse=True)
async def prepare_database():
    await init_db()

@pytest.mark.asyncio
async def test_metrics_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/metrics")
        assert response.status_code == 200
        assert "http_requests_total" in response.text
        assert "db_connection_acquisition_seconds" in response.text

@pytest.mark.asyncio
async def test_health_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "db_pool" in data
        assert data["db_pool"]["size"] == settings.DB_POOL_SIZE

@pytest.mark.asyncio
async def test_request_id_tracing():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        custom_id = "trace-test-uuid-999"
        response = await client.get("/health", headers={"X-Request-ID": custom_id})
        assert response.headers.get("X-Request-ID") == custom_id

@pytest.mark.asyncio
async def test_analyze_opportunity_broken_mode():
    settings.IMPLEMENTATION_MODE = "broken"
    transport = ASGITransport(app=app)
    payload = {
        "title": "Platform Engineer",
        "company": "Apex Corp",
        "description": "Expert in FastAPI, PostgreSQL, and observability instrumentation."
    }
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/analyze", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Platform Engineer"
        assert data["company"] == "Apex Corp"
        assert data["processing_mode"] == "broken"
        assert data["match_score"] >= 75
        assert len(data["skills"]) > 0

    # Verify DB persistence
    async with get_db_session() as session:
        result = await session.execute(select(Opportunity).where(Opportunity.id == data["opportunity_id"]))
        opp = result.scalar_one_or_none()
        assert opp is not None
        assert opp.company == "Apex Corp"
        await session.rollback()

@pytest.mark.asyncio
async def test_analyze_opportunity_fixed_mode():
    settings.IMPLEMENTATION_MODE = "fixed"
    transport = ASGITransport(app=app)
    payload = {
        "title": "Principal SRE",
        "company": "Horizon Cloud",
        "description": "High scale architecture and database connection pool tuning."
    }
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/analyze", json=payload)
        assert response.status_code == 200, f"Failed with {response.status_code}: {response.text}"
        data = response.json()
        assert data["title"] == "Principal SRE"
        assert data["company"] == "Horizon Cloud"
        assert data["processing_mode"] == "fixed"

    # Verify DB persistence
    async with get_db_session() as session:
        result = await session.execute(select(Analysis).where(Analysis.opportunity_id == data["opportunity_id"]))
        analysis = result.scalar_one_or_none()
        assert analysis is not None
        assert analysis.processing_mode == "fixed"
        await session.rollback()
