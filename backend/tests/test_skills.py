"""Tests for the skill registry, permission policy and tool executor (Milestone 3)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import NotFoundError, SkillError, ToolPermissionError, ValidationError
from videoforge.skills.base import SkillContext
from videoforge.skills.executor import ToolExecutor
from videoforge.skills.permissions import PermissionPolicy
from videoforge.skills.registry import SkillRegistry, build_registry


@pytest.fixture()
def config(tmp_path) -> AppConfig:
    cfg = AppConfig(
        environment="test",
        database_url="sqlite:///:memory:",
        data_dir=tmp_path / "data",
        temp_dir=tmp_path / "data" / "tmp",
        tool_execution_timeout_seconds=30.0,
    )
    cfg.resolved_data_dir().mkdir(parents=True, exist_ok=True)
    return cfg


class TestPermissionPolicy:
    def test_denies_shells(self, config):
        policy = PermissionPolicy()
        for binary in ("sh", "bash", "cmd", "powershell", "sudo", "curl"):
            with pytest.raises(ToolPermissionError):
                policy.check_executable(binary)

    def test_denies_unknown_binary(self, config):
        with pytest.raises(ToolPermissionError):
            PermissionPolicy().check_executable("nmap")

    def test_allows_ffmpeg(self, config):
        PermissionPolicy().check_executable("ffmpeg")  # must not raise

    def test_subprocess_disabled_policy(self, config):
        with pytest.raises(ToolPermissionError):
            PermissionPolicy(subprocess_enabled=False).check_executable("ffmpeg")


class TestToolExecutor:
    def test_refuses_empty_command(self, config):
        with pytest.raises(ToolPermissionError):
            ToolExecutor(config).run([])

    def test_runs_real_ffmpeg_version(self, config):
        from videoforge.skills.ffmpeg import resolve_binary

        ffmpeg_bin = resolve_binary(config, "ffmpeg")
        assert ffmpeg_bin, "ffmpeg (PATH or imageio-ffmpeg bundle) must be available"
        result = ToolExecutor(config).run([ffmpeg_bin, "-version"], timeout=30)
        assert result.return_code == 0
        assert "ffmpeg" in (result.stdout + result.stderr).lower()


class TestSkillRegistry:
    def test_builtin_skills_register(self, config):
        registry = build_registry(config)
        ids = {row["skill_id"] for row in registry.list()}
        assert {"llm.generate", "ffmpeg.probe", "system.noop", "text.stats"} <= ids

    def test_invoke_noop(self, config):
        registry = build_registry(config)
        result = registry.invoke("system.noop", {"hello": "world"})
        assert result.success
        assert result.output["echo"] == {"hello": "world"}

    def test_disabled_skill_rejected(self, config):
        registry = build_registry(config)
        registry.disable("system.noop")
        with pytest.raises(SkillError):
            registry.invoke("system.noop", {})

    def test_unknown_skill_rejected(self, config):
        registry = build_registry(config)
        with pytest.raises(NotFoundError):
            registry.invoke("no.such.skill", {})

    def test_llm_fails_closed_without_ollama(self, config):
        # Ollama is not running in this environment; the skill must return a
        # clear failure, never fabricated output.
        registry = build_registry(config)
        result = registry.invoke("llm.generate", {"prompt": "Say hello"})
        assert result.success is False
        assert result.error and "Ollama" in result.error

    def test_text_stats(self, config):
        registry = build_registry(config)
        result = registry.invoke("text.stats", {"text": "one two three four"})
        assert result.success and result.output["words"] == 4

    def test_audit_trail_written(self, config):
        registry = build_registry(config)
        registry.invoke("system.noop", {"a": 1}, job_id="job123")
        audit = config.resolved_data_dir() / "audit" / "skills.jsonl"
        assert audit.is_file()
        assert "skill.invoke.start" in audit.read_text()


def _make_test_video(ffmpeg_bin: str, out: Path, duration: str = "2", size: str = "320x240") -> Path:
    subprocess.run(
        [ffmpeg_bin, "-y", "-f", "lavfi", "-i", f"testsrc=duration={duration}:size={size}:rate=10",
         "-pix_fmt", "yuv420p", str(out)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=60,
    )
    return out


@pytest.mark.slow
def test_ffmpeg_probe_real_media(config, tmp_path):
    """Generate a real video with ffmpeg and probe it (no mocks)."""
    from videoforge.skills.ffmpeg import resolve_binary

    ffmpeg_bin = resolve_binary(config, "ffmpeg")
    assert ffmpeg_bin, "ffmpeg must resolve for this acceptance test"
    media = _make_test_video(ffmpeg_bin, tmp_path / "sample.mp4")

    registry = build_registry(config)
    result = registry.invoke("ffmpeg.probe", {"path": str(media)})
    assert result.success, result.error
    assert result.output["width"] == 320
    assert result.output["height"] == 240
    assert result.output["duration_seconds"] > 1.0
    assert "video" in result.output["streams"]
