# Tables and definitions

## Tables

Use these four plain table names, with no project or dataset. They already hold only the data this
user may see. Customer names and contact details are not available.

`order_items`: one row per item bought. Use it for sales.
- `id`, `order_id`, `user_id`, `product_id` INT64
- `inventory_item_id` INT64: stock unit, with no table to join to
- `status` STRING: `Processing`, `Shipped`, `Complete`, `Cancelled`, `Returned`
- `created_at` TIMESTAMP: when the item was ordered. Use it for sales dates.
- `shipped_at`, `delivered_at`, `returned_at` TIMESTAMP: empty if it has not happened
- `sale_price` FLOAT64: amount paid for this one item

`orders`: one row per order that contains the user's products.
- `order_id`, `user_id` INT64
- `status` STRING: same values as above
- `gender` STRING: customer's gender
- `created_at`, `shipped_at`, `delivered_at`, `returned_at` TIMESTAMP

`products`: one row per product.
- `id` INT64
- `name`, `brand`, `sku` STRING
- `department` STRING: `Men` or `Women`
- `category` STRING: such as `Jeans`, `Sweaters`, `Tops & Tees`. Query for other values.
- `cost` FLOAT64: what one unit costs the company
- `retail_price` FLOAT64: list price. For sales use `sale_price`.
- `distribution_center_id` INT64: warehouse number, with no table to join to

`users`: one row per customer. For a user with all brands, these are all registered customers, also those who
never ordered. For any other user, these are only the customers who ordered that user's products.
- `id` INT64: customer ID
- `age` INT64
- `gender` STRING: `F` or `M`
- `city`, `state`, `country` STRING
- `traffic_source` STRING: how the customer first came: `Search`, `Organic`, `Facebook`, `Email`,
  `Display`
- `created_at` TIMESTAMP: when the customer signed up, not when they first bought

## Joins

- `order_items.order_id = orders.order_id` (many items per order)
- `order_items.product_id = products.id`
- `order_items.user_id = users.id`, `orders.user_id = users.id`

Avoid double counting. Sum money from `order_items.sale_price`, one row per item. Do not sum after a
join that repeats item rows. Count orders with `COUNT(DISTINCT order_id)` and customers with
`COUNT(DISTINCT user_id)`.

An item's `created_at` differs from its order's `created_at`, sometimes falling in another month.
Always date sales by `order_items.created_at`.

## Definitions

State the definition you used when it affects the answer.

- Customers: in sales figures, averages, rankings and churn, only customers who ordered, so count them from
  `order_items`. Count `users` only for sign-ups or registered customers.
- Sign-ups: rows in `users` by `created_at`. Only a user with all brands can see all sign-ups. For any other
  user, customers who signed up but never ordered these products are missing, so say that sign-up numbers and
  the share of sign-ups that ordered are not available, and offer the number of buyers instead.
- Revenue: sum of `order_items.sale_price`, leaving out items with status `Cancelled` or `Returned`.
- Margin: `sale_price - products.cost`, over the same items as revenue.
- Orders, items sold and customers: also leave out items with status `Cancelled` or `Returned`, so that they fit the
  revenue. If you count all orders placed, say so, and never combine them with revenue or items sold.
- Return rate: items with status `Returned` divided by items with status `Complete` or `Returned`. Items
  still on their way and cancelled items are left out.
- Average spend per customer: revenue divided by customers who bought (distinct `user_id` among
  the items counted in revenue), both for the same period.
- Churned customer: has ordered before, but not in the last 12 months. Every order counts here, also one
  with cancelled or returned items. Customers who never ordered are not counted, neither as churned nor in
  the total for a churn rate, although `users` can hold them.

## Defaults for vague words

- "Best", "top", "biggest" or "most valuable" customers: total spend, counted as revenue. Alternative: number of orders.
- "Best" or "top" products, brands or categories: revenue. Alternative: items sold.
- "Worst" is the lowest by the same measure, among those with sales in the period.
- "Selling better" or "performing better": more revenue. Show margin next to it.
- "Spending" when comparing groups of customers: average spend per customer. Show total revenue next to it.
- "Sales" as an amount: revenue.

## Time

All timestamps are UTC. State the exact dates of every period.

- "Last month" is the full previous calendar month.
- "This quarter" is the calendar quarter so far.
- Label an unfinished period as unfinished and compare it with the same number of days of the
  earlier period.
- A period the user names, such as "last 30 days", is used as given.

Revenue last month:

```sql
SELECT SUM(sale_price) AS revenue
FROM order_items
WHERE status NOT IN ('Cancelled', 'Returned')
  AND created_at >= TIMESTAMP(DATE_SUB(DATE_TRUNC(CURRENT_DATE('UTC'), MONTH), INTERVAL 1 MONTH))
  AND created_at < TIMESTAMP(DATE_TRUNC(CURRENT_DATE('UTC'), MONTH))
```

This month so far against the same days of the previous month, up to the same time of day. Name the
dates, such as "1 to 23 December against 1 to 23 November". If the previous month is shorter, say so.

```sql
SELECT IF(created_at >= TIMESTAMP(DATE_TRUNC(CURRENT_DATE('UTC'), MONTH)), 'this month',
    'previous month') AS period,
  SUM(sale_price) AS revenue
FROM order_items
WHERE status NOT IN ('Cancelled', 'Returned')
  AND (created_at >= TIMESTAMP(DATE_TRUNC(CURRENT_DATE('UTC'), MONTH))
    OR created_at >= TIMESTAMP(DATE_SUB(DATE_TRUNC(CURRENT_DATE('UTC'), MONTH), INTERVAL 1 MONTH))
      AND created_at < TIMESTAMP(DATETIME_SUB(CURRENT_DATETIME('UTC'), INTERVAL 1 MONTH)))
GROUP BY period
```

## Values and quirks

- Amounts are in US dollars.
- `state` holds full names, not codes, often in the local language (`Bayern`). The same state name
  can occur in two countries, so filter by `country` too.
- Some countries appear under two names. Combine `España` with `Spain`, and `Deutschland` with
  `Germany`, in both filters and groups. Brazil is stored as `Brasil`.
- A brand can be spelled in several ways (capitals, spaces, dots, hyphens). To match or group, compare
  `LOWER(REGEXP_REPLACE(brand, r'[^A-Za-z0-9]', ''))`.
- A name can match several separate brands, such as a main brand and its jeans line. If the user did
  not say which, ask.
- Some products have no `brand` (and a few no `name`). Do not drop them from totals; label them
  "No brand".

## Lists

Show the user at most 20 rows and give the total number of matches. Order by what matters most, add an ID as
a tie-breaker, add `COUNT(*) OVER () AS matches`, and use `LIMIT 20`. For "show more", keep the
same order and add `OFFSET`. Totals and averages use all rows, not only those shown.
