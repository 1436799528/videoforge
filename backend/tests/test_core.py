"""Tests for the core foundation modules (Milestone 1)."""

from __future__ import annotations

import pytest

from videoforge.core.config import AppConfig, get_config, reset_config, set_config
from videoforge.core import exceptions
from videoforge.core import validation


class TestConfig:
    def test_defaults(self):
        cfg = AppConfig(environment="test")
        assert cfg.app_name == "VIDEOFORGE AI"
        assert cfg.database_url.startswith("sqlite")
        assert cfg.is_sqlite()

    def test_injected_config(self):
        cfg = AppConfig(database_url="sqlite:///:memory:", environment="test")
        set_config(cfg)
        try:
            assert get_config().database_url == "sqlite:///:memory:"
        finally:
            reset_config()

    def test_extensions_normalised(self):
        cfg = AppConfig(environment="test", allowed_media_extensions=["MP4", "png"])
        assert cfg.allowed_media_extensions == [".mp4", ".png"]


class TestValidation:
    def test_slugify(self):
        assert validation.slugify("Hello World!") == "hello-world"

    def test_validate_slug_rejects_bad(self):
        with pytest.raises(exceptions.ValidationError):
            validation.validate_slug("Not A Slug!!")

    def test_safe_filename_strips_traversal(self):
        assert ".." not in validation.safe_filename("../../etc/passwd")

    def test_validate_non_empty(self):
        with pytest.raises(exceptions.ValidationError):
            validation.validate_non_empty("   ", field="name")


class TestExceptions:
    def test_error_hierarchy(self):
        assert issubclass(exceptions.SkillError, exceptions.VideoForgeError)
        assert issubclass(exceptions.AgentError, exceptions.VideoForgeError)
        assert issubclass(exceptions.ResourceExhaustedError, exceptions.VideoForgeError)
