# Data dictionary

Orders placed from 1 January 2015 to 31 January 2018. Practice data, not from a real company.

## orders (one row per order)
- order_id: the order number
- customer_id: links to customers
- order_date: when the order was placed
- ship_date: order_date plus days_actual
- shipping_mode: 'First Class', 'Second Class', 'Same Day' or 'Standard Class'
- days_promised: delivery days the customer was promised
- days_actual: delivery days it really took
- order_status: for example 'COMPLETE', 'PENDING', 'CANCELED', 'SUSPECTED_FRAUD'
- market: 'LATAM', 'Europe', 'Pacific Asia', 'USCA' or 'Africa'
- region: smaller area inside a market, for example 'Western Europe'
- is_cancelled: true for cancelled orders and suspected fraud
- is_late: true when the order took longer than promised and was not cancelled

## order_items (one row per product in an order)
- order_item_id: the line number
- order_id: links to orders
- product_id: links to products
- quantity: how many were bought
- discount: money taken off the line
- line_total: sales value of the line after the discount
- profit: profit on the line, which can be negative

## products (one row per product)
- product_id, product_name, category, department, list_price

## customers (one row per customer)
- customer_id
- segment: 'Consumer', 'Corporate' or 'Home Office'
- city, state, country: where the customer lives, not where the order went

## Rules
- "Shipped" means NOT is_cancelled. Late rates use shipped orders only.
- Late rate = 100.0 * late orders / shipped orders.
- To count orders, count rows in orders. Joining order_items repeats an order once for
  each product, so use count(DISTINCT order_id) after that join.
- Sales value = sum(line_total). Leave out cancelled orders unless asked for all orders.
- The data does not say which currency is used.
