"""VIDEOFORGE autonomous agents (section C)."""

from videoforge.agents.base import Agent, AgentDependencies, AgentResult, AgentTask
from videoforge.agents.orchestrator import AGENT_CLASSES, Orchestrator

__all__ = ["Agent", "AgentDependencies", "AgentResult", "AgentTask", "Orchestrator", "AGENT_CLASSES"]
