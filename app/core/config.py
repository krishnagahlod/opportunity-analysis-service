import os
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    APP_NAME: str = "Opportunity Analysis Service"
    APP_ENV: str = "production"
    LOG_LEVEL: str = "INFO"

    # Architecture Switch: "broken" holds DB connection during downstream calls; "fixed" scopes DB sessions
    IMPLEMENTATION_MODE: Literal["broken", "fixed"] = "broken"

    # Database Configuration
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@postgres:5432/opportunity_db"
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 0
    DB_POOL_TIMEOUT: float = 5.0
    DB_ECHO: bool = False

    # Downstream Mock AI Analyzer Configuration
    ANALYZER_URL: str = "http://analyzer:8001"
    ANALYZER_TIMEOUT_SECONDS: float = 10.0

settings = Settings()
