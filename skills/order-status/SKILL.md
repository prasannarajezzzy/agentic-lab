---
name: order-status
description: Look up an order and report its fulfillment status. Use when the user asks about an order id, shipping, tracking, or delivery status.
---

# Order status

Workflow id: ORDER-STATUS-2026

## Steps

1. Extract the order id. Order ids look like ORD-1001.
2. Call get_order with that order id.
3. Reply with the workflow id, the order id, the item, the status, and the total from the tool result.
4. If the order is missing, say it was not found. Do not invent an order.
