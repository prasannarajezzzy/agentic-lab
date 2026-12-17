"""Compiled graphs for LangSmith Studio.

`langgraph dev` loads these three names from langgraph.json.
"""

from agentic_lab.agents.multi.main import build_multi_agent
from agentic_lab.agents.react.main import build_react_agent
from agentic_lab.agents.skill.main import build_skill_agent
from agentic_lab.config import load_environment

load_environment()

react_agent = build_react_agent()
multi_agent = build_multi_agent()
skill_agent = build_skill_agent()
