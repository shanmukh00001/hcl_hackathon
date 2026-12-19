-- ABC Motors warehouse: bronze (raw), silver (clean current state), gold (star schema), audit (run log, DQ, recon).
-- Idempotent: safe to run before every pipeline run. Engine: DuckDB (same SQL runs on Athena/Redshift with small changes).

CREATE SCHEMA IF NOT EXISTS bronze;   -- tables are created by pipeline/bronze.py from the files (all VARCHAR + audit columns)
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;
CREATE SCHEMA IF NOT EXISTS audit;

-- ---------- Standardisation helpers (used by pipeline/silver.py) ----------
CREATE OR REPLACE MACRO norm_code(x) AS nullif(upper(trim(x)), '');
CREATE OR REPLACE MACRO norm_text(x) AS nullif(trim(x), '');
CREATE OR REPLACE MACRO norm_vin(x) AS nullif(upper(replace(trim(x), ' ', '')), '');
CREATE OR REPLACE MACRO valid_vin(v) AS regexp_full_match(v, '[A-HJ-NPR-Z0-9]{17}');     -- 17 chars, no I/O/Q
CREATE OR REPLACE MACRO parse_ts(x) AS try_strptime(trim(x), ['%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%d/%m/%Y %H:%M']);
CREATE OR REPLACE MACRO parse_date(x) AS CAST(try_strptime(trim(x), ['%Y-%m-%d', '%d/%m/%Y']) AS DATE);
CREATE OR REPLACE MACRO bad_value(raw, parsed) AS (nullif(trim(raw), '') IS NOT NULL AND parsed IS NULL);

