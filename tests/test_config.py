from __future__ import annotations

from pathlib import Path

from src.config import PipelineConfig, reset_config


def test_defaults():
    reset_config()
    cfg = PipelineConfig()
    assert cfg.http_retries == 3
    assert cfg.rate_limit_rps == 1.0
    assert cfg.dry_run is False
    assert cfg.raw_root == Path("data") / "raw"
    assert cfg.clean_root == Path("data") / "clean"
    assert cfg.quarantine_root == Path("data") / "quarantine"


def test_env_override(monkeypatch):
    reset_config()
    monkeypatch.setenv("HTTP_RETRIES", "5")
    monkeypatch.setenv("DRY_RUN", "true")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    cfg = PipelineConfig()
    assert cfg.http_retries == 5
    assert cfg.dry_run is True
    assert cfg.log_level == "DEBUG"


def test_api_key_from_env(monkeypatch):
    reset_config()
    monkeypatch.setenv("AGMARKNET_API_KEY", "test-secret-key")
    cfg = PipelineConfig()
    assert cfg.agmarknet_api_key == "test-secret-key"
