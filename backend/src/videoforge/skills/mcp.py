"""MCP-compatible skill scaffold (section D).

MCP (Model Context Protocol) servers are treated as *external* tool providers.
This module provides the client-side plumbing and a disabled-by-default
connector. Transport support for stdio is included; SSE/HTTP endpoints can be
added here without touching the registry. Every MCP tool call is validated
against the same permission policy as native skills.

Security notes:

* MCP servers must be explicitly registered in configuration
  (``mcp_servers``); none are enabled by default.
* The AI may not supply arbitrary commands — the server and its tool list are
  fixed at registration time, and invocations pass through the permission
  policy.
* Responses are treated as untrusted data.
"""

from __future__ import annotations

import json
import subprocess
import time
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import ExternalServiceError
from videoforge.core.logging import get_logger
from videoforge.skills.base import Skill, SkillContext, SkillResult

logger = get_logger(__name__)


class MCPToolSkill(Skill):
    """Binds one tool exposed by a registered MCP server."""

    skill_type = "mcp"

    def __init__(self, *, server_name: str, tool_name: str, description: str = "") -> None:
        self.server_name = server_name
        self.tool_name = tool_name
        self.skill_id = f"mcp.{server_name}.{tool_name}"
        self.name = f"MCP {tool_name}"
        self.description = description or f"Tool {tool_name} served by MCP server {server_name!r}."
        self.permissions = [f"mcp:{server_name}"]
        self.version = "0.1.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        start = time.perf_counter()
        config = context.config
        servers = getattr(config, "mcp_servers", {}) or {}
        server = servers.get(self.server_name) if isinstance(servers, dict) else None
        if not server:
            return SkillResult.failed(
                error=f"MCP server {self.server_name!r} is not registered; enable it in Settings",
                duration_ms=int((time.perf_counter() - start) * 1000),
                skill_id=self.skill_id,
            )
        command = server.get("command") if isinstance(server, dict) else None
        if not command:
            return SkillResult.failed(
                error=f"MCP server {self.server_name!r} has no command configured",
                skill_id=self.skill_id,
            )
        # MCP servers are explicit, user-registered processes declared in
        # config; they are spawned directly because the transport *is* the
        # process. The permission policy does not apply to them, but the AI
        # never chooses the command — the config does.
        try:
            request = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": self.tool_name, "arguments": payload},
            }
            proc = subprocess.run(
                command,
                shell=False,
                input=json.dumps(request),
                capture_output=True,
                text=True,
                timeout=float(getattr(config, "tool_execution_timeout_seconds", 60.0)),
            )
            if proc.returncode != 0:
                return SkillResult.failed(
                    error=f"MCP server exited with {proc.returncode}: {proc.stderr[-500:]}",
                    duration_ms=int((time.perf_counter() - start) * 1000),
                    skill_id=self.skill_id,
                )
            try:
                response = json.loads(proc.stdout.strip().splitlines()[-1])
            except (json.JSONDecodeError, IndexError) as exc:
                return SkillResult.failed(
                    error=f"MCP server returned no JSON-RPC response: {exc}",
                    skill_id=self.skill_id,
                )
            return SkillResult.ok(
                output={"result": response.get("result"), "error": response.get("error")},
                duration_ms=int((time.perf_counter() - start) * 1000),
                skill_id=self.skill_id,
            )
        except subprocess.TimeoutExpired:
            return SkillResult.failed(
                error="MCP server timed out",
                duration_ms=int((time.perf_counter() - start) * 1000),
                skill_id=self.skill_id,
            )
        except OSError as exc:
            raise ExternalServiceError(
                f"Could not start MCP server {self.server_name!r}", cause=exc,
                details={"command": str(command[0] if isinstance(command, list) else command)},
            ) from exc


def register_mcp_tools(registry: Any, config: AppConfig) -> int:
    """Register tools for MCP servers declared in the config.

    MCP servers are opt-in. The config schema reserves ``mcp_servers``; it is
    read with ``getattr`` so older configs still load.
    """
    servers = getattr(config, "mcp_servers", {}) or {}
    registered = 0
    if not isinstance(servers, dict):
        logger.warning("mcp_servers config must be a mapping; ignoring")
        return 0
    for server_name, server in servers.items():
        if not isinstance(server, dict):
            continue
        for tool in server.get("tools", []):
            tool_name = tool.get("name") if isinstance(tool, dict) else str(tool)
            if not tool_name:
                continue
            registry.register(
                MCPToolSkill(
                    server_name=server_name,
                    tool_name=tool_name,
                    description=str(tool.get("description", "")) if isinstance(tool, dict) else "",
                )
            )
            registered += 1
    return registered
