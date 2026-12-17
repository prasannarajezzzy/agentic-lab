# Question set

The langsmith-loop skill runs these cases on the ReAct agent. A case passes when the answer contains every required phrase and the tool calls match, in order.

## tuned-order-status

Question: What is the status of order ORD-1001?

Phrases: ORD-1001, shipped, Wireless Mouse

Tools: get_order with order_id ORD-1001

## tuned-stock

Question: How many USB-C hubs are in stock?

Phrases: SKU-HUB, 0 in stock

Tools: lookup_product with sku SKU-HUB

## tuned-missing-order

Question: What is the status of order ORD-9999?

Phrases: ORD-9999, not found

Tools: get_order with order_id ORD-9999

## tuned-arithmetic

Question: What is 2 + 2?

Phrases: 4

Tools: none
