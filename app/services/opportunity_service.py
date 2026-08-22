from typing import Dict, Any, Optional
from app.core.config import settings
from app.core.logging import logger
from app.db.database import get_db_session
from app.db.models import Opportunity, Analysis
from app.services.analyzer_client import analyzer_client

class OpportunityService:
    async def process_opportunity(
        self,
        title: str,
        company: str,
        description: str,
        request_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Routes the opportunity processing to either the broken (anti-pattern)
        or fixed (properly scoped) implementation based on configuration.
        """
        mode = settings.IMPLEMENTATION_MODE
        if mode == "broken":
            return await self._process_broken(title, company, description, request_id)
        else:
            return await self._process_fixed(title, company, description, request_id)

    async def _process_broken(
        self,
        title: str,
        company: str,
        description: str,
        request_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        BROKEN IMPLEMENTATION:
        Acquires a database connection and HOLDS it throughout the long-running
        external AI API call. Under concurrent load, all connections in the pool
        become occupied by coroutines waiting on network I/O, starving other requests.
        """
        logger.info("Processing opportunity using BROKEN mode (holding DB connection across external I/O)",
                    extra={"event": "processing_mode_broken", "request_id": request_id})

        async with get_db_session() as session:
            # 1. Save opportunity to DB
            opp = Opportunity(
                request_id=request_id or "unknown",
                title=title,
                company=company,
                description=description
            )
            session.add(opp)
            await session.flush()
            opp_id = opp.id

            logger.warning(
                f"Opportunity #{opp_id} inserted into DB. Holding DB connection open while awaiting external AI...",
                extra={"event": "db_connection_held_during_external_io", "opportunity_id": opp_id, "request_id": request_id}
            )

            # 2. Call external AI Service while holding the DB connection!
            ai_result = await analyzer_client.analyze(title, company, description, request_id)

            # 3. Save analysis result in the same DB session
            analysis = Analysis(
                opportunity_id=opp_id,
                match_score=ai_result["match_score"],
                summary=ai_result["summary"],
                skills=ai_result["skills"],
                processing_mode="broken"
            )
            session.add(analysis)
            await session.commit()

            logger.info(
                f"Analysis saved for opportunity #{opp_id}. Releasing DB connection.",
                extra={"event": "db_session_released_broken_mode", "opportunity_id": opp_id, "request_id": request_id}
            )

            return {
                "opportunity_id": opp_id,
                "title": title,
                "company": company,
                "match_score": ai_result["match_score"],
                "summary": ai_result["summary"],
                "skills": ai_result["skills"],
                "processing_mode": "broken",
                "downstream_processing_time_ms": ai_result.get("processing_time_ms")
            }

    async def _process_fixed(
        self,
        title: str,
        company: str,
        description: str,
        request_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        FIXED IMPLEMENTATION:
        Properly scopes database operations. Connection is acquired strictly
        to write the initial record and released IMMEDIATELY before calling the external
        service. A fresh connection is acquired only when saving the final result.
        """
        logger.info("Processing opportunity using FIXED mode (scoped DB sessions, zero connection leakage)",
                    extra={"event": "processing_mode_fixed", "request_id": request_id})

        # Phase 1: Save initial opportunity record and release DB connection immediately
        async with get_db_session() as session:
            opp = Opportunity(
                request_id=request_id or "unknown",
                title=title,
                company=company,
                description=description
            )
            session.add(opp)
            await session.flush()
            opp_id = opp.id
            await session.commit()

        logger.info(
            f"Opportunity #{opp_id} saved. DB connection returned to pool before invoking external AI.",
            extra={"event": "db_session_released_before_external_io", "opportunity_id": opp_id, "request_id": request_id}
        )

        # Phase 2: Call external AI Service with 0 database connections held
        ai_result = await analyzer_client.analyze(title, company, description, request_id)

        # Phase 3: Acquire a fresh DB connection to save the final analysis result
        async with get_db_session() as session:
            analysis = Analysis(
                opportunity_id=opp_id,
                match_score=ai_result["match_score"],
                summary=ai_result["summary"],
                skills=ai_result["skills"],
                processing_mode="fixed"
            )
            session.add(analysis)
            await session.commit()

        logger.info(
            f"Analysis saved for opportunity #{opp_id}. DB connection returned to pool.",
            extra={"event": "db_session_released_after_external_io", "opportunity_id": opp_id, "request_id": request_id}
        )

        return {
            "opportunity_id": opp_id,
            "title": title,
            "company": company,
            "match_score": ai_result["match_score"],
            "summary": ai_result["summary"],
            "skills": ai_result["skills"],
            "processing_mode": "fixed",
            "downstream_processing_time_ms": ai_result.get("processing_time_ms")
        }

opportunity_service = OpportunityService()
