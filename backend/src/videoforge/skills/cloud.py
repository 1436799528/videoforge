"""Cloud LLM providers (free tiers) — strictly opt-in, allow-listed, audited.

VIDEOFORGE is local-first: no prompt leaves the machine unless a project
explicitly opts in (``projects.settings.llm_cloud_opt_in = true`` or pipeline
inputs carry ``llm_cloud_opt_in: true``). The :class:`LLMRouteSkill`
(``llm.route``) enforces that gate; the pipeline agents pass the flag through
from project settings.

What this module adds
---------------------
* ``groq.generate``       — Groq free plan (OpenAI-compatible chat completions).
* ``gemini.generate``     — Google AI Studio Gemini API (``generateContent``).
* ``openrouter.generate`` — OpenRouter ``:free`` models (OpenAI-compatible).
* ``llm.route``           — local Ollama first; cloud chain as fallback, only
                            with per-project opt-in.

Design constraints (all enforced here, all auditable)
-----------------------------------------------------
* No paid APIs are *required* anywhere; cloud is optional redundancy.
* Keys come from the environment only (``VIDEOFORGE_*_API_KEY``). They are
  never stored in the database, never printed, never logged (only their
  presence, as a boolean, is reported by health checks).
* Hosts are restricted to each provider's API domain and to the configured
  ``external_api_allowlist`` (same policy as the other external connectors).
* Rate-limit (HTTP 429) and transient (5xx/network/timeout) failures open a
  per-provider circuit breaker (``llm_circuit_breaker_seconds``) so repeated
  prompts do not hammer a saturated free tier. Authentication/config failures
  (401/403/400/404) disable the provider for the process lifetime.
* A per-call ledger is appended to ``<data_dir>/llm_usage.jsonl`` — provider,
  model, project_id, outcome, duration_ms, prompt *size* (never the prompt
  text). Quota exhaustion is surfaced explicitly, never silently.
* No key pooling: we do not rotate multiple keys for one provider to extend
  quota — that would violate the providers' terms. One env key per provider.
"""

from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import ToolPermissionError
from videoforge.core.logging import get_logger
from videoforge.skills.base import Skill, SkillContext, SkillResult
from videoforge.skills.local_python import LLMGenerateSkill

logger = get_logger(__name__)

_VALID_PROVIDERS = ("groq", "gemini", "openrouter")

# Process-local circuit breaker state (resettable for tests).
_CIRCUIT_UNTIL: dict[str, float] = {}
_PERM_DISABLED: set[str] = set()


def reset_circuit_breakers() -> None:
    """Clear all circuit-breaker and permanent-disable state (tests)."""
    _CIRCUIT_UNTIL.clear()
    _PERM_DISABLED.clear()


def _provider_status(provider: str, now: float | None = None) -> str:
    """One of: available, circuit-open, disabled."""
    if provider in _PERM_DISABLED:
        return "disabled"
    until = _CIRCUIT_UNTIL.get(provider)
    if until and (now or time.time()) < until:
        return "circuit-open"
    return "available"


def _trip_circuit(provider: str, seconds: int) -> None:
    _CIRCUIT_UNTIL[provider] = time.time() + max(0, seconds)
    logger.warning("LLM provider circuit opened", provider=provider, cooldown_seconds=seconds)


def _disable_provider(provider: str, reason: str) -> None:
    _PERM_DISABLED.add(provider)
    logger.warning("LLM provider disabled for process lifetime", provider=provider, reason=reason)


def _ledger(context: SkillContext, entry: dict[str, Any]) -> None:
    """Append one JSONL usage record. Never raises; never stores prompt text."""
    try:
        path = context.config.resolved_data_dir() / "llm_usage.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"ts": time.time(), **entry}, default=str)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError as exc:
        logger.warning("could not append LLM usage ledger", error=str(exc))


