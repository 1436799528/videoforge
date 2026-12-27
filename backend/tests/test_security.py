"""Tests for secure file handling and command building (section J)."""

from __future__ import annotations

from videoforge.core import security
from videoforge.core.exceptions import ValidationError


class TestSecurePath:
    def test_within_base_ok(self, tmp_path):
        inside = tmp_path / "sub" / "file.txt"
        resolved = security.secure_path(tmp_path, "sub/file.txt")
        assert resolved == inside.resolve()

    def test_traversal_rejected(self, tmp_path):
        try:
            security.secure_path(tmp_path, "../outside.txt")
            assert False, "expected ValidationError"
        except ValidationError:
            pass

    def test_absolute_outside_rejected(self, tmp_path):
        try:
            security.secure_path(tmp_path, "/etc/passwd")
            assert False, "expected ValidationError"
        except ValidationError:
            pass

    def test_is_within(self, tmp_path):
        assert security.is_within(tmp_path, "a/b.txt") is True
        assert security.is_within(tmp_path, "../c.txt") is False


class TestCommandBuilding:
    def test_build_command_returns_list(self):
        cmd = security.build_command(["ffmpeg", "-i", "in.mp4", "out.mp4"])
        assert cmd == ["ffmpeg", "-i", "in.mp4", "out.mp4"]

    def test_shell_metacharacters_pass_through(self):
        cmd = security.build_command(["echo", "$(whoami)"])
        assert cmd[1] == "$(whoami)"  # never evaluated; no shell involved

    def test_quote_command_for_logging(self):
        quoted = security.quote_command(["ffmpeg", "-i", "my file.mp4"])
        assert "ffmpeg" in quoted and "-i" in quoted


class TestSecretMasking:
    def test_mask_secret(self):
        masked = security.mask_secret("supersecretvalue", visible=4)
        assert masked.startswith("supe")
        assert "supersecretvalue" not in masked

    def test_mask_short_secret(self):
        assert security.mask_secret("abc", visible=4) == "***"

    def test_redact_marks_sensitive_keys(self):
        out = security.redact("password is hunter2")
        assert "password" in out and "=***" in out


class TestExtensions:
    def test_allowed_extension(self):
        assert security.validate_file_extension("in.MP4", allowed=[".mp4"]) is True

    def test_disallowed_extension(self):
        assert security.validate_file_extension("evil.exe", allowed=[".mp4"]) is False
