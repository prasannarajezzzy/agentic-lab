"""Build the skill agent."""

from __future__ import annotations

from typing import Any

from langchain.agents import create_agent

from agentic_lab.agents.skill.prompt import system_prompt
from agentic_lab.agents.skill.tool import TOOLS
from agentic_lab.model import make_model


def build_skill_agent(model: Any = None):
    """Agent that sees skill names first and loads SKILL.md only when needed."""
    return create_agent(
        model=make_model("skill", model),
        tools=TOOLS,
        system_prompt=system_prompt(),
        name="skill_agent",
    )
