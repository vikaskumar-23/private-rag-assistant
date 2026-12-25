from pathlib import Path

import pytest

from app.config import API_DIR, load_settings


def test_defaults_come_from_config_yaml(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("PRAG_DATA_DIR", "PRAG_CORS_ORIGINS", "PRAG_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    settings = load_settings()
    assert settings.data_dir == API_DIR / "data"
    assert "http://localhost:5181" in settings.cors_origins


def test_environment_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PRAG_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PRAG_CORS_ORIGINS", "https://a.example, https://b.example")
    settings = load_settings()
    assert settings.data_dir == tmp_path
    assert settings.cors_origins == ["https://a.example", "https://b.example"]


def test_an_unknown_setting_is_rejected(tmp_path: Path) -> None:
    text = (API_DIR / "config.yaml").read_text(encoding="utf-8")
    bad = tmp_path / "config.yaml"
    typo = text.replace("data_dir: data", "data_dir: data\n  dta_dir: typo")
    bad.write_text(typo, encoding="utf-8")
    with pytest.raises(ValueError):
        load_settings(bad)
