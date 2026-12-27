"""Tests for the multi-provider LLM chain (llm.route + cloud provider skills).

All network access is mocked; no live calls are made. The suite verifies the
safety contract that matters most here: prompts never reach the cloud without
per-project opt-in, keys never appear in outputs/ledgers/health, and failures
fall back (or fail loudly) in a documented order.
"""

from __future__ import annotations

import json

import httpx
import pytest

from videoforge.core.config import AppConfig
from videoforge.skills.base import SkillContext
from videoforge.skills.cloud import (
    GroqGenerateSkill,
    LLMRouteSkill,
    _PROVIDERS,
    reset_circuit_breakers,
)
from videoforge.skills.registry import build_registry


@pytest.fixture()
def config(tmp_path) -> AppConfig:
    cfg = AppConfig(
        environment="test",
        database_url="sqlite:///:memory:",
        data_dir=tmp_path / "data",
        temp_dir=tmp_path / "data" / "tmp",
        tool_execution_timeout_seconds=30.0,
        request_timeout_seconds=5.0,
        groq_api_key="test-groq-key",
        gemini_api_key="test-gemini-key",
        openrouter_api_key="test-openrouter-key",
        llm_circuit_breaker_seconds=600,
    )
    cfg.resolved_data_dir().mkdir(parents=True, exist_ok=True)
    reset_circuit_breakers()
    yield cfg
    reset_circuit_breakers()


@pytest.fixture()
def ctx(config) -> SkillContext:
    return SkillContext(config=config, work_dir=config.resolved_data_dir() / "work")


class FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=None)


def _mock_llm_http(monkeypatch, handlers, *, ollama: str = "down"):
    """Single dispatcher for ALL LLM httpx.post calls.

    local_python and cloud share one httpx module object, so a single fake must
    route both the Ollama endpoint and the provider endpoints.
    handlers: host substring -> callable(url, json_body) -> FakeResponse
    """
    calls: list[str] = []

    def fake_post(url, **kwargs):
        url = str(url)
        calls.append(url)
        if "11434" in url:
            if ollama == "ok":
                return FakeResponse(200, {"response": "local answer",
                                          "eval_count": 7, "done": True})
            raise httpx.ConnectError("connection refused")
        body = kwargs.get("json") or {}
        for host, handler in handlers.items():
            if host in url:
                return handler(url, body)
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr("videoforge.skills.cloud.httpx.post", fake_post)
    return calls


def _openai_payload(text: str) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def _gemini_payload(text: str) -> dict:
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}


class TestRoute:
    def test_local_ollama_preferred(self, ctx, monkeypatch):
        _mock_llm_http(monkeypatch, {}, ollama="ok")
        result = LLMRouteSkill().execute({"prompt": "hello", "cloud_opt_in": True}, ctx)
        assert result.success
        assert result.output["provider"] == "ollama"
        assert result.output["text"] == "local answer"

    def test_fails_closed_without_opt_in(self, ctx, monkeypatch):
        calls = _mock_llm_http(monkeypatch, {})
        result = LLMRouteSkill().execute({"prompt": "hello"}, ctx)
        assert not result.success
        assert "disabled for this project" in (result.error or "")
        assert all("11434" in c for c in calls)  # local attempted, cloud never touched

    def test_cloud_chain_used_with_opt_in(self, ctx, monkeypatch):
        calls = _mock_llm_http(monkeypatch, {
            "api.groq.com": lambda url, body: FakeResponse(200, _openai_payload("groq answer")),
        })
        result = LLMRouteSkill().execute(
            {"prompt": "hello", "cloud_opt_in": True, "project_id": 42}, ctx)
        assert result.success
        assert result.output["provider"] == "groq"
        assert result.output["text"] == "groq answer"
        assert result.output["model"] == "openai/gpt-oss-120b"
        assert result.output["fallback_from"][0]["provider"] == "ollama"
        assert sum("11434" not in c for c in calls) == 1  # exactly one cloud call

    def test_429_falls_back_and_trips_circuit(self, ctx, monkeypatch):
        calls = _mock_llm_http(monkeypatch, {
            "api.groq.com": lambda url, body: FakeResponse(429, text="rate limited"),
            "generativelanguage.googleapis.com": lambda url, body: FakeResponse(
                200, _gemini_payload("gemini answer")),
        })
        first = LLMRouteSkill().execute({"prompt": "hello", "cloud_opt_in": True}, ctx)
        assert first.output["provider"] == "gemini"
        # Circuit for groq must now be open → second call skips groq without HTTP.
        groq_hits_before = sum("groq" in c for c in calls)
        second = LLMRouteSkill().execute({"prompt": "hello again", "cloud_opt_in": True}, ctx)
        assert second.output["provider"] == "gemini"
        assert sum("groq" in c for c in calls) == groq_hits_before
        skipped = [a for a in second.output["fallback_from"] if a["provider"] == "groq"]
        assert skipped and skipped[0]["status"] == "circuit-open"
        first_attempt_kinds = {
            a["provider"]: a.get("kind") for a in first.output["fallback_from"]
        }
        assert first_attempt_kinds.get("groq") == "rate_limited"

    def test_all_providers_fail(self, ctx, monkeypatch):
        _mock_llm_http(monkeypatch, {
            "api.groq.com": lambda url, body: FakeResponse(500, text="boom"),
            "generativelanguage.googleapis.com": lambda url, body: FakeResponse(500, text="boom"),
            "openrouter.ai": lambda url, body: FakeResponse(500, text="boom"),
        })
        result = LLMRouteSkill().execute({"prompt": "hello", "cloud_opt_in": True}, ctx)
        assert not result.success
        assert "no cloud provider succeeded" in (result.error or "")
        providers = [a["provider"] for a in result.output["attempts"]]
        assert providers == ["ollama", "groq", "gemini", "openrouter"]

    def test_401_disables_provider_for_process(self, ctx, monkeypatch):
        _mock_llm_http(monkeypatch, {
            "api.groq.com": lambda url, body: FakeResponse(401, text="bad key"),
            "generativelanguage.googleapis.com": lambda url, body: FakeResponse(
                200, _gemini_payload("gemini answer")),
            "openrouter.ai": lambda url, body: FakeResponse(
                200, _openai_payload("openrouter answer")),
        })
        LLMRouteSkill().execute({"prompt": "hello", "cloud_opt_in": True}, ctx)
        result = LLMRouteSkill().execute({"prompt": "hello again", "cloud_opt_in": True}, ctx)
        assert result.output["provider"] == "gemini"
        fallback = {a["provider"]: a for a in result.output["fallback_from"]}
        assert fallback.get("groq", {}).get("status") == "disabled"

    def test_unknown_provider_rejected(self, ctx, monkeypatch):
        result = LLMRouteSkill().execute(
            {"prompt": "hello", "cloud_opt_in": True, "providers": ["nope"]}, ctx)
        assert not result.success
        assert "unknown cloud provider" in (result.error or "")


