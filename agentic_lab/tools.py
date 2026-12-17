"""Deterministic shop tools shared by the agents."""

from __future__ import annotations

from langchain_core.tools import tool

from agentic_lab.catalog import ORDERS, PRODUCTS, decide_refund, money
from agentic_lab.skills_loader import read_skill_body, read_skill_resource


@tool
def get_order(order_id: str) -> str:
    """Look up one order by id, such as ORD-1001. Returns customer, item, status, and total."""
    order = ORDERS.get(order_id.upper())
    if order is None:
        return f"Order {order_id.upper()} was not found."
    return (
        f"Order {order.order_id} for {order.customer}: {order.item}, "
        f"status {order.status}, total {money(order.total_usd)} USD."
    )


@tool
def lookup_product(sku: str) -> str:
    """Look up a product by sku, such as SKU-HUB. Returns name, price, and units in stock."""
    product = PRODUCTS.get(sku.upper())
    if product is None:
        return f"Product {sku.upper()} was not found."
    return (
        f"{product.sku} {product.name}: {product.stock} in stock "
        f"at {money(product.price_usd)} USD."
    )


@tool
def quote_refund(order_id: str) -> str:
    """Quote the refund for an order id using the shop refund rules."""
    order = ORDERS.get(order_id.upper())
    if order is None:
        return f"Order {order_id.upper()} was not found."
    amount, rule = decide_refund(order)
    return (
        f"Refund for {order.order_id} is {money(amount)} USD. "
        f"Rule: {rule}"
    )


@tool
def read_skill(skill_name: str) -> str:
    """Read the full instructions for one skill. Call this before following that skill."""
    return read_skill_body(skill_name)


@tool
def read_skill_file(skill_name: str, resource_path: str) -> str:
    """Read a reference file inside a skill, such as references/refund-rules.md."""
    return read_skill_resource(skill_name, resource_path)
