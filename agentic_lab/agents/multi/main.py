"""Build the supervisor agent."""

from __future__ import annotations

from typing import Any

from langchain.agents import create_agent

from agentic_lab.agents.multi.prompt import SUPERVISOR_PROMPT
from agentic_lab.agents.multi.tool import specialist_tools
from agentic_lab.model import make_model


def build_multi_agent(model: Any = None):
    """Supervisor agent whose tools are specialist agents."""
    return create_agent(
        model=make_model("supervisor", model),
        tools=specialist_tools(model),
        system_prompt=SUPERVISOR_PROMPT,
        name="supervisor",
    )
