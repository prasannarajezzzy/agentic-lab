"""Specialist agents exposed to the supervisor as tools."""

from __future__ import annotations

from typing import Any

from langchain.agents import create_agent
from langchain_core.tools import tool

from agentic_lab.agents.multi.prompt import (
    BILLING_PROMPT,
    CATALOG_PROMPT,
    ORDERS_PROMPT,
)
from agentic_lab.config import message_text
from agentic_lab.model import make_model
from agentic_lab.tools import get_order, lookup_product, quote_refund


def specialist_tools(model: Any = None):
    """Build the orders, catalog, and billing tools for one supervisor."""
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

    return [orders_specialist, catalog_specialist, billing_specialist]


def _ask(agent: Any, request: str) -> str:
    result = agent.invoke(
        {"messages": [{"role": "user", "content": request}]},
        config={"recursion_limit": 12},
    )
    return message_text(result["messages"][-1])