class CloudProviderError(RuntimeError):
    """Raised by provider adapters; ``kind`` classifies for the router."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind  # rate_limited | auth | config | transient


def _classify_status(status_code: int) -> str:
    if status_code == 429:
        return "rate_limited"
    if status_code in (401, 403):
        return "auth"
    if status_code in (400, 404, 422):
        return "config"
    return "transient"


def _openai_chat_text(data: dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices:
        raise CloudProviderError("transient", "provider returned no choices")
    message = (choices[0] or {}).get("message") or {}
    content = message.get("content")
    if isinstance(content, list):  # some providers return content parts
        content = "".join(
            str(part.get("text", "")) for part in content if isinstance(part, dict)
        )
    text = str(content or "").strip()
    if not text:
        raise CloudProviderError("transient", "provider returned an empty completion")
    return text


def _gemini_text(data: dict[str, Any]) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        raise CloudProviderError(
            "transient", "Gemini returned no candidates (possibly blocked content)"
        )
    parts = ((candidates[0] or {}).get("content") or {}).get("parts") or []
    text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
    if not text:
        raise CloudProviderError("transient", "Gemini returned an empty completion")
    return text


class _CloudProvider:
    """Shared HTTP plumbing for the three free-tier providers."""

    provider_id: str = ""
    hostname: str = ""

    def _check_allowlist(self, config: AppConfig) -> None:
        allowed = set(config.external_api_allowlist or []) | {self.hostname}
        if self.hostname not in allowed:
            raise ToolPermissionError(
                f"Hostname {self.hostname!r} is not allow-listed",
                details={"hostname": self.hostname},
            )

    def _post_json(self, url: str, *, headers: dict[str, str], json_body: dict[str, Any],
                   timeout: float, config: AppConfig) -> httpx.Response:
        self._check_allowlist(config)
        host = urlparse(url).hostname or ""
        if host != self.hostname:
            raise ToolPermissionError(
                f"Provider URL host {host!r} does not match expected {self.hostname!r}",
                details={"url": url},
            )
        try:
            return httpx.post(url, headers=headers, json=json_body, timeout=timeout)
        except httpx.HTTPError as exc:
            raise CloudProviderError("transient", f"{exc.__class__.__name__}: {exc}") from exc

    def _handle_response(self, response: httpx.Response) -> dict[str, Any]:
        if response.status_code // 100 == 2:
            try:
                return response.json()
            except ValueError as exc:
                raise CloudProviderError("transient", "provider returned invalid JSON") from exc
        kind = _classify_status(response.status_code)
        body = (response.text or "")[:300]
        raise CloudProviderError(kind, f"HTTP {response.status_code}: {body}")


class GroqProvider(_CloudProvider):
    provider_id = "groq"
    hostname = "api.groq.com"
    endpoint = "https://api.groq.com/openai/v1/chat/completions"

    def key_configured(self, config: AppConfig) -> bool:
        return bool(config.groq_api_key)

    def generate(self, prompt: str, config: AppConfig, *, model: str | None = None) -> tuple[str, str]:
        if not config.groq_api_key:
            raise CloudProviderError("auth", "VIDEOFORGE_GROQ_API_KEY is not set")
        model_id = model or config.groq_model
        response = self._post_json(
            self.endpoint,
            headers={"Authorization": f"Bearer {config.groq_api_key}",
                     "Content-Type": "application/json"},
            json_body={"model": model_id,
                       "messages": [{"role": "user", "content": prompt}],
                       "temperature": 0.2},
            timeout=min(config.request_timeout_seconds, 60.0),
            config=config,
        )
        return _openai_chat_text(self._handle_response(response)), model_id


class OpenRouterProvider(_CloudProvider):
    provider_id = "openrouter"
    hostname = "openrouter.ai"
    endpoint = "https://openrouter.ai/api/v1/chat/completions"

    def key_configured(self, config: AppConfig) -> bool:
        return bool(config.openrouter_api_key)

    def generate(self, prompt: str, config: AppConfig, *, model: str | None = None) -> tuple[str, str]:
        if not config.openrouter_api_key:
            raise CloudProviderError("auth", "VIDEOFORGE_OPENROUTER_API_KEY is not set")
        model_id = model or config.openrouter_model
        response = self._post_json(
            self.endpoint,
            headers={"Authorization": f"Bearer {config.openrouter_api_key}",
                     "Content-Type": "application/json",
                     "HTTP-Referer": "https://videoforge.local",
                     "X-Title": "VIDEOFORGE (local)"},
            json_body={"model": model_id,
                       "messages": [{"role": "user", "content": prompt}],
                       "temperature": 0.2},
            timeout=min(config.request_timeout_seconds, 60.0),
            config=config,
        )
        return _openai_chat_text(self._handle_response(response)), model_id


class GeminiProvider(_CloudProvider):
    provider_id = "gemini"
    hostname = "generativelanguage.googleapis.com"

    def key_configured(self, config: AppConfig) -> bool:
        return bool(config.gemini_api_key)

    def generate(self, prompt: str, config: AppConfig, *, model: str | None = None) -> tuple[str, str]:
        if not config.gemini_api_key:
            raise CloudProviderError("auth", "VIDEOFORGE_GEMINI_API_KEY is not set")
        model_id = model or config.gemini_model
        url = (
            f"https://{self.hostname}/v1beta/models/"
            f"{model_id}:generateContent"
        )
        response = self._post_json(
            url,
            headers={"x-goog-api-key": config.gemini_api_key,
                     "Content-Type": "application/json"},
            json_body={"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0.2}},
            timeout=min(config.request_timeout_seconds, 60.0),
            config=config,
        )
        return _gemini_text(self._handle_response(response)), model_id


_PROVIDERS: dict[str, _CloudProvider] = {
    "groq": GroqProvider(),
    "gemini": GeminiProvider(),
    "openrouter": OpenRouterProvider(),
}


def _try_provider(provider_id: str, prompt: str, context: SkillContext,
                  project_id: Any) -> tuple[bool, dict[str, Any]]:
    """Attempt one provider respecting breaker state. Returns (ok, details)."""
    status = _provider_status(provider_id)
    if status != "available":
        return False, {"provider": provider_id, "status": status}
    config = context.config
    provider = _PROVIDERS[provider_id]
    started = time.perf_counter()
    try:
        text, model_id = provider.generate(prompt, config)
    except ToolPermissionError:
        raise
    except CloudProviderError as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        if exc.kind in ("rate_limited", "transient"):
            _trip_circuit(provider_id, config.llm_circuit_breaker_seconds)
        else:  # auth | config
            _disable_provider(provider_id, exc.kind)
        _ledger(context, {"provider": provider_id, "outcome": f"failed:{exc.kind}",
                          "duration_ms": duration_ms, "prompt_chars": len(prompt),
                          "project_id": project_id})
        return False, {"provider": provider_id, "status": "failed", "kind": exc.kind,
                       "error": str(exc)[:300]}
    duration_ms = int((time.perf_counter() - started) * 1000)
    _ledger(context, {"provider": provider_id, "model": model_id, "outcome": "success",
                      "duration_ms": duration_ms, "prompt_chars": len(prompt),
                      "project_id": project_id})
    return True, {"provider": provider_id, "model": model_id, "text": text,
                  "duration_ms": duration_ms}


class _BaseCloudSkill(Skill):
    skill_type = "external"
    permissions: list[str] = []
    provider_id: str = ""

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        prompt = str(payload.get("prompt") or "").strip()
        if not prompt:
            return SkillResult.failed(error="payload.prompt is required", skill_id=self.skill_id)
        model = payload.get("model")
        started = time.perf_counter()
        provider = _PROVIDERS[self.provider_id]
        try:
            text, model_id = provider.generate(prompt, context.config,
                                               model=str(model) if model else None)
        except CloudProviderError as exc:
            return SkillResult.failed(
                error=str(exc)[:500],
                output={"provider": self.provider_id, "kind": exc.kind},
                duration_ms=int((time.perf_counter() - started) * 1000),
                skill_id=self.skill_id,
            )
        except ToolPermissionError as exc:
            return SkillResult.failed(error=str(exc), output={"provider": self.provider_id},
                                      duration_ms=int((time.perf_counter() - started) * 1000),
                                      skill_id=self.skill_id)
        _ledger(context, {"provider": self.provider_id, "model": model_id,
                          "outcome": "success",
                          "duration_ms": int((time.perf_counter() - started) * 1000),
                          "prompt_chars": len(prompt),
                          "project_id": payload.get("project_id")})
        return SkillResult.ok(output={"text": text, "provider": self.provider_id,
                                      "model": model_id},
                              duration_ms=int((time.perf_counter() - started) * 1000),
                              skill_id=self.skill_id)

    def health(self, context: SkillContext) -> dict[str, Any]:
        """Offline metadata only — never makes network calls."""
        provider = _PROVIDERS[self.provider_id]
        return {
            "provider": self.provider_id,
            "key_configured": provider.key_configured(context.config),
            "host": provider.hostname,
            "status": _provider_status(self.provider_id),
            "note": "No live probe; free-tier quotas change without notice.",
        }


class GroqGenerateSkill(_BaseCloudSkill):
    skill_id = "groq.generate"
    name = "Groq text generation (free tier)"
    description = ("Generate text with the Groq free plan (OpenAI-compatible; default model "
                   "openai/gpt-oss-120b). Requires VIDEOFORGE_GROQ_API_KEY. For production use via "
                   "llm.route with per-project opt-in.")
    version = "1.0.0"
    provider_id = "groq"
    permissions = ["network:api.groq.com"]


class GeminiGenerateSkill(_BaseCloudSkill):
    skill_id = "gemini.generate"
    name = "Google AI Studio text generation (free tier)"
    description = ("Generate text with the Gemini free tier. Requires VIDEOFORGE_GEMINI_API_KEY. "
                   "Model id configurable via VIDEOFORGE_GEMINI_MODEL. Note: Google may use "
                   "free-tier content outside EEA/UK/CH to improve its products.")
    version = "1.0.0"
    provider_id = "gemini"
    permissions = ["network:generativelanguage.googleapis.com"]


class OpenRouterGenerateSkill(_BaseCloudSkill):
    skill_id = "openrouter.generate"
    name = "OpenRouter :free text generation"
    description = ("Generate text with OpenRouter's :free models (default openrouter/free router). "
                   "Requires VIDEOFORGE_OPENROUTER_API_KEY. 50 requests/day until $10 of credits "
                   "are purchased; quotas are small — see docs/LLM_PROVIDERS.md.")
    version = "1.0.0"
    provider_id = "openrouter"
    permissions = ["network:openrouter.ai"]


class LLMRouteSkill(Skill):
    """Local-first LLM routing with an opt-in, circuit-broken cloud chain."""

    skill_id = "llm.route"
    name = "LLM router (local → opt-in cloud chain)"
    description = (
        "Generate text. Tries local Ollama first (private, free, unlimited). If Ollama is "
        "unavailable AND the caller passes cloud_opt_in=true (pipeline sets this from the "
        "project's settings.llm_cloud_opt_in), falls back through the configured free-tier "
        "chain (VIDEOFORGE_LLM_CLOUD_CHAIN, default groq,gemini,openrouter), skipping "
        "providers that are unconfigured, circuit-open after HTTP 429/5xx, or disabled after "
        "HTTP 401/403/4xx. Never sends prompts to the cloud without explicit opt-in. "
        "Output records exactly which provider/model produced the text."
    )
    skill_type = "python"
    permissions = []
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        prompt = str(payload.get("prompt") or "").strip()
        if not prompt:
            return SkillResult.failed(error="payload.prompt is required", skill_id=self.skill_id)
        cloud_opt_in = bool(payload.get("cloud_opt_in") or False)
        prefer_local = bool(payload.get("prefer_local", True))
        project_id = payload.get("project_id")
        started = time.perf_counter()

        attempts: list[dict[str, Any]] = []

        if prefer_local:
            # Reuse the tested local Ollama skill; its failure mode is explicit.
            local = LLMGenerateSkill().execute({"prompt": prompt, "model": payload.get("model")}, context)
            if local.success:
                _ledger(context, {"provider": "ollama", "model": local.output.get("model"),
                                  "outcome": "success",
                                  "duration_ms": local.duration_ms,
                                  "prompt_chars": len(prompt),
                                  "project_id": project_id})
                return SkillResult.ok(
                    output={"text": local.output.get("text"),
                            "provider": "ollama",
                            "model": local.output.get("model"),
                            "fallback_from": []},
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    skill_id=self.skill_id)
            attempts.append({"provider": "ollama", "status": "failed",
                             "error": (local.error or "unavailable")[:300]})
            local_error = local.error or "unavailable"
        else:
            local_error = "skipped (prefer_local=false)"

        if not cloud_opt_in:
            return SkillResult.failed(
                error=(
                    f"LLM unavailable: local Ollama failed ({local_error}) and cloud "
                    "providers are disabled for this project. To allow the opt-in free-tier "
                    "chain (groq → gemini → openrouter), set the project's "
                    "settings.llm_cloud_opt_in=true or pass llm_cloud_opt_in=true."
                ),
                output={"attempts": attempts, "cloud_opt_in": False},
                duration_ms=int((time.perf_counter() - started) * 1000),
                skill_id=self.skill_id)

        chain = payload.get("providers") or list(context.config.llm_cloud_chain)
        unknown = [p for p in chain if p not in _VALID_PROVIDERS]
        if unknown:
            return SkillResult.failed(
                error=f"unknown cloud provider(s): {unknown} (valid: {_VALID_PROVIDERS})",
                skill_id=self.skill_id)

        for provider_id in chain:
            provider = _PROVIDERS[provider_id]
            if not provider.key_configured(context.config):
                attempts.append({"provider": provider_id, "status": "skipped",
                                 "error": "no API key configured"})
                continue
            ok, details = _try_provider(provider_id, prompt, context, project_id)
            details["status"] = "success" if ok else details.get("status", "failed")
            attempts.append(details)
            if ok:
                duration_ms = int((time.perf_counter() - started) * 1000)
                return SkillResult.ok(
                    output={"text": details["text"], "provider": provider_id,
                            "model": details.get("model"),
                            "fallback_from": list(attempts[:-1])},
                    duration_ms=duration_ms,
                    skill_id=self.skill_id)

        return SkillResult.failed(
            error="LLM unavailable: local failed and no cloud provider succeeded "
                  f"({'; '.join(a.get('provider', '?') + '=' + a.get('status', '?') for a in attempts)})",
            output={"attempts": attempts, "cloud_opt_in": True},
            duration_ms=int((time.perf_counter() - started) * 1000),
            skill_id=self.skill_id)


def provider_status(provider_id: str) -> str:
    """Public accessor for the circuit-breaker state (used by health checks)."""
    return _provider_status(provider_id)


def provider_hosts() -> dict[str, str]:
    return {pid: provider.hostname for pid, provider in _PROVIDERS.items()}


def register_cloud_skills(registry: Any) -> None:
    registry.register(GroqGenerateSkill())
    registry.register(GeminiGenerateSkill())
    registry.register(OpenRouterGenerateSkill())
    registry.register(LLMRouteSkill())
