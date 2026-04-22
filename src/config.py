from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class PipelineConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Paths
    data_root: Path = Field(default=Path("data"))
    manifests_root: Path = Field(default=Path("manifests"))

    # HTTP behaviour
    http_retries: int = Field(default=3, ge=1, le=10)
    http_timeout_seconds: float = Field(default=30.0, gt=0)
    rate_limit_rps: float = Field(default=1.0, gt=0, le=10)
    user_agent: str = Field(default="AgriSathi-DataPipeline/1.0 (+contact@agrisathi.in)")

    # Source API credentials — sourced from .env, never hardcoded
    agmarknet_api_key: str | None = Field(default=None)
    imd_api_key: str | None = Field(default=None)
    data_gov_api_key: str | None = Field(default=None)

    # Normalization
    fuzzy_match_threshold: float = Field(default=0.80, ge=0.0, le=1.0)

    # Runtime
    log_level: str = Field(default="INFO")
    dry_run: bool = Field(default=False)

    @property
    def raw_root(self) -> Path:
        return self.data_root / "raw"

    @property
    def clean_root(self) -> Path:
        return self.data_root / "clean"

    @property
    def quarantine_root(self) -> Path:
        return self.data_root / "quarantine"

    @property
    def rag_root(self) -> Path:
        return self.data_root / "rag"


_config: PipelineConfig | None = None


def get_config() -> PipelineConfig:
    global _config
    if _config is None:
        _config = PipelineConfig()
    return _config


def reset_config() -> None:
    """Reset singleton — used in tests to inject fresh config."""
    global _config
    _config = None
