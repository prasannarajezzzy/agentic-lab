"""Tools the skill agent may call."""

from agentic_lab.tools import get_order, quote_refund, read_skill, read_skill_file

TOOLS = [read_skill, read_skill_file, get_order, quote_refund]
