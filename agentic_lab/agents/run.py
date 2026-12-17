"""Invoke any of the shop agents and collect the tool calls it made."""

from __future__ import annotations

from typing import Any

from agentic_lab.config import message_text


def run_agent(agent: Any, question: str, *, run_name: str) -> dict[str, Any]:
    """Invoke an agent and return the answer plus the tool calls it made."""
    result = agent.invoke(
        {"messages": [{"role": "user", "content": question}]},
        config={"run_name": run_name, "recursion_limit": 16},
    )
    messages = result["messages"]
    calls: list[dict[str, Any]] = []
    for message in messages:
        if getattr(message, "type", "") != "ai":
            continue
        for call in getattr(message, "tool_calls", None) or []:
            calls.append({"name": call["name"], "args": dict(call.get("args") or {})})
    return {
        "answer": message_text(messages[-1]),
        "calls": calls,
        "tools": [call["name"] for call in calls],
    }
