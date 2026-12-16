
"""The settings: settings.py runs afresh, with only the variables a test sets."""

import runpy

import dotenv
import pytest

from capstone_project import config


@pytest.fixture
def load_settings(monkeypatch):
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: None)

    def load(**variables):
        for name in (
            "PROVIDER",
            "MODEL",
            "GOOGLE_API_KEY",
            "ANTHROPIC_API_KEY",
            "DATA_DIR",
            "MONGODB_URI",
            "WEB_SEARCH",
            "LANGFUSE_PUBLIC_KEY",
            "LANGFUSE_SECRET_KEY",
            "LANGFUSE_BASE_URL",
            "LANGFUSE_TRACING_ENABLED",
            "LANGFUSE_TRACING_ENVIRONMENT",
            "TRACE_CONTENT",
        ):
            monkeypatch.delenv(name, raising=False)

        for name, value in variables.items():
            monkeypatch.setenv(name, value)

        return runpy.run_path(config.__file__)

    return load


def test_default_provider(load_settings):
    settings = load_settings()

    assert settings["PROVIDER"] == "anthropic"
    assert settings["MODEL"] == "claude-haiku-5-5"


@pytest.mark.parametrize(
    ("provider", "key", "model"),
    [
        ("google", "g-key", "gemini-3.5-flash-lite"),
        ("anthropic", "a-key", "claude-haiku-5-5"),
    ],
)
def test_provider_picks_its_key_and_model(load_settings, provider, key, model):
    settings = load_settings(
        PROVIDER=provider,
        GOOGLE_API_KEY="g-key",
        ANTHROPIC_API_KEY="a-key",
    )

    assert settings["API_KEY"] == key
    assert settings["MODEL"] == model


def test_custom_model(load_settings):
    settings = load_settings(
        PROVIDER="anthropic",
        MODEL="custom-model",
    )

    assert settings["MODEL"] == "custom-model"


def test_invalid_provider(load_settings):
    with pytest.raises(ValueError, match="PROVIDER must be google or anthropic"):
        load_settings(PROVIDER="invalid")


def test_custom_data_dir(load_settings):
    settings = load_settings(DATA_DIR="custom_data")

    assert settings["DATA_DIR"].name == "custom_data"


def test_default_data_dir(load_settings):
    settings = load_settings()

    assert settings["DATA_DIR"].name == "data"


def test_mongodb_uri(load_settings):
    settings = load_settings(MONGODB_URI="mongodb://localhost:27017/test")

    assert settings["MONGODB_URI"] == "mongodb://localhost:27017/test"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("true", True),
        ("false", False),
    ],
)
def test_web_search(load_settings, value, expected):
    settings = load_settings(WEB_SEARCH=value)

    assert settings["WEB_SEARCH"] is expected


def test_web_search_defaults_to_false(load_settings):
    settings = load_settings()

    assert settings["WEB_SEARCH"] is False


def test_langfuse_tracing_enabled(load_settings):
    settings = load_settings(
        LANGFUSE_PUBLIC_KEY="pk-lf-test",
        LANGFUSE_SECRET_KEY="sk-lf-test",
    )

    assert settings["TRACING"] is True


def test_langfuse_tracing_requires_both_keys(load_settings):
    settings = load_settings(
        LANGFUSE_PUBLIC_KEY="pk-lf-test",
    )

    assert settings["TRACING"] is False


def test_langfuse_tracing_can_be_disabled(load_settings):
    settings = load_settings(
        LANGFUSE_PUBLIC_KEY="pk-lf-test",
        LANGFUSE_SECRET_KEY="sk-lf-test",
        LANGFUSE_TRACING_ENABLED="false",
    )

    assert settings["TRACING"] is False


def test_trace_content_defaults_to_false(load_settings):
    settings = load_settings()

    assert settings["TRACE_CONTENT"] is False


def test_trace_content_can_be_enabled(load_settings):
    settings = load_settings(TRACE_CONTENT="true")

    assert settings["TRACE_CONTENT"] is True


def test_langfuse_custom_environment(load_settings):
    settings = load_settings(
        LANGFUSE_TRACING_ENVIRONMENT="development",
    )

    assert settings["LANGFUSE_ENVIRONMENT"] == "development"
