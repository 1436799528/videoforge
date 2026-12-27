"""Dependency manager (spec section 3).

Detects, verifies and (with explicit user approval) installs the free tools
VIDEOFORGE can use. Everything is local-first and open-source/free. No large
downloads happen without ``allow_large`` approval, and nothing is ever
installed automatically behind the user's back.

Checks execute real verification commands via argv lists (no shell). Status
is persisted to ``<data_dir>/dependency_state.json`` so the UI can show the
last known state without re-probing everything on every page load.
"""

from __future__ import annotations

import glob
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from videoforge.core.config import AppConfig
from videoforge.core.logging import get_logger

logger = get_logger(__name__)

# Minimum Node version HyperFrames declares (engines: node >= 22.19.0).
HYPERFRAMES_MIN_NODE = (22, 19, 0)
CHECK_TIMEOUT_SECONDS = 45.0
HYPERFRAMES_VERSION_PIN = "0.10.75"

PIP_PINS = {
    "static-ffmpeg": "static-ffmpeg==2.8.2",
    "edge-tts": "edge-tts>=7",
    "faster-whisper": "faster-whisper>=1.0",
    "imageio-ffmpeg": "imageio-ffmpeg>=0.5",
}


class InstallNotApproved(RuntimeError):
    """Raised when an install is requested without explicit approval."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _run(argv: list[str], *, timeout: float = CHECK_TIMEOUT_SECONDS,
         env: dict[str, str] | None = None) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout,
            env={**__import__("os").environ, **(env or {})},
        )
        out = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode, out
    except FileNotFoundError:
        return 127, f"command not found: {argv[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {int(timeout)}s: {' '.join(argv)}"


def _first_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def _version_tuple(text: str) -> tuple[int, ...] | None:
    import re

    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text)
    if not match:
        return None
    return tuple(int(p) for p in match.groups() if p is not None)


def _node_env(config: AppConfig) -> dict[str, str]:
    """PATH with the configured portable Node's ``bin`` dir first.

    HyperFrames re-spawns ``node`` by name internally, so the *bin* directory
    (not the install root) must lead PATH.
    """
    node = _find_in_dir(config, "node")
    if node:
        bin_dir = str(Path(node).parent)
        current = __import__("os").environ.get("PATH", "")
        return {"PATH": f"{bin_dir}:{current}"}
    return {}


def _find_in_dir(config: AppConfig, name: str) -> str | None:
    if not config.hyperframes_node_dir:
        return None
    base = Path(config.hyperframes_node_dir).expanduser()
    for candidate in (base / "bin" / name, base / name):
        if candidate.exists():
            return str(candidate)
    return None


def _node_bin(config: AppConfig) -> str:
    return _find_in_dir(config, "node") or config.node_bin


def _npx_bin(config: AppConfig) -> str:
    return _find_in_dir(config, "npx") or config.npx_bin


def _hyperframes_cache(config: AppConfig) -> Path:
    if config.hyperframes_cache_dir:
        return Path(config.hyperframes_cache_dir).expanduser()
    return Path.home() / ".cache" / "hyperframes"


# --- individual checks ---------------------------------------------------------

def _check_ffmpeg(config: AppConfig) -> dict[str, Any]:
    rc, out = _run(["ffmpeg", "-version"])
    if rc == 0:
        return {"status": "available", "version": _first_line(out).split()[2] if len(_first_line(out).split()) > 2 else _first_line(out)}
    return {"status": "missing", "detail": _first_line(out)}


def _check_ffprobe(config: AppConfig) -> dict[str, Any]:
    rc, out = _run(["ffprobe", "-version"])
    if rc == 0:
        return {"status": "available", "version": _first_line(out).split()[2] if len(_first_line(out).split()) > 2 else _first_line(out)}
    return {"status": "missing", "detail": "ffprobe not on PATH (static-ffmpeg pip package can provide it)"}


def _check_node(config: AppConfig) -> dict[str, Any]:
    rc, out = _run([_node_bin(config), "--version"], env=_node_env(config))
    if rc != 0:
        return {"status": "missing", "detail": _first_line(out)}
    parsed = _version_tuple(out)
    if parsed is None:
        return {"status": "error", "detail": f"unparsable version: {out.strip()}"}
    if parsed < HYPERFRAMES_MIN_NODE:
        return {"status": "outdated", "version": out.strip(),
                "detail": f"Node >= {'.'.join(map(str, HYPERFRAMES_MIN_NODE))} required by HyperFrames"}
    return {"status": "available", "version": out.strip()}


def _check_npm_npx(config: AppConfig) -> dict[str, Any]:
    rc1, v1 = _run([_npx_bin(config), "--version"], env=_node_env(config))
    rc2, v2 = _run([config.npm_bin, "--version"], env=_node_env(config))
    if rc1 == 0 or rc2 == 0:
        return {"status": "available", "version": f"npx {v1.strip()} / npm {v2.strip()}"}
    return {"status": "missing", "detail": "npm/npx not found (ships with Node.js)"}


def _check_hyperframes(config: AppConfig) -> dict[str, Any]:
    node = _check_node(config)
    if node["status"] != "available":
        return {"status": "blocked",
                "detail": f"requires Node >= {'.'.join(map(str, HYPERFRAMES_MIN_NODE))} (found: {node.get('version') or node.get('detail')})"}
    rc, out = _run(
        [_npx_bin(config), "--yes", f"hyperframes@{HYPERFRAMES_VERSION_PIN}", "--version"],
        timeout=120.0, env=_node_env(config),
    )
    if rc == 0 and out.strip():
        version = next((l.strip() for l in out.splitlines() if "hyperframes" in l.lower()), out.splitlines()[0].strip())
        return {"status": "available", "version": version[:80]}
    return {"status": "missing",
            "detail": "not cached by npx; run the web-profile install, or: npx hyperframes@0.10.75 --version"}


def _check_chrome(config: AppConfig) -> dict[str, Any]:
    # 1) HyperFrames-managed chrome-headless-shell under the private cache dir.
    cache = _hyperframes_cache(config)
    for pattern in ("chrome/**/chrome-headless-shell*", "chrome/**/chrome*"):
        hits = [p for p in glob.glob(str(cache / pattern), recursive=True)]
        for hit in hits:
            if Path(hit).is_file():
                return {"status": "available", "version": hit, "detail": "hyperframes browser ensure"}
    # 2) System Chromium/Chrome as a fallback.
    for binary in ("google-chrome", "chromium", "chromium-browser"):
        path = shutil.which(binary)
        if path:
            rc, out = _run([path, "--version"], timeout=10.0)
            return {"status": "available", "version": _first_line(out) or path}
    return {"status": "missing",
            "detail": f"no Chrome found under {cache}; install via HyperFrames web profile (needs allow_large)"}


def _check_python_package(name: str) -> dict[str, Any]:
    try:
        version = importlib.metadata.version(name)
        return {"status": "available", "version": version}
    except importlib.metadata.PackageNotFoundError:
        return {"status": "missing", "detail": f"pip package {name!r} not installed"}


def _check_piper(config: AppConfig) -> dict[str, Any]:
    path = shutil.which("piper")
    if path:
        return {"status": "available", "version": f"wrapper at {path}"}
    try:
        return {"status": "available", "version": f"python -m piper_tts {importlib.metadata.version('piper-tts')}"}
    except importlib.metadata.PackageNotFoundError:
        return {"status": "missing", "detail": "piper not on PATH and piper-tts not importable"}


def _check_manim(config: AppConfig) -> dict[str, Any]:
    manim = shutil.which(config.manim_bin) or config.manim_bin
    rc, out = _run([manim, "--version"], timeout=30.0)
    if rc == 0:
        return {"status": "available", "version": _first_line(out)}
    return {"status": "missing", "detail": _first_line(out) or "manim not runnable"}


def _check_blender(config: AppConfig) -> dict[str, Any]:
    import os

    blender = config.blender_bin
    if not os.path.isabs(blender) and shutil.which(blender):
        blender = shutil.which(blender)  # type: ignore[assignment]
    if os.path.isabs(blender) and Path(blender).exists():
        target = blender
    else:
        target = shutil.which(blender)
    if not target:
        return {"status": "missing", "detail": f"blender not found (VIDEOFORGE_BLENDER_BIN={config.blender_bin})"}
    rc, out = _run([target, "-b", "--version"], timeout=30.0)
    if rc == 0:
        return {"status": "available", "version": _first_line(out)}
    return {"status": "error", "detail": _first_line(out)}


def _check_ollama(config: AppConfig) -> dict[str, Any]:
    import httpx

    try:
        response = httpx.get(f"{config.ollama_base_url.rstrip('/')}/api/tags", timeout=3.0)
        response.raise_for_status()
        models = [m.get("name") for m in response.json().get("models", [])]
        return {"status": "available", "version": f"{len(models)} model(s)", "models": models}
    except Exception as exc:
        return {"status": "missing", "detail": f"Ollama unreachable at {config.ollama_base_url}: {exc.__class__.__name__}"}


# --- tool catalogue -------------------------------------------------------------

@dataclass(frozen=True)
class ToolSpec:
    name: str
    purpose: str
    profile: str          # core | media | ai | web
    check: Callable[[AppConfig], dict[str, Any]]
    install: Callable[[AppConfig], dict[str, Any]] | None
    uninstall: Callable[[AppConfig], dict[str, Any]] | None
    large: bool = False   # downloads > ~100 MB or heavyweight runtimes
    docs: str = ""


def _pip_install(*packages: str) -> Callable[[AppConfig], dict[str, Any]]:
    def runner(config: AppConfig) -> dict[str, Any]:
        argv = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *packages]
        rc, out = _run(argv, timeout=900.0)
        return {"ok": rc == 0, "output_tail": out[-800:], "command": "python -m pip install " + " ".join(packages)}

    return runner


def _pip_uninstall(*packages: str) -> Callable[[AppConfig], dict[str, Any]]:
    def runner(config: AppConfig) -> dict[str, Any]:
        argv = [sys.executable, "-m", "pip", "uninstall", "-y", *packages]
        rc, out = _run(argv, timeout=300.0)
        return {"ok": rc == 0, "output_tail": out[-800:], "command": "python -m pip uninstall " + " ".join(packages)}

    return runner


def _hyperframes_install(config: AppConfig) -> dict[str, Any]:
    env = _node_env(config)
    argv = [_npx_bin(config), "--yes", f"hyperframes@{HYPERFRAMES_VERSION_PIN}", "--version"]
    rc, out = _run(argv, timeout=300.0, env=env)
    return {"ok": rc == 0, "output_tail": out[-800:],
            "command": f"npx --yes hyperframes@{HYPERFRAMES_VERSION_PIN} --version"}


def _chrome_install(config: AppConfig) -> dict[str, Any]:
    env = {**_node_env(config),
           "HYPERFRAMES_CACHE_DIR": str(_hyperframes_cache(config))}
    argv = [_npx_bin(config), "--yes", f"hyperframes@{HYPERFRAMES_VERSION_PIN}", "browser", "ensure"]
    rc, out = _run(argv, timeout=900.0, env=env)
    return {"ok": rc == 0, "output_tail": out[-800:],
            "command": "hyperframes browser ensure (downloads chrome-headless-shell ~160 MB)"}


TOOLS: dict[str, ToolSpec] = {
    "ffmpeg": ToolSpec("ffmpeg", "Video assembly, encoding, conversion", "core",
                       _check_ffmpeg, _pip_install("imageio-ffmpeg"), _pip_uninstall("imageio-ffmpeg"),
                       large=False, docs="https://ffmpeg.org/"),
    "ffprobe": ToolSpec("ffprobe", "Media probe/metadata", "core",
                        _check_ffprobe, _pip_install("static-ffmpeg"), _pip_uninstall("static-ffmpeg"),
                        large=False, docs="https://ffmpeg.org/ffprobe.html"),
    "node": ToolSpec("node", "Node.js runtime (HyperFrames needs >= 22.19)", "web",
                     _check_node, None, None,
                     large=True, docs="https://nodejs.org/ (install Node 22 LTS manually)"),
    "npm-npx": ToolSpec("npm-npx", "npm/npx package runner (bundled with Node)", "web",
                        _check_npm_npx, None, None, docs="https://www.npmjs.com/"),
    "hyperframes": ToolSpec("hyperframes", "HTML → MP4 motion graphics engine", "web",
                            _check_hyperframes, _hyperframes_install, None,
                            large=False, docs="https://github.com/heygen-com/hyperframes"),
    "chrome": ToolSpec("chrome", "Headless browser used by HyperFrames renders", "web",
                       _check_chrome, _chrome_install, None,
                       large=True, docs="hyperframes browser ensure (~160 MB download)"),
    "faster-whisper": ToolSpec("faster-whisper", "Speech → text transcription (CPU int8)", "ai",
                               lambda c: _check_python_package("faster-whisper"),
                               _pip_install("faster-whisper>=1.0"),
                               _pip_uninstall("faster-whisper"),
                               large=True, docs="https://github.com/SYSTRAN/faster-whisper"),
    "edge-tts": ToolSpec("edge-tts", "Neural TTS via Edge voices (open-source client)", "ai",
                         lambda c: _check_python_package("edge-tts"),
                         _pip_install("edge-tts>=7"), _pip_uninstall("edge-tts"),
                         docs="https://github.com/rany2/edge-tts"),
    "piper": ToolSpec("piper", "Offline neural TTS (ONNX, CPU)", "ai",
                      _check_piper, None, None,
                      large=False, docs="https://github.com/OHF-Voice/piper1-gpl"),
    "manim": ToolSpec("manim", "Engineering/math animation (Python)", "media",
                      _check_manim, None, None,
                      large=True, docs="https://www.manim.community/"),
    "blender": ToolSpec("blender", "3D modelling & rendering (headless)", "media",
                        _check_blender, None, None,
                        large=True, docs="https://www.blender.org/"),
    "ollama": ToolSpec("ollama", "Local LLM runtime (optional AI inference)", "ai",
                       _check_ollama, None, None,
                       large=True, docs="https://ollama.com/"),
}

PROFILES: dict[str, list[str]] = {
    "core": ["ffmpeg", "ffprobe"],
    "media": ["ffmpeg", "ffprobe", "manim", "blender", "piper"],
    "ai": ["faster-whisper", "edge-tts", "piper", "ollama"],
    "web": ["node", "npm-npx", "hyperframes", "chrome"],
    "full": list(TOOLS),
}


# --- public API ------------------------------------------------------------------

def state_path(config: AppConfig) -> Path:
    return config.resolved_data_dir() / "dependency_state.json"


def load_state(config: AppConfig) -> dict[str, Any]:
    path = state_path(config)
    if not path.is_file():
        return {"checked_at": None, "tools": {}, "stale": True}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {"checked_at": None, "tools": {}, "stale": True}
    checked = state.get("checked_at")
    stale = True
    if checked:
        try:
            age = time.time() - datetime.fromisoformat(checked).timestamp()
            stale = age > 3600
        except ValueError:
            stale = True
    state["stale"] = stale
    return state


def save_state(config: AppConfig, tools: dict[str, Any]) -> dict[str, Any]:
    state = {"checked_at": _now(), "tools": tools}
    path = state_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return {**state, "stale": False}


def check_tools(config: AppConfig, names: list[str] | None = None) -> dict[str, Any]:
    """Run real verification commands. Returns fresh state (also persisted)."""
    names = names or list(TOOLS)
    unknown = [n for n in names if n not in TOOLS]
    results: dict[str, Any] = {}
    for name in names:
        spec = TOOLS.get(name)
        if spec is None:
            continue
        started = time.perf_counter()
        try:
            outcome = spec.check(config)
        except Exception as exc:  # a broken check is data, not an outage
            outcome = {"status": "error", "detail": f"{exc.__class__.__name__}: {exc}"}
        outcome["checked_at"] = _now()
        outcome["duration_ms"] = int((time.perf_counter() - started) * 1000)
        outcome["profile"] = spec.profile
        outcome["purpose"] = spec.purpose
        outcome["large"] = spec.large
        outcome["installable"] = spec.install is not None
        outcome["docs"] = spec.docs
        results[name] = outcome
    state = load_state(config)
    merged = dict(state.get("tools", {}))
    merged.update(results)
    fresh = save_state(config, merged)
    if unknown:
        fresh["unknown_tools"] = unknown
    return fresh


def install_tools(config: AppConfig, names: list[str], *, approved: bool,
                  allow_large: bool = False) -> dict[str, Any]:
    """Install ONLY explicitly approved tools. Never called implicitly."""
    if not approved:
        raise InstallNotApproved(
            "installs require approved=true in the request body (see /api/dependencies/install)"
        )
    report: dict[str, Any] = {}
    for name in names:
        spec = TOOLS.get(name)
        if spec is None:
            report[name] = {"ok": False, "error": f"unknown tool {name!r}"}
            continue
        if spec.large and not allow_large:
            report[name] = {"ok": False,
                            "error": f"{name!r} is a large download (~>100 MB); re-run with allow_large=true"}
            continue
        if spec.install is None:
            report[name] = {"ok": False, "error": f"{name!r} has no automated installer; see {spec.docs}"}
            continue
        started = time.perf_counter()
        try:
            outcome = spec.install(config)
        except Exception as exc:
            outcome = {"ok": False, "output_tail": f"{exc.__class__.__name__}: {exc}"}
        outcome["duration_ms"] = int((time.perf_counter() - started) * 1000)
        report[name] = outcome
        logger.info("dependency install attempted", tool=name, ok=bool(outcome.get("ok")))
    # Re-check after install so the UI reflects reality.
    fresh = check_tools(config, list(names))
    return {"install_report": report, "tools": fresh.get("tools", {})}


def uninstall_tools(config: AppConfig, names: list[str], *, approved: bool) -> dict[str, Any]:
    if not approved:
        raise InstallNotApproved(
            "uninstalls require approved=true in the request body (see /api/dependencies/uninstall)"
        )
    report: dict[str, Any] = {}
    for name in names:
        spec = TOOLS.get(name)
        if spec is None:
            report[name] = {"ok": False, "error": f"unknown tool {name!r}"}
            continue
        if spec.uninstall is None:
            report[name] = {"ok": False,
                            "error": f"{name!r} is not uninstalled automatically; remove it manually ({spec.docs})"}
            continue
        try:
            report[name] = spec.uninstall(config)
        except Exception as exc:
            report[name] = {"ok": False, "output_tail": f"{exc.__class__.__name__}: {exc}"}
    fresh = check_tools(config, list(names))
    return {"uninstall_report": report, "tools": fresh.get("tools", {})}


def hyperframes_command(config: AppConfig, *args: str, timeout: float = 600.0) -> tuple[int, str]:
    """Run `npx hyperframes <args>` with the configured Node dir and cache.

    This is the sanctioned way to invoke HyperFrames from VIDEOFORGE — argv
    list, no shell, Node >= 22.19 enforced by callers (checks happen first).
    """
    tmproot = Path(os.environ.get("VIDEOFORGE_TMPDIR")
                   or (config.resolved_data_dir() / "tmp"))
    tmproot.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        **_node_env(config),
        "TMPDIR": str(tmproot),
        "HYPERFRAMES_CACHE_DIR": str(_hyperframes_cache(config)),
        "HYPERFRAMES_EXTRACT_CACHE_DIR": str(_hyperframes_cache(config) / "extract"),
    }
    argv = [_npx_bin(config), "--yes", f"hyperframes@{HYPERFRAMES_VERSION_PIN}", *args]
    return _run(argv, timeout=timeout, env=env)