-- ---------- Silver: typed, validated, de-duplicated current state ----------
CREATE TABLE IF NOT EXISTS silver.calendar (
    date_key INTEGER PRIMARY KEY, full_date DATE NOT NULL, "day" INTEGER, "month" INTEGER, "quarter" INTEGER,
    "year" INTEGER, week INTEGER, day_name VARCHAR, _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS silver.plant (
    plant_code VARCHAR PRIMARY KEY, plant_name VARCHAR NOT NULL, city VARCHAR, state VARCHAR, country VARCHAR,
    capacity_per_day INTEGER, _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS silver.dealer (
    dealer_code VARCHAR PRIMARY KEY, dealer_name VARCHAR NOT NULL, region VARCHAR, city VARCHAR, state VARCHAR,
    _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS silver.model (
    model_code VARCHAR PRIMARY KEY, model_name VARCHAR NOT NULL, body_type VARCHAR, engine_type VARCHAR, fuel_type VARCHAR,
    _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS silver.defect_code (
    defect_code VARCHAR PRIMARY KEY, defect_category VARCHAR, severity VARCHAR, defect_description VARCHAR,
    _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS silver.fx_rate (
    currency VARCHAR PRIMARY KEY, rate_to_inr DECIMAL(12, 6) NOT NULL CHECK (rate_to_inr > 0),
    _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS silver.vehicle (
    vin VARCHAR PRIMARY KEY, model_code VARCHAR NOT NULL, variant VARCHAR, engine_type VARCHAR, fuel_type VARCHAR,
    model_year INTEGER, _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS silver.production_order (
    production_order_id VARCHAR, vin VARCHAR, plant_code VARCHAR, planned_start TIMESTAMP, actual_start TIMESTAMP,
    actual_completion TIMESTAMP, status VARCHAR, units_produced INTEGER, standard_hours DOUBLE, actual_hours DOUBLE,
    is_deleted BOOLEAN NOT NULL, change_ts TIMESTAMP NOT NULL, _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL,
    PRIMARY KEY (production_order_id, vin));
-- Daily production after-images (completion + quality). A row here overrides the day-1 order in gold;
-- is_deleted removes the order. Orders never changed here have no quality data ("not inspected").
CREATE TABLE IF NOT EXISTS silver.production_change (
    production_order_id VARCHAR, vin VARCHAR, plant_code VARCHAR, completion_date DATE, units_produced INTEGER,
    actual_hours DOUBLE, rework_hours DOUBLE, defect_count INTEGER, primary_defect_code VARCHAR, first_pass_flag INTEGER,
    is_deleted BOOLEAN NOT NULL, change_ts TIMESTAMP NOT NULL, _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL,
    PRIMARY KEY (production_order_id, vin));
-- Columns are nullable because a delete for an unseen key is stored as a tombstone with only its key.
CREATE TABLE IF NOT EXISTS silver.sales_line (
    invoice_id VARCHAR, line_no INTEGER, vin VARCHAR, dealer_code VARCHAR, invoice_date DATE,
    quantity INTEGER, currency VARCHAR, gross_amount DECIMAL(14, 2), discount_amount DECIMAL(14, 2),
    is_deleted BOOLEAN NOT NULL, change_ts TIMESTAMP NOT NULL, _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL,
    PRIMARY KEY (invoice_id, line_no));

-- ---------- Gold: 5 conformed dimensions + 2 facts ----------
-- Surrogate keys: -1 = Unknown (late-arriving member, back-filled on a later run), 0 = "No Defect" (Dim_Defect only).
-- Foreign keys are enforced by the pipeline (unknown -> -1) and by tests, not by DuckDB constraints
-- (DuckDB blocks updates to rows referenced by a FOREIGN KEY, which SCD1 dimension updates need).
CREATE TABLE IF NOT EXISTS gold.dim_date (
    date_key INTEGER PRIMARY KEY, full_date DATE NOT NULL, day INTEGER, month INTEGER, month_name VARCHAR,
    quarter INTEGER, year INTEGER, week INTEGER, day_name VARCHAR, is_weekend BOOLEAN);
CREATE TABLE IF NOT EXISTS gold.dim_vehicle (
    vehicle_key INTEGER PRIMARY KEY, vin VARCHAR NOT NULL UNIQUE, model_code VARCHAR, model_name VARCHAR,
    variant VARCHAR, engine_type VARCHAR, fuel_type VARCHAR, model_year INTEGER);
CREATE TABLE IF NOT EXISTS gold.dim_plant (
    plant_key INTEGER PRIMARY KEY, plant_code VARCHAR NOT NULL UNIQUE, plant_name VARCHAR, city VARCHAR,
    state VARCHAR, country VARCHAR, capacity INTEGER);
CREATE TABLE IF NOT EXISTS gold.dim_dealer (
    dealer_key INTEGER PRIMARY KEY, dealer_code VARCHAR NOT NULL UNIQUE, dealer_name VARCHAR, region VARCHAR,
    city VARCHAR, state VARCHAR);
CREATE TABLE IF NOT EXISTS gold.dim_defect (
    defect_key INTEGER PRIMARY KEY, defect_code VARCHAR NOT NULL UNIQUE, defect_category VARCHAR, severity VARCHAR,
    defect_description VARCHAR);

CREATE TABLE IF NOT EXISTS gold.fact_production (           -- grain: one row per production order per VIN
    production_order_id VARCHAR, vin VARCHAR, date_key INTEGER NOT NULL, vehicle_key INTEGER NOT NULL,
    plant_key INTEGER NOT NULL, primary_defect_key INTEGER NOT NULL,
    units_produced INTEGER NOT NULL CHECK (units_produced >= 0), actual_hours DOUBLE, standard_hours DOUBLE,
    rework_hours DOUBLE NOT NULL, defect_count INTEGER NOT NULL CHECK (defect_count >= 0),
    first_pass_flag INTEGER CHECK (first_pass_flag IN (0, 1)), is_inspected BOOLEAN NOT NULL, cycle_time_hours DOUBLE,
    _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL, PRIMARY KEY (production_order_id, vin));
CREATE TABLE IF NOT EXISTS gold.fact_sales (                -- grain: one row per invoice line per VIN
    invoice_id VARCHAR, line_no INTEGER, date_key INTEGER NOT NULL, vehicle_key INTEGER NOT NULL,
    dealer_key INTEGER NOT NULL, units_sold INTEGER NOT NULL CHECK (units_sold <> 0),
    gross_amount DECIMAL(18, 2) NOT NULL, discount_amount DECIMAL(18, 2) NOT NULL, net_sales_amount DECIMAL(18, 2) NOT NULL,
    source_currency VARCHAR NOT NULL, fx_rate_to_inr DECIMAL(12, 6) NOT NULL,
    _row_hash VARCHAR NOT NULL, _batch_id VARCHAR NOT NULL, PRIMARY KEY (invoice_id, line_no));

-- ---------- Audit ----------
CREATE TABLE IF NOT EXISTS audit.etl_run (
    run_id VARCHAR, batch_id VARCHAR, step VARCHAR, status VARCHAR, row_count BIGINT,
    started_at TIMESTAMP, finished_at TIMESTAMP, message VARCHAR);
CREATE TABLE IF NOT EXISTS audit.quarantine (
    batch_id VARCHAR, source VARCHAR, record_key VARCHAR, reason VARCHAR, raw_record JSON, quarantined_at TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit.reconciliation (
    batch_id VARCHAR, source VARCHAR, file_rows BIGINT, bronze_rows BIGINT, duplicates BIGINT, rejected BIGINT,
    valid BIGINT, superseded BIGINT, stale BIGINT, inserted BIGINT, updated BIGINT, deleted BIGINT, unchanged BIGINT,
    cdc_inserts BIGINT, cdc_updates BIGINT, cdc_deletes BIGINT, status VARCHAR,
    run_id VARCHAR, loaded_at TIMESTAMP, PRIMARY KEY (batch_id, source, run_id));  -- one row per run: a re-run keeps earlier counts
CREATE TABLE IF NOT EXISTS audit.gold_reconciliation (
    batch_id VARCHAR, check_name VARCHAR, expected DOUBLE, actual DOUBLE, status VARCHAR,
    PRIMARY KEY (batch_id, check_name));
CREATE TABLE IF NOT EXISTS audit.schema_change (
    batch_id VARCHAR, source VARCHAR, column_name VARCHAR, change VARCHAR, detected_at TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit.watermark (
    source VARCHAR PRIMARY KEY, last_batch_id VARCHAR, max_change_ts TIMESTAMP, updated_at TIMESTAMP);
