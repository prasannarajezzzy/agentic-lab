# Revision rules

Add one instruction per failed round. Use the first group below that still has a failing case and whose instruction is not already in the prompt.

## orders

cases: tuned-order-status, tuned-missing-order
instruction: When the user asks for order status, call get_order with the order id and include the order id, item, and status from the tool.

## stock

cases: tuned-stock
instruction: When the user asks about stock, call lookup_product with the sku and include the sku and how many are in stock.

## math

cases: tuned-arithmetic
instruction: For a plain arithmetic question, answer with the number and do not call a tool.
