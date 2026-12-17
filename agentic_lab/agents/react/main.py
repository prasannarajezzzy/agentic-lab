"""Build the ReAct agent."""

from __future__ import annotations

from typing import Any

from langchain.agents import create_agent

from agentic_lab.agents.react.prompt import REACT_PROMPT
from agentic_lab.agents.react.tool import TOOLS
from agentic_lab.model import make_model


def build_react_agent(model: Any = None, system_prompt: str | None = None):
    """Single ReAct agent: model, tools, and a tool-calling loop."""
    return create_agent(
        model=make_model("react", model),
        tools=TOOLS,
        system_prompt=system_prompt or REACT_PROMPT,
        name="react_agent",
    )
