"""ReAct, supervisor, and skill agents."""

from __future__ import annotations

from typing import Any

from agentic_lab.agents.multi import build_multi_agent
from agentic_lab.agents.react import build_react_agent
from agentic_lab.agents.run import run_agent
from agentic_lab.agents.skill import build_skill_agent

__all__ = [
    "build_agent",
    "build_multi_agent",
    "build_react_agent",
    "build_skill_agent",
    "run_agent",
]


def build_agent(kind: str, model: Any = None):
    builders = {
        "react": build_react_agent,
        "multi": build_multi_agent,
        "skill": build_skill_agent,
    }
    try:
        return builders[kind](model)
    except KeyError as exc:
        known = ", ".join(builders)
        raise ValueError(f"Unknown agent '{kind}'. Known agents: {known}.") from exc
