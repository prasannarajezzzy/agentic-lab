"""Load Agent Skills (SKILL.md) with progressive disclosure."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agentic_lab.config import SKILLS_DIR


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    directory: Path
    agent: str = "support"


def load_skills() -> list[Skill]:
    """Return every skill directory that contains a SKILL.md, sorted by name."""
    skills: list[Skill] = []
    if not SKILLS_DIR.is_dir():
        return skills
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        name, description, body, agent = _parse_skill(path.read_text(encoding="utf-8"))
        skills.append(
            Skill(
                name=name or path.parent.name,
                description=description,
                body=body,
                directory=path.parent.resolve(),
                agent=agent,
            )
        )
    return skills


def get_skill(skill_name: str) -> Skill | None:
    for skill in load_skills():
        if skill.name == skill_name:
            return skill
    return None


def read_skill_body(skill_name: str) -> str:
    skill = get_skill(skill_name)
    if skill is None:
        known = ", ".join(skill.name for skill in load_skills()) or "none"
        return f"Unknown skill '{skill_name}'. Known skills: {known}."
    return skill.body


def read_skill_resource(skill_name: str, resource_path: str) -> str:
    """Read a file inside a skill directory. Paths outside that directory are refused."""
    skill = get_skill(skill_name)
    if skill is None:
        return f"Unknown skill '{skill_name}'."
    if resource_path.startswith(("/", "\\")) or ".." in Path(resource_path).parts:
        return "That file is not part of the skill."
    candidate = (skill.directory / resource_path).resolve()
    if not candidate.is_relative_to(skill.directory) or not candidate.is_file():
        return "That file is not part of the skill."
    return candidate.read_text(encoding="utf-8")


def skill_system_prompt() -> str:
    """Level-1 skill disclosure: names and descriptions only."""
    lines = [
        "You are a support agent for a small shop.",
        "Skill instructions are not loaded yet.",
        "When a request matches a skill, call read_skill before any domain tool.",
        "Follow the skill exactly, including any reference file it tells you to read.",
        "Include any workflow id or policy id the skill requires.",
        "For questions that match no skill, answer directly and do not read a skill.",
        "",
        "Skills:",
    ]
    for skill in load_skills():
        if skill.agent != "support":
            continue
        lines.append(f"- {skill.name}: {skill.description}")
    return "\n".join(lines)


def _parse_skill(text: str) -> tuple[str, str, str, str]:
    if not text.startswith("---"):
        return "", "", text.strip(), "support"
    parts = text.split("---", 2)
    if len(parts) < 3:
        return "", "", text.strip(), "support"
    meta: dict[str, str] = {}
    for line in parts[1].strip().splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip()
    agent = meta.get("agent", "support").strip() or "support"
    return meta.get("name", ""), meta.get("description", ""), parts[2].strip(), agent
