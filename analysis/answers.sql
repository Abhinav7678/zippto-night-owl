-- Run from the repository root with DuckDB.
CREATE OR REPLACE VIEW orders AS
SELECT * FROM read_parquet('data/processed/orders_analysis.parquet');

CREATE OR REPLACE VIEW assignments AS
SELECT * FROM read_parquet('data/processed/experiment_assignment.parquet');

CREATE OR REPLACE VIEW store_nights AS
SELECT * FROM read_parquet('data/processed/store_night_ledger.parquet');

CREATE OR REPLACE VIEW quality_audit AS
SELECT * FROM read_csv_auto('data/processed/quality_audit.csv');

-- Q1: Delivered orders after cleaning, all 16 weeks.
SELECT COUNT(*) AS delivered_orders
FROM orders;

-- Q2: Net GMV by city since launch, ranked.
SELECT
    city,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM orders
WHERE since_launch
GROUP BY city
ORDER BY city_rank;

-- Q3: Share of post-launch orders that are night orders.
SELECT
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 2) AS night_share_pct
FROM orders
WHERE since_launch;

-- Q4: Gross AOV for night and day orders since launch.
SELECT hour_band, ROUND(AVG(gmv), 2) AS average_order_value
FROM orders
WHERE since_launch
GROUP BY hour_band
ORDER BY hour_band;

-- Q5: On-time percentage for night and day orders since launch.
SELECT
    hour_band,
    ROUND(100.0 * AVG(CASE WHEN on_time THEN 1 ELSE 0 END), 2) AS on_time_pct
FROM orders
WHERE since_launch
GROUP BY hour_band
ORDER BY hour_band;

-- Q6: Contribution margin per order, including the complete store-night ledger.
WITH order_economics AS (
    SELECT
        hour_band,
        COUNT(*) AS orders,
        SUM(variable_cm) AS variable_cm
    FROM orders
    WHERE since_launch
    GROUP BY hour_band
),
fixed_cost AS (
    SELECT SUM(store_cost) AS night_store_cost
    FROM store_nights
)
SELECT
    o.hour_band,
    ROUND(
        (
            o.variable_cm
            - CASE WHEN o.hour_band = 'Night' THEN f.night_store_cost ELSE 0 END
        ) / o.orders,
        2
    ) AS contribution_margin_per_order
FROM order_economics o
CROSS JOIN fixed_cost f
ORDER BY o.hour_band;

-- Q7: City with the most negative contribution margin per night order.
WITH night_orders AS (
    SELECT city, COUNT(*) AS orders, SUM(variable_cm) AS variable_cm
    FROM orders
    WHERE since_launch AND is_night
    GROUP BY city
),
city_store_cost AS (
    SELECT city, SUM(store_cost) AS store_cost
    FROM store_nights
    GROUP BY city
)
SELECT
    n.city,
    ROUND((n.variable_cm - c.store_cost) / n.orders, 2) AS margin_per_night_order
FROM night_orders n
JOIN city_store_cost c USING (city)
ORDER BY margin_per_night_order
LIMIT 1;

-- Q8: Night repeat rate among customers with at least one night order.
WITH night_customers AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM orders
    WHERE since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2)
        AS repeat_rate_pct
FROM night_customers;

-- Q9: Refunded GMV as a percentage of gross GMV.
SELECT
    hour_band,
    ROUND(-100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
FROM orders
WHERE since_launch
GROUP BY hour_band
ORDER BY hour_band;

-- Q10: Duplicate order rows removed.
SELECT rows_affected AS duplicate_rows_removed
FROM quality_audit
WHERE issue = 'Duplicate order rows';

-- Q11: Raw rows timestamped in UTC.
SELECT rows_affected AS raw_utc_rows
FROM quality_audit
WHERE issue = 'UTC timestamps';

-- Q12: Night orders per assigned user and percentage lift.
WITH group_orders AS (
    SELECT
        experiment_group,
        COUNT(*) AS night_orders
    FROM orders
    WHERE since_launch AND is_night
    GROUP BY experiment_group
),
group_users AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM assignments
    GROUP BY experiment_group
),
rates AS (
    SELECT
        u.experiment_group,
        COALESCE(o.night_orders, 0) AS night_orders,
        u.assigned_users,
        1.0 * COALESCE(o.night_orders, 0) / u.assigned_users AS orders_per_assigned_user
    FROM group_users u
    LEFT JOIN group_orders o USING (experiment_group)
)
SELECT
    experiment_group,
    night_orders,
    assigned_users,
    ROUND(orders_per_assigned_user, 4) AS orders_per_assigned_user,
    CASE
        WHEN experiment_group = 'free_delivery' THEN ROUND(
            100.0 * (
                orders_per_assigned_user
                / NULLIF(MAX(CASE WHEN experiment_group = 'control'
                    THEN orders_per_assigned_user END) OVER (), 0)
                - 1
            ),
            2
        )
    END AS lift_vs_control_pct
FROM rates
ORDER BY experiment_group;
