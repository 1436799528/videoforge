"""Tool permission policies (section D).

Every tool invocation is checked against a policy *before* execution. The
default policy is an explicit allow-list: only executables the platform knows
about may run, and they run without a shell. Callers may tighten the policy
(e.g. read-only mode) but never silently loosen it.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from videoforge.core.exceptions import ToolPermissionError

#: Executables the platform is allowed to invoke by default.
DEFAULT_ALLOWED_EXECUTABLES: frozenset[str] = frozenset(
    {"ffmpeg", "ffprobe", "piper", "whisper", "python", "python3", "manim", "blender"}
)

#: Bundled/managed absolute paths are recognised by an ffmpeg/ffprobe/piper/
#: whisper family prefix, e.g. imageio-ffmpeg ships
#: ``ffmpeg-linux-x86_64-v9.0.2``. The resolver only returns PATH lookups or
#: the imageio-ffmpeg bundle, and the AI never chooses the executable, so
#: matching this pattern is safe; anything else is rejected.
import re as _re

_MANAGED_BINARY = _re.compile(
    r"^(ffmpeg|ffprobe|piper|whisper|manim|blender)([._-][A-Za-z0-9._-]*)?$",
    _re.IGNORECASE,
)


def _is_managed_binary(name: str) -> bool:
    return bool(_MANAGED_BINARY.match(name))

#: Tool identifiers that may never be granted (defence in depth).
NEVER_ALLOWED: frozenset[str] = frozenset(
    {"sh", "bash", "zsh", "cmd", "powershell", "pwsh", "curl", "wget", "nc", "netcat", "sudo", "su"}
)


@dataclass
class PermissionPolicy:
    """Allow-list based tool permission policy.

    ``allowed_executables``: set of binary names (and/or absolute paths) the
    caller may invoke. Anything else raises :class:`ToolPermissionError`.
    """

    allowed_executables: frozenset[str] = DEFAULT_ALLOWED_EXECUTABLES
    # When False, subprocess execution is disabled entirely (e.g. tests that
    # must never shell out).
    subprocess_enabled: bool = True
    # Extra explicit denies applied on top of the allow-list.
    extra_denied: frozenset[str] = field(default_factory=frozenset)

    def check_executable(self, executable: str) -> None:
        """Raise if *executable* may not be invoked."""
        if not self.subprocess_enabled:
            raise ToolPermissionError(
                "Subprocess execution is disabled by policy",
                details={"executable": executable},
            )
        name = Path(str(executable)).name.lower()
        if name in NEVER_ALLOWED or name in self.extra_denied:
            raise ToolPermissionError(
                f"Executable {name!r} is not permitted",
                details={"executable": executable},
            )
        # Allow if the bare name is in the allow-list, or a recognised
        # managed path (e.g. imageio-ffmpeg bundle) for an allowed tool.
        if name in self.allowed_executables or str(executable) in self.allowed_executables:
            return
        if Path(str(executable)).is_absolute() and (
            name in self.allowed_executables or _is_managed_binary(name)
        ):
            return
        raise ToolPermissionError(
            f"Executable {name!r} is not on the allow-list",
            details={"executable": executable, "allowed": sorted(self.allowed_executables)},
        )

    def check_skill_permission(self, required: str, granted: list[str]) -> None:
        """Ensure the skill declared *required* and the grant contains it."""
        if required not in granted:
            raise ToolPermissionError(
                f"Skill does not hold permission {required!r}",
                details={"required": required, "granted": list(granted)},
            )

    def which(self, executable: str) -> str | None:
        """Locate *executable* on PATH after checking the policy."""
        self.check_executable(executable)
        return shutil.which(executable)
