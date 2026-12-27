"""Application configuration loaded from environment variables."""

from functools import lru_cache
import re
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed environment settings for the FastAPI backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "AI Sustainability Action Planner API"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api"

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # MongoDB Atlas
    mongodb_uri: str = ""
    mongodb_db_name: str = "sustainability_planner"

    # Auth / JWT
    jwt_secret_key: str = "change-me-in-env-before-production"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60

    # Groq Cloud API
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    # Embeddings & FAISS RAG
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    faiss_index_dir: str = "app/rag/index"
    rag_documents_dir: str = "app/rag/documents"
    rag_top_k: int = 4

    # Langfuse Tracing
    langfuse_enabled: bool = False
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # Configurable Carbon Emission Factors (provisional defaults)
    electricity_emission_factor: float = 0.716  # kg CO2e per kWh
    petrol_emission_factor: float = 2.31        # kg CO2e per litre
    diesel_emission_factor: float = 2.68        # kg CO2e per litre
    water_emission_factor: float = 0.0003       # kg CO2e per litre

    @field_validator("cors_origins")
    @classmethod
    def strip_cors_origins(cls, value: str) -> str:
        return value.strip()

    @property
    def cors_origins_list(self) -> List[str]:
        origins: List[str] = []
        for item in re.split(r"[,;\s]+", self.cors_origins):
            cleaned = item.strip().strip("\"'").rstrip("/")
            if cleaned and cleaned not in origins:
                origins.append(cleaned)
        return origins


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