class TestCloudSkills:
    def test_groq_direct_requires_key(self, tmp_path):
        cfg = AppConfig(environment="test", database_url="sqlite:///:memory:",
                        data_dir=tmp_path / "d", temp_dir=tmp_path / "d" / "t")
        cfg.resolved_data_dir().mkdir(parents=True, exist_ok=True)
        ctx = SkillContext(config=cfg, work_dir=cfg.resolved_data_dir())
        result = GroqGenerateSkill().execute({"prompt": "hi"}, ctx)
        assert not result.success
        assert "VIDEOFORGE_GROQ_API_KEY" in (result.error or "")

    def test_openrouter_success_and_model(self, ctx, monkeypatch):
        calls = _mock_llm_http(monkeypatch, {
            "openrouter.ai": lambda url, body: FakeResponse(200, _openai_payload("or answer")),
        })
        from videoforge.skills.cloud import OpenRouterGenerateSkill

        result = OpenRouterGenerateSkill().execute({"prompt": "hi"}, ctx)
        assert result.success
        assert result.output["model"] == "openrouter/free"
        assert result.output["text"] == "or answer"
        assert len(calls) == 1

    def test_registry_registers_cloud_skills_and_health(self, config):
        registry = build_registry(config)
        ids = {row["skill_id"] for row in registry.list()}
        assert {"llm.route", "groq.generate", "gemini.generate", "openrouter.generate"} <= ids
        health = registry.health()
        providers = health["llm_providers"]
        assert providers["groq"]["key_configured"] is True
        assert providers["groq"]["host"] == "api.groq.com"
        assert "test-groq-key" not in json.dumps(health)

    def test_ledger_omits_prompt_text(self, ctx, monkeypatch):
        _mock_llm_http(monkeypatch, {
            "api.groq.com": lambda url, body: FakeResponse(200, _openai_payload("answer")),
        })
        prompt = "SENTINEL-PROMPT-CONTENT-12345"
        result = LLMRouteSkill().execute({"prompt": prompt, "cloud_opt_in": True}, ctx)
        assert result.success
        ledger = (ctx.config.resolved_data_dir() / "llm_usage.jsonl").read_text()
        assert "SENTINEL-PROMPT-CONTENT-12345" not in ledger
        assert "groq" in ledger

    def test_gemini_blocked_response_is_typed_failure(self, ctx, monkeypatch):
        _mock_llm_http(monkeypatch, {
            "generativelanguage.googleapis.com": lambda url, body: FakeResponse(
                200, {"candidates": []}),
            "api.groq.com": lambda url, body: FakeResponse(500, text="boom"),
            "openrouter.ai": lambda url, body: FakeResponse(500, text="boom"),
        })
        result = LLMRouteSkill().execute({"prompt": "hi", "cloud_opt_in": True}, ctx)
        assert not result.success
        provider_errors = {a.get("provider"): a.get("kind") for a in result.output["attempts"]}
        assert provider_errors.get("gemini") == "transient"
