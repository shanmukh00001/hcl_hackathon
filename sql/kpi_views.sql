-- KPI views on the gold star schema. Formulas follow the brief exactly; comments note the stated assumptions.

-- Manufacturing efficiency and quality, by day x plant x model
CREATE OR REPLACE VIEW gold.v_kpi_production AS
SELECT d.full_date, d.year, d.month, p.plant_code, p.plant_name, v.model_code, v.model_name,
       sum(f.units_produced)                                                     AS production_volume,
       round(sum(f.actual_hours) / nullif(sum(f.units_produced), 0), 2)          AS avg_manufacturing_hours,
       round(100.0 * sum(f.first_pass_flag) / nullif(count(*) FILTER (WHERE f.is_inspected), 0), 2)  -- first-pass cars / inspected orders
                                                                                 AS first_pass_yield_pct,
       -- quality rates use inspected units only: orders without quality data are unknown, not defect-free
       round(100.0 * sum(f.defect_count) / nullif(sum(f.units_produced) FILTER (WHERE f.is_inspected), 0), 2)
                                                                                 AS defects_per_100_vehicles,
       round(sum(f.rework_hours) / nullif(sum(f.units_produced) FILTER (WHERE f.is_inspected), 0), 2)
                                                                                 AS rework_hours_per_vehicle,
       round(avg(f.cycle_time_hours), 2)                                         AS avg_cycle_time_hours
FROM gold.fact_production f
JOIN gold.dim_date d ON d.date_key = f.date_key
JOIN gold.dim_plant p ON p.plant_key = f.plant_key
JOIN gold.dim_vehicle v ON v.vehicle_key = f.vehicle_key
WHERE f.units_produced > 0            -- "excluding zero-unit records"
GROUP BY ALL;

-- Sales and distribution, by month x model x dealer x region (amounts in INR, the reporting currency)
CREATE OR REPLACE VIEW gold.v_kpi_sales AS
SELECT d.year, d.month, v.model_code, v.model_name, dl.dealer_code, dl.dealer_name, dl.region,
       sum(f.units_sold)                                                        AS total_vehicles_sold,
       sum(f.net_sales_amount)                                                  AS net_revenue_inr,
       round(sum(f.net_sales_amount) FILTER (WHERE f.units_sold > 0)  -- returns (negative sales) left out of ASP
             / nullif(sum(f.units_sold) FILTER (WHERE f.units_sold > 0), 0), 2) AS avg_selling_price_inr,
       round(100.0 * sum(f.discount_amount) / nullif(sum(f.gross_amount), 0), 2) AS discount_rate_pct,
       round(100.0 * sum(f.net_sales_amount) / nullif(sum(f.gross_amount), 0), 2) AS sales_realization_pct
FROM gold.fact_sales f
JOIN gold.dim_date d ON d.date_key = f.date_key
JOIN gold.dim_vehicle v ON v.vehicle_key = f.vehicle_key
JOIN gold.dim_dealer dl ON dl.dealer_key = f.dealer_key
GROUP BY ALL;

-- Production-to-sale lead time: first positive sale per VIN only, so returned/resold VINs are not double counted
CREATE OR REPLACE VIEW gold.v_lead_time AS
WITH first_sale AS (
    SELECT f.vehicle_key, min(d.full_date) AS first_invoice_date
    FROM gold.fact_sales f JOIN gold.dim_date d ON d.date_key = f.date_key
    WHERE f.units_sold > 0 AND f.vehicle_key <> -1  -- positive sales of known cars only
    GROUP BY f.vehicle_key)
SELECT v.vin, v.model_name, pd.full_date AS completion_date, s.first_invoice_date,
       date_diff('day', pd.full_date, s.first_invoice_date) AS lead_time_days  -- days from completion to first invoice
FROM first_sale s
JOIN gold.fact_production p ON p.vehicle_key = s.vehicle_key
JOIN gold.dim_date pd ON pd.date_key = p.date_key
JOIN gold.dim_vehicle v ON v.vehicle_key = s.vehicle_key;

-- Inventory ageing proxy: completed vehicles whose net units sold is <= 0, aged to the latest data date
CREATE OR REPLACE VIEW gold.v_inventory_aging AS
WITH net_sold AS (SELECT vehicle_key, sum(units_sold) AS units FROM gold.fact_sales GROUP BY vehicle_key),
     as_of AS (SELECT max(d.full_date) AS as_of_date FROM gold.fact_production f JOIN gold.dim_date d USING (date_key))  -- latest completion date = today for this data
SELECT v.vin, v.model_name, pl.plant_code, d.full_date AS completion_date, a.as_of_date,
       date_diff('day', d.full_date, a.as_of_date) AS days_in_stock
FROM gold.fact_production f
JOIN gold.dim_vehicle v ON v.vehicle_key = f.vehicle_key
JOIN gold.dim_plant pl ON pl.plant_key = f.plant_key
JOIN gold.dim_date d ON d.date_key = f.date_key
CROSS JOIN as_of a
LEFT JOIN net_sold n ON n.vehicle_key = f.vehicle_key
WHERE coalesce(n.units, 0) <= 0;  -- built but not sold (or sale deleted)

-- One-row headline KPIs for the dashboard cards
CREATE OR REPLACE VIEW gold.v_kpi_summary AS
SELECT (SELECT sum(units_produced) FROM gold.fact_production)                                  AS production_volume,
       (SELECT round(sum(actual_hours) / nullif(sum(units_produced), 0), 2)
          FROM gold.fact_production WHERE units_produced > 0)                                   AS avg_manufacturing_hours,
       (SELECT round(100.0 * sum(first_pass_flag) / nullif(count(*) FILTER (WHERE is_inspected), 0), 2)
          FROM gold.fact_production)                                                            AS first_pass_yield_pct,
       (SELECT round(100.0 * sum(defect_count) / nullif(sum(units_produced) FILTER (WHERE is_inspected), 0), 2)
          FROM gold.fact_production)                                                            AS defects_per_100_vehicles,
       (SELECT round(sum(rework_hours) / nullif(sum(units_produced) FILTER (WHERE is_inspected), 0), 2) FROM gold.fact_production)
                                                                                                AS rework_hours_per_vehicle,
       (SELECT sum(units_sold) FROM gold.fact_sales)                                            AS total_vehicles_sold,
       (SELECT sum(net_sales_amount) FROM gold.fact_sales)                                      AS net_revenue_inr,
       (SELECT round(sum(net_sales_amount) FILTER (WHERE units_sold > 0)
               / nullif(sum(units_sold) FILTER (WHERE units_sold > 0), 0), 2) FROM gold.fact_sales)
                                                                                                AS avg_selling_price_inr,
       (SELECT round(100.0 * sum(discount_amount) / nullif(sum(gross_amount), 0), 2) FROM gold.fact_sales)
                                                                                                AS discount_rate_pct,
       (SELECT round(avg(lead_time_days), 1) FROM gold.v_lead_time)                             AS avg_lead_time_days,
       (SELECT count(*) FROM gold.v_inventory_aging)                                            AS vehicles_in_stock,
       (SELECT count(*) FILTER (WHERE is_inspected) FROM gold.fact_production)                  AS inspected_orders;
