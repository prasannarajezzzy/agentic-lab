"""Offline chat model that drives the ReAct loop without a provider key.

Set AGENT_MODEL (for example openai:gpt-4o-mini) to use a live model instead.
The scripted model is a stand-in for the model node: it chooses the next tool,
then the real LangGraph loop executes that tool and calls the model again.
"""

from __future__ import annotations

import os
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from agentic_lab.catalog import (
    find_order_id,
    find_sku,
    simple_sum,
    wants_refund,
    wants_status,
    wants_stock,
)
from agentic_lab.config import message_text

Call = dict[str, Any]


class ScriptedChatModel(BaseChatModel):
    """Chooses the next tool call from the latest user message and prior calls."""

    kind: str
    model_name: str = "scripted-support"
    bound_tool_names: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted-support"

    def bind_tools(self, tools: list[Any], **kwargs: Any) -> ScriptedChatModel:
        names = [getattr(tool, "name", None) or tool.__name__ for tool in tools]
        return self.model_copy(update={"bound_tool_names": names})

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        del stop, run_manager, kwargs
        message = self._decide(messages)
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _decide(self, messages: list[BaseMessage]) -> AIMessage:
        question = _last_human(messages)
        done = _completed_calls(messages)
        system = _system_text(messages)
        for call in plan(self.kind, question, system=system):
            if call["name"] not in self.bound_tool_names:
                continue
            if _already_called(done, call):
                continue
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": call["name"],
                        "args": call["args"],
                        "id": f"call_{len(done)}",
                        "type": "tool_call",
                    }
                ],
            )
        if self.kind == "tuned":
            return AIMessage(content=_tuned_answer(question, messages, system))
        return AIMessage(content=_final_answer(question, messages))


def make_model(kind: str, override: Any = None) -> Any:
    """Return the shared live model, or a scripted model for this agent role."""
    if override is not None:
        return override
    if os.environ.get("AGENTIC_LAB_OFFLINE") == "1":
        return ScriptedChatModel(kind=kind)
    from agentic_lab.config import load_environment

    load_environment()
    configured = os.environ.get("AGENT_MODEL", "").strip()
    if configured:
        from langchain.chat_models import init_chat_model

        return init_chat_model(configured, temperature=_temperature())
    return ScriptedChatModel(kind=kind)


def _temperature() -> float:
    raw = os.environ.get("AGENT_TEMPERATURE", "0").strip() or "0"
    try:
        return float(raw)
    except ValueError:
        return 0.0


def plan(kind: str, question: str, system: str = "") -> list[Call]:
    """Tool sequence for one role. Domain tools carry concrete arguments."""
    if kind == "react":
        return _react_plan(question)
    if kind == "supervisor":
        return _supervisor_plan(question)
    if kind == "orders":
        return _single("get_order", "order_id", find_order_id(question))
    if kind == "catalog":
        return _single("lookup_product", "sku", find_sku(question))
    if kind == "billing":
        return _single("quote_refund", "order_id", find_order_id(question))
    if kind == "skill":
        return _skill_plan(question)
    if kind == "tuned":
        return _tuned_plan(question, system)
    return []


def _tuned_plan(question: str, system: str) -> list[Call]:
    """Follow only the instructions the langsmith-loop skill has written into the prompt."""
    prompt = system.lower()
    calls: list[Call] = []
    order_id = find_order_id(question)
    sku = find_sku(question)
    if (
        "call get_order" in prompt
        and order_id
        and wants_status(question)
        and not wants_refund(question)
    ):
        calls.append({"name": "get_order", "args": {"order_id": order_id}})
    if "call lookup_product" in prompt and wants_stock(question) and sku:
        calls.append({"name": "lookup_product", "args": {"sku": sku}})
    return calls


def _react_plan(question: str) -> list[Call]:
    calls: list[Call] = []
    order_id = find_order_id(question)
    sku = find_sku(question)
    if wants_refund(question) and order_id:
        calls.append({"name": "quote_refund", "args": {"order_id": order_id}})
    elif order_id and wants_status(question):
        calls.append({"name": "get_order", "args": {"order_id": order_id}})
    if wants_stock(question) and sku:
        calls.append({"name": "lookup_product", "args": {"sku": sku}})
    return calls


def _supervisor_plan(question: str) -> list[Call]:
    calls: list[Call] = []
    if find_order_id(question) and (wants_status(question) or wants_refund(question)):
        calls.append({"name": "orders_specialist", "args": {"request": question}})
    if wants_stock(question):
        calls.append({"name": "catalog_specialist", "args": {"request": question}})
    if wants_refund(question):
        calls.append({"name": "billing_specialist", "args": {"request": question}})
    return calls


def _skill_plan(question: str) -> list[Call]:
    order_id = find_order_id(question)
    if wants_refund(question) and order_id:
        return [
            {"name": "read_skill", "args": {"skill_name": "refund-policy"}},
            {
                "name": "read_skill_file",
                "args": {
                    "skill_name": "refund-policy",
                    "resource_path": "references/refund-rules.md",
                },
            },
            {"name": "quote_refund", "args": {"order_id": order_id}},
        ]
    if order_id and wants_status(question):
        return [
            {"name": "read_skill", "args": {"skill_name": "order-status"}},
            {"name": "get_order", "args": {"order_id": order_id}},
        ]
    return []


def _single(tool_name: str, arg_name: str, value: str | None) -> list[Call]:
    if value is None:
        return []
    return [{"name": tool_name, "args": {arg_name: value}}]


def _system_text(messages: list[BaseMessage]) -> str:
    return "\n".join(
        message_text(message)
        for message in messages
        if getattr(message, "type", "") == "system"
    )


def _tuned_answer(question: str, messages: list[BaseMessage], system: str) -> str:
    """Answer from tool results, or from arithmetic once that instruction exists."""
    parts = [
        message_text(message).strip()
        for message in messages
        if getattr(message, "type", "") == "tool" and message_text(message).strip()
    ]
    if parts:
        brief = _brief_lines(parts)
        return "\n".join(brief or parts)
    if "do not call a tool" in system.lower():
        math = simple_sum(question)
        if math is not None:
            return math
    return "I do not know."


def _last_human(messages: list[BaseMessage]) -> str:
    for message in reversed(messages):
        if getattr(message, "type", "") == "human":
            return message_text(message)
    return ""


def _completed_calls(messages: list[BaseMessage]) -> list[Call]:
    calls: list[Call] = []
    for message in messages:
        if getattr(message, "type", "") != "ai":
            continue
        for call in getattr(message, "tool_calls", None) or []:
            calls.append({"name": call["name"], "args": dict(call.get("args") or {})})
    return calls


def _already_called(done: list[Call], planned: Call) -> bool:
    for call in done:
        if call["name"] != planned["name"]:
            continue
        if all(call["args"].get(key) == value for key, value in planned["args"].items()):
            return True
    return False


def _final_answer(question: str, messages: list[BaseMessage]) -> str:
    parts = [
        message_text(message).strip()
        for message in messages
        if getattr(message, "type", "") == "tool" and message_text(message).strip()
    ]
    if parts:
        brief = _brief_lines(parts)
        return "\n".join(brief or parts)
    math = simple_sum(question)
    if math is not None:
        return math
    return "Ask me about an order, product stock, or a refund."


def _brief_lines(parts: list[str]) -> list[str]:
    """Keep facts from tool output and drop skill headings and step lists."""
    kept: list[str] = []
    for part in parts:
        for raw in part.splitlines():
            line = raw.strip()
            if not line or line.startswith(("#", "-", "1.", "2.", "3.", "4.", "Apply")):
                continue
            kept.append(line)
    return kept
