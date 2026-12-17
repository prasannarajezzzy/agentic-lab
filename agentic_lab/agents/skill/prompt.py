"""System prompt for the skill agent.

The prompt lists skill names and descriptions only. Bodies load through tools.
"""

from agentic_lab.skills_loader import skill_system_prompt


def system_prompt() -> str:
    """Level-1 disclosure: names and descriptions, not skill bodies."""
    return skill_system_prompt()
