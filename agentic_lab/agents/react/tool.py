"""Tools the ReAct agent may call."""

from agentic_lab.tools import get_order, lookup_product, quote_refund

TOOLS = [get_order, lookup_product, quote_refund]
