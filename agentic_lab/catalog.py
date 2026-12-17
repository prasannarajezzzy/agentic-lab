"""Order and product facts used by every agent tool."""

from __future__ import annotations

import re
from dataclasses import dataclass

RULE_FINAL = "Final-sale items are not refundable."
RULE_PROCESSING = "Processing orders can be cancelled for a full refund."
RULE_WINDOW = (
    "Delivered or shipped items within 30 days of purchase receive a full refund."
)
RULE_ELECTRONICS = (
    "Delivered electronics more than 30 days after purchase receive a 50% refund."
)
RULE_OUTSIDE = "This order is outside the refund window."
POLICY_ID = "REFUND-RULES-2026"
ORDER_WORKFLOW_ID = "ORDER-STATUS-2026"


@dataclass(frozen=True)
class Order:
    order_id: str
    customer: str
    sku: str
    item: str
    status: str
    total_usd: float
    days_since_purchase: int
    category: str
    final_sale: bool


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    price_usd: float
    stock: int


ORDERS: dict[str, Order] = {
    "ORD-1001": Order(
        "ORD-1001", "Avery Chen", "SKU-MOUSE", "Wireless Mouse",
        "shipped", 29.00, 5, "electronics", False,
    ),
    "ORD-1002": Order(
        "ORD-1002", "Jordan Lee", "SKU-KEY", "Mechanical Keyboard",
        "processing", 89.00, 1, "electronics", False,
    ),
    "ORD-1003": Order(
        "ORD-1003", "Sam Patel", "SKU-HUB", "USB-C Hub",
        "delivered", 45.00, 40, "electronics", False,
    ),
}

PRODUCTS: dict[str, Product] = {
    "SKU-MOUSE": Product("SKU-MOUSE", "Wireless Mouse", 29.00, 12),
    "SKU-KEY": Product("SKU-KEY", "Mechanical Keyboard", 89.00, 3),
    "SKU-HUB": Product("SKU-HUB", "USB-C Hub", 45.00, 0),
}


def money(amount: float) -> str:
    return f"{amount:.2f}"


def find_order_id(text: str) -> str | None:
    match = re.search(r"ORD-\d+", text, re.IGNORECASE)
    return match.group(0).upper() if match else None


def find_sku(text: str) -> str | None:
    lowered = text.lower()
    if "hub" in lowered or "usb-c" in lowered or "usb c" in lowered:
        return "SKU-HUB"
    if "keyboard" in lowered:
        return "SKU-KEY"
    if "mouse" in lowered:
        return "SKU-MOUSE"
    match = re.search(r"SKU-[A-Z0-9]+", text, re.IGNORECASE)
    return match.group(0).upper() if match else None


def wants_refund(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in ("refund", "return", "money back", "cancel"))


def wants_stock(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in ("stock", "price", "available", "catalog"))


def wants_status(text: str) -> bool:
    lowered = text.lower()
    return any(
        word in lowered
        for word in ("status", "where", "tracking", "order", "shipped", "delivered")
    )


def simple_sum(text: str) -> str | None:
    match = re.fullmatch(
        r"\s*what\s+is\s+(\d+)\s*\+\s*(\d+)\s*\??\s*",
        text.strip(),
        re.IGNORECASE,
    )
    if not match:
        return None
    return str(int(match.group(1)) + int(match.group(2)))


def decide_refund(order: Order) -> tuple[float, str]:
    """Return the refund amount and the first matching policy sentence."""
    if order.final_sale:
        return 0.0, RULE_FINAL
    if order.status == "processing":
        return order.total_usd, RULE_PROCESSING
    if order.status in {"shipped", "delivered"} and order.days_since_purchase <= 30:
        return order.total_usd, RULE_WINDOW
    if order.category == "electronics" and order.days_since_purchase > 30:
        return round(order.total_usd * 0.5, 2), RULE_ELECTRONICS
    return 0.0, RULE_OUTSIDE
