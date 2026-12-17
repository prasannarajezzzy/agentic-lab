"""ReAct agent, supervisor multi-agent, and skill agent."""

from __future__ import annotations

from typing import Any

from langchain.agents import create_agent
from langchain_core.tools import tool

from agentic_lab.config import message_text
from agentic_lab.model import make_model
from agentic_lab.skills_loader import skill_system_prompt
from agentic_lab.tools import (
    get_order,
    lookup_product,
    quote_refund,
    read_skill,
    read_skill_file,
)

REACT_PROMPT = (
    "You are a shop support agent. Use tools for orders, stock, and refunds. "
    "Answer from tool results only. For a plain arithmetic question, answer "
    "directly and do not call a tool."
)

SUPERVISOR_PROMPT = (
    "You are the support supervisor. Delegate to specialist tools, then answer "
    "from their reports. Use orders_specialist for order status, "
    "catalog_specialist for stock and price, and billing_specialist for refunds. "
    "Call every specialist the question needs. Do not invent figures."
)

ORDERS_PROMPT = (
    "You look up orders. Call get_order with the order id in the request. "
    "Report only what the tool returns."
)
CATALOG_PROMPT = (
    "You look up products. Call lookup_product with the sku for the product "
    "named in the request. Mouse is SKU-MOUSE, keyboard is SKU-KEY, hub is SKU-HUB."
)
BILLING_PROMPT = (
    "You quote refunds. Call quote_refund with the order id. "
    "Report the amount and the rule the tool returns."
)


def build_react_agent(model: Any = None, system_prompt: str | None = None):
    """Single ReAct agent: model, tools, and a tool-calling loop."""
    return create_agent(
        model=make_model("react", model),
        tools=[get_order, lookup_product, quote_refund],
        system_prompt=system_prompt or REACT_PROMPT,
        name="react_agent",
    )


def build_multi_agent(model: Any = None):
    """Supervisor agent whose tools are specialist agents."""
    orders = create_agent(
        model=make_model("orders", model),
        tools=[get_order],
        system_prompt=ORDERS_PROMPT,
        name="orders_specialist",
    )
    catalog = create_agent(
        model=make_model("catalog", model),
        tools=[lookup_product],
        system_prompt=CATALOG_PROMPT,
        name="catalog_specialist",
    )
    billing = create_agent(
        model=make_model("billing", model),
        tools=[quote_refund],
        system_prompt=BILLING_PROMPT,
        name="billing_specialist",
    )

    @tool
    def orders_specialist(request: str) -> str:
        """Look up order status, customer, item, and total for a natural-language request."""
        return _ask(orders, request)

    @tool
    def catalog_specialist(request: str) -> str:
        """Look up product stock and price for a natural-language request."""
        return _ask(catalog, request)

    @tool
    def billing_specialist(request: str) -> str:
        """Quote a refund, including the amount and the policy rule that applied."""
        return _ask(billing, request)

    return create_agent(
        model=make_model("supervisor", model),
        tools=[orders_specialist, catalog_specialist, billing_specialist],
        system_prompt=SUPERVISOR_PROMPT,
        name="supervisor",
    )


def build_skill_agent(model: Any = None):
    """Agent that sees skill names first and loads SKILL.md only when needed."""
    return create_agent(
        model=make_model("skill", model),
        tools=[read_skill, read_skill_file, get_order, quote_refund],
        system_prompt=skill_system_prompt(),
        name="skill_agent",
    )


def build_agent(kind: str, model: Any = None):
    builders = {
        "react": build_react_agent,
        "multi": build_multi_agent,
        "skill": build_skill_agent,
    }
    try:
        return builders[kind](model)
    except KeyError as exc:
        known = ", ".join(builders)
        raise ValueError(f"Unknown agent '{kind}'. Known agents: {known}.") from exc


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


def _ask(agent: Any, request: str) -> str:
    result = agent.invoke(
        {"messages": [{"role": "user", "content": request}]},
        config={"recursion_limit": 12},
    )
    return message_text(result["messages"][-1])
