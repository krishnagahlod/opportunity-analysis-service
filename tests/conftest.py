import os
import pytest
from app.core.config import settings

# Explicitly configure test overrides
settings.DATABASE_URL = "sqlite+aiosqlite:///./test_opportunity.db"
settings.ANALYZER_URL = "http://127.0.0.1:8001"
settings.IMPLEMENTATION_MODE = "broken"
settings.LOG_LEVEL = "WARNING"

@pytest.fixture(autouse=True)
def reset_settings():
    settings.DATABASE_URL = "sqlite+aiosqlite:///./test_opportunity.db"
    settings.ANALYZER_URL = "http://127.0.0.1:8001"
