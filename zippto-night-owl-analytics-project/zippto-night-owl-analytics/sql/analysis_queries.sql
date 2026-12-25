-- Zippto Night Owl | SQL answer pack
-- Import outputs/clean_delivered_all_weeks.csv as clean_delivered_all_weeks,
-- outputs/clean_delivered_since_launch.csv as delivered_since_launch,
-- outputs/store_night_cost_audit.csv as store_night_cost_audit,
-- and the raw orders.csv as orders_raw. SQLite-compatible except where noted.

-- Q1. Cleaned delivered orders across all 16 weeks
SELECT COUNT(*) AS cleaned_delivered_orders
FROM clean_delivered_all_weeks;

-- Q2. Net GMV by city since launch (refunds linked to original order_id)
SELECT city_clean AS city, ROUND(SUM(gmv)-SUM(refund_gmv),2) AS net_gmv
FROM delivered_since_launch GROUP BY city_clean ORDER BY net_gmv DESC;

-- Q3. Night share (00:00–03:59 IST)
SELECT ROUND(100.0*SUM(CASE WHEN hour BETWEEN 0 AND 3 THEN 1 ELSE 0 END)/COUNT(*),2) AS night_share_pct
FROM delivered_since_launch;

-- Q4. AOV by night/day
SELECT band, ROUND(AVG(gmv),2) AS aov
FROM delivered_since_launch GROUP BY band;

-- Q5. On-time percentage by night/day
SELECT band, ROUND(100.0*AVG(CASE WHEN delivered_minutes<=promised_minutes THEN 1.0 ELSE 0.0 END),2) AS on_time_pct
FROM delivered_since_launch GROUP BY band;

-- Q6. Fully-loaded contribution margin per order by band.
-- Fixed night store costs include ALL night-enabled store-nights, even with zero orders.
WITH fixed_cost AS (
  SELECT SUM(fixed_cost) AS night_store_cost FROM store_night_cost_audit
), band_cost AS (
  SELECT band, COUNT(*) AS orders,
         SUM(0.22*(gmv-discount)+delivery_fee) AS net_revenue,
         SUM(rider_cost) AS rider_cost,
         SUM(packaging_cost) AS packaging_cost
  FROM delivered_since_launch GROUP BY band
)
SELECT b.band,b.orders,b.net_revenue,b.rider_cost,b.packaging_cost,
       CASE WHEN b.band='Night' THEN f.night_store_cost ELSE 0 END AS night_store_cost,
       ROUND((b.net_revenue-b.rider_cost-b.packaging_cost-
         CASE WHEN b.band='Night' THEN f.night_store_cost ELSE 0 END)/b.orders,2) AS cm_per_order
FROM band_cost b CROSS JOIN fixed_cost f;

-- Q7. City with lowest night CM/order. Allocate each city's full store-night pool.
WITH night_city AS (
 SELECT city_clean AS city, COUNT(*) AS orders,
        SUM(0.22*(gmv-discount)+delivery_fee-rider_cost-packaging_cost) AS variable_cm
 FROM delivered_since_launch WHERE band='Night' GROUP BY city_clean
), fixed_city AS (
 SELECT city, SUM(fixed_cost) AS store_cost FROM store_night_cost_audit GROUP BY city
)
SELECT n.city, ROUND((n.variable_cm-f.store_cost)/n.orders,2) AS cm_per_night_order
FROM night_city n JOIN fixed_city f ON f.city=n.city
ORDER BY cm_per_night_order LIMIT 1;

-- Q8. Night repeat rate
WITH c AS (
 SELECT customer_id,COUNT(*) AS night_orders FROM delivered_since_launch
 WHERE band='Night' GROUP BY customer_id
)
SELECT ROUND(100.0*SUM(CASE WHEN night_orders>=2 THEN 1 ELSE 0 END)/COUNT(*),2) AS repeat_rate_pct
FROM c;

-- Q9. Refund rate by band
SELECT band,ROUND(100.0*SUM(refund_gmv)/SUM(gmv),2) AS refund_rate_pct
FROM delivered_since_launch GROUP BY band;

-- Q10. Duplicate raw order rows removed
SELECT COUNT(*)-COUNT(DISTINCT order_id) AS duplicate_rows_removed FROM orders_raw;

-- Q11. Raw UTC-stamped rows
SELECT COUNT(*) AS utc_stamped_rows FROM orders_raw WHERE created_at LIKE '%Z';

-- Q12. Night orders per assigned user and lift
WITH n AS (
 SELECT e.experiment_group,COUNT(o.order_id) AS night_orders
 FROM experiment_assignment e LEFT JOIN delivered_since_launch o
   ON e.customer_id=o.customer_id AND o.band='Night'
 GROUP BY e.experiment_group
), u AS (
 SELECT experiment_group,COUNT(DISTINCT customer_id) AS assigned_users
 FROM experiment_assignment GROUP BY experiment_group
)
SELECT n.experiment_group,u.assigned_users,n.night_orders,
       1.0*n.night_orders/u.assigned_users AS night_orders_per_assigned_user
FROM n JOIN u USING(experiment_group);

-- M4. Customer-level experiment outcomes (zero-order assigned users retained)
WITH user_outcomes AS (
 SELECT e.customer_id,e.experiment_group,
        COUNT(o.order_id) AS night_orders,
        CASE WHEN COUNT(o.order_id)>0 THEN 1 ELSE 0 END AS converted,
        AVG(o.gmv) AS aov,
        SUM(o.contribution_margin) AS night_contribution
 FROM experiment_assignment e LEFT JOIN delivered_since_launch o
   ON e.customer_id=o.customer_id AND o.band='Night'
 GROUP BY e.customer_id,e.experiment_group
)
SELECT experiment_group,COUNT(*) AS assigned_users,AVG(converted) AS conversion,
       AVG(night_orders) AS orders_per_assigned_user,
       AVG(night_contribution) AS cm_per_assigned_user
FROM user_outcomes GROUP BY experiment_group;


-- BONUS 1. Do customers with night orders also order during the day?
WITH customer_counts AS (
 SELECT customer_id,
        SUM(CASE WHEN band='Night' THEN 1 ELSE 0 END) AS night_orders,
        SUM(CASE WHEN band='Day' THEN 1 ELSE 0 END) AS day_orders
 FROM delivered_since_launch GROUP BY customer_id
)
SELECT CASE WHEN night_orders>0 THEN 'night_user' ELSE 'no_night_orders' END AS cohort,
       COUNT(*) AS customers,AVG(day_orders) AS day_orders_per_customer,
       100.0*AVG(CASE WHEN day_orders>0 THEN 1.0 ELSE 0.0 END) AS any_day_order_pct
FROM customer_counts GROUP BY cohort;

-- BONUS 2. Weekly night-order demand baseline (fit a trend in Python for prediction intervals)
SELECT week,COUNT(*) AS night_orders
FROM delivered_since_launch WHERE band='Night'
GROUP BY week ORDER BY week;
