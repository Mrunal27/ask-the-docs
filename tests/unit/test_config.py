import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ask_the_docs.config import Settings, get_settings

ENV_EXAMPLE = Path(__file__).parents[2] / ".env.example"
ENV_LINE = re.compile(r"^#?\s*([A-Z][A-Z0-9_]*)=(.*)$")
SECRET_FIELDS = {"anthropic_api_key"}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def make_settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)  # pyright:ignore[reportCallIssue, reportCallIIssue]


def test_defaults_load_without_env() -> None:
    settings = make_settings()
    assert settings.top_k == 5
    assert settings.chunk_size == 1000
    assert settings.anthropic_api_key is None


def test_env_var_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOP_K", "8")
    assert make_settings().top_k == 8


def test_api_key_is_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-123")
    settings = make_settings()
    assert "sk-test-123" not in repr(settings)
    assert settings.anthropic_api_key is not None
    assert settings.anthropic_api_key.get_secret_value() == "sk-test-123"


@pytest.mark.parametrize("overlap", [1000, 1500])
def test_overlap_must_be_smaller_than_chunk_size(overlap: int) -> None:
    with pytest.raises(ValidationError, match="must be smaller than"):
        make_settings(chunk_size=1000, chunk_overlap=overlap)


@pytest.mark.parametrize(
    ("field", "value"),
    [("top_k", 0), ("chunk_size", -1), ("log_level", "VERBOSE")],
)
def test_invalid_values_are_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        make_settings(**{field: value})


def test_get_settings_is_cached() -> None:
    get_settings.cache_clear()
    try:
        assert get_settings() is get_settings()
    finally:
        get_settings.cache_clear()


def _parse_env_example() -> dict[str, str]:
    """Return {field_name: value} for every KEY=value line, commented or not."""
    entries: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        if match := ENV_LINE.match(line.strip()):
            entries[match.group(1).lower()] = match.group(2).strip()
    return entries


def test_env_example_lists_every_setting() -> None:
    assert set(_parse_env_example()) == set(Settings.model_fields)


def test_env_example_values_match_defaults() -> None:
    for field, raw in _parse_env_example().items():
        if field in SECRET_FIELDS:
            continue
        documented = getattr(make_settings(**{field: raw}), field)
        default = Settings.model_fields[field].default
        assert documented == default, (
            f"{field.upper()}: .env.example has {raw!r}, default {default!r}"
        )
