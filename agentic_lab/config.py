"""Paths and environment loading. Secrets stay in the environment."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = ROOT / "skills"
PROJECT_NAME = "agentic-lab"
DATASET_NAME = "agentic-lab-support"

_LOADED = False

# Names accepted in .env, and the standard variables libraries read.
_ALIASES = {
    "langsmith_api_key": ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY"),
    "langchain_api_key": ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY"),
    "openai_api_key": ("OPENAI_API_KEY",),
    "project_name": ("LANGSMITH_PROJECT",),
    "langsmith_project": ("LANGSMITH_PROJECT",),
    "langsmith_dataset": ("LANGSMITH_DATASET",),
    "dataset_name": ("LANGSMITH_DATASET",),
    "langsmith_endpoint": ("LANGSMITH_ENDPOINT",),
    "langsmith_tracing": ("LANGSMITH_TRACING",),
    "temperature": ("AGENT_TEMPERATURE",),
    "eval_max_concurrency": ("EVAL_MAX_CONCURRENCY",),
}


def load_environment() -> bool:
    """Load the project .env file and turn tracing on when a key is available.

    Returns True when LangSmith tracing is enabled. An existing
    LANGSMITH_TRACING value is left as-is, so tests can force it off.
    """
    global _LOADED
    if not _LOADED:
        _read_env_file(ROOT / ".env")
        _LOADED = True

    _apply_model_name()
    key = os.environ.get("LANGSMITH_API_KEY") or os.environ.get("LANGCHAIN_API_KEY")
    if key:
        os.environ.setdefault("LANGSMITH_API_KEY", key)
        os.environ.setdefault("LANGCHAIN_API_KEY", key)
    os.environ.setdefault("LANGSMITH_PROJECT", PROJECT_NAME)
    os.environ.setdefault("LANGSMITH_DATASET", DATASET_NAME)
    os.environ.setdefault("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")
    os.environ.setdefault("AGENT_TEMPERATURE", "0")
    os.environ.setdefault("EVAL_MAX_CONCURRENCY", "2")
    if key and "LANGSMITH_TRACING" not in os.environ:
        os.environ["LANGSMITH_TRACING"] = "true"
    return os.environ.get("LANGSMITH_TRACING", "").lower() == "true" and bool(key)


def redact(text: str) -> str:
    """Remove API keys from a string before it is printed."""
    redacted = text
    for name in (
        "LANGSMITH_API_KEY",
        "LANGCHAIN_API_KEY",
        "OPENAI_API_KEY",
        "langsmith_api_key",
        "openai_api_key",
    ):
        secret = os.environ.get(name, "")
        if secret:
            redacted = redacted.replace(secret, "[redacted]")
    return redacted


def message_text(message: object) -> str:
    """Flatten a LangChain message, a string, or a block list to text."""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        chunks: list[str] = []
        for block in content:
            if isinstance(block, str):
                chunks.append(block)
            elif isinstance(block, dict):
                chunks.append(str(block.get("text") or block.get("content") or ""))
        return "".join(chunks)
    return str(content)


def _read_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if not key or not value:
            continue
        os.environ.setdefault(key, value)
        for dest in _ALIASES.get(key.lower(), ()):
            os.environ.setdefault(dest, value)


def _apply_model_name() -> None:
    """Turn model_name=gpt-4.1 into AGENT_MODEL=openai:gpt-4.1."""
    if os.environ.get("AGENT_MODEL", "").strip():
        return
    raw = (
        os.environ.get("model_name")
        or os.environ.get("MODEL_NAME")
        or ""
    ).strip()
    if not raw:
        return
    if ":" not in raw:
        raw = f"openai:{raw}"
    os.environ["AGENT_MODEL"] = raw
