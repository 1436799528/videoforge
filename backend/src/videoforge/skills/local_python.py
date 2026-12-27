"""Local Python skills.

These run in-process and never touch the network or the shell. The LLM skill
is a real Ollama client; when Ollama is unreachable it fails with a clear
error so callers can choose a deterministic fallback (never silently
fabricating model output).
"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from videoforge.core.exceptions import ValidationError
from videoforge.core.logging import get_logger
from videoforge.skills.base import Skill, SkillContext, SkillResult

logger = get_logger(__name__)


class LLMGenerateSkill(Skill):
    skill_id = "llm.generate"
    name = "Ollama text generation"
    description = "Generate text with a local Ollama model (no paid API required)."
    skill_type = "python"
    permissions = []  # in-process HTTP call to localhost Ollama; no tools
    version = "1.0.0"

    def __init__(self, *, default_model: str | None = None) -> None:
        self.default_model = default_model

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        prompt = payload.get("prompt")
        if not prompt or not str(prompt).strip():
            return SkillResult.failed(error="payload.prompt is required", skill_id=self.skill_id)
        model = payload.get("model") or self.default_model or context.config.default_llm_model
        base_url = context.config.ollama_base_url.rstrip("/")
        timeout = context.config.request_timeout_seconds

        start = time.perf_counter()
        try:
            response = httpx.post(
                f"{base_url}/api/generate",
                json={"model": model, "prompt": str(prompt), "stream": False},
                timeout=timeout,
            )
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError as exc:
            return SkillResult.failed(
                error=f"Ollama request failed: {exc.__class__.__name__}: {exc}",
                output={"model": model, "base_url": base_url},
                duration_ms=int((time.perf_counter() - start) * 1000),
                skill_id=self.skill_id,
            )
        text = str(data.get("response", "")).strip()
        return SkillResult.ok(
            output={
                "text": text,
                "model": model,
                "eval_count": data.get("eval_count"),
                "done": data.get("done"),
            },
            duration_ms=int((time.perf_counter() - start) * 1000),
            skill_id=self.skill_id,
        )

    def health(self, context: SkillContext) -> dict[str, Any]:
        """Probe Ollama; used by the Agent Monitor page."""
        base_url = context.config.ollama_base_url.rstrip("/")
        try:
            response = httpx.get(f"{base_url}/api/tags", timeout=5.0)
            response.raise_for_status()
            models = [m.get("name") for m in response.json().get("models", [])]
            return {"available": True, "models": models, "base_url": base_url}
        except Exception as exc:
            return {"available": False, "models": [], "base_url": base_url, "error": str(exc)}


class TextStatsSkill(Skill):
    skill_id = "text.stats"
    name = "Text statistics"
    description = "Count words, characters and estimate reading time."
    skill_type = "python"
    permissions = []
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        text = str(payload.get("text") or "")
        words = len(text.split())
        return SkillResult.ok(
            output={
                "characters": len(text),
                "words": words,
                # ~180 wpm average narrator pace.
                "estimated_seconds": round(words / 180.0 * 60.0, 1),
            },
            skill_id=self.skill_id,
        )


class JSONExtractSkill(Skill):
    skill_id = "text.json_extract"
    name = "JSON extraction"
    description = "Extract the first JSON object/array embedded in a text blob."
    skill_type = "python"
    permissions = []
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        text = str(payload.get("text") or "")
        start, end = None, None
        for i, ch in enumerate(text):
            if ch in "{[":
                start = i
                break
        if start is None:
            return SkillResult.failed(error="no JSON object or array found", skill_id=self.skill_id)
        opener = text[start]
        closer = "}" if opener == "{" else "]"
        depth = 0
        for i in range(start, len(text)):
            if text[i] == opener:
                depth += 1
            elif text[i] == closer:
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end is None:
            return SkillResult.failed(error="unbalanced JSON payload", skill_id=self.skill_id)
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            return SkillResult.failed(error=f"invalid JSON: {exc}", skill_id=self.skill_id)
        return SkillResult.ok(output={"value": parsed}, skill_id=self.skill_id)


class NoopSkill(Skill):
    """Diagnostics skill used by the Agent Monitor to test the pipeline."""

    skill_id = "system.noop"
    name = "No-op"
    description = "Accepts any payload and returns it; verifies registry health."
    skill_type = "python"
    permissions = []
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        return SkillResult.ok(output={"echo": payload}, skill_id=self.skill_id)


def register_python_skills(registry: Any) -> None:
    registry.register(LLMGenerateSkill())
    registry.register(TextStatsSkill())
    registry.register(JSONExtractSkill())
    registry.register(NoopSkill())


def validate_permission_list(permissions: list[str]) -> list[str]:
    """Validate a permission list declared by third-party skills."""
    cleaned: list[str] = []
    for item in permissions:
        item = str(item).strip().lower()
        if not item:
            continue
        if any(ch in item for ch in " \t;|&`$"):
            raise ValidationError(
                "Permission identifiers may not contain whitespace or shell metacharacters",
                details={"permission": item},
            )
        cleaned.append(item)
    return sorted(set(cleaned))
