"""Audit: run log, source-to-silver and silver-to-gold reconciliation, data profiling."""

from pathlib import Path

import duckdb

TOLERANCE = 0.005  # money compared to the paisa


def log_step(con, run_id, batch_id, step, status, rows, started, message="") -> None:  # one row in the run log (audit.etl_run)
    con.execute("INSERT INTO audit.etl_run VALUES (?, ?, ?, ?, ?, ?, now(), ?)",
                [run_id, batch_id, step, status, rows, started, message])


def record_source(con, run_id: str, batch_id: str, source: str, file_rows: int, s: dict) -> str:
    """Every row must be accounted for: file = bronze = duplicates + rejected + valid."""
    ok = file_rows == s["bronze_rows"] == s["duplicates"] + s["rejected"] + s["valid"]  # every row must land in exactly one bucket
    status = "PASS" if ok else "FAIL"
    con.execute("INSERT INTO audit.reconciliation VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,now())",  # one row per run and source: history is kept
                [batch_id, source, file_rows, s["bronze_rows"], s["duplicates"], s["rejected"], s["valid"],
                 s["superseded"], s["stale"], s["inserted"], s["updated"], s["deleted"], s["unchanged"],
                 s["cdc_inserts"], s["cdc_updates"], s["cdc_deletes"], status, run_id])
    return status


# Rows gold must hold: every live daily after-image, plus completed day-1 orders that never got one.
EXPECTED_PRODUCTION = """
    SELECT units_produced FROM silver.production_change WHERE NOT is_deleted
    UNION ALL
    SELECT units_produced FROM silver.production_order o WHERE o.status = 'COMPLETED' AND NOT o.is_deleted
      AND NOT EXISTS (SELECT 1 FROM silver.production_change c
                      WHERE c.production_order_id = o.production_order_id AND c.vin = o.vin)"""

GOLD_CHECKS = [  # name, expected (from silver), actual (from gold), kind
    ("production_rows", f"SELECT count(*) FROM ({EXPECTED_PRODUCTION})",  # Gold production rows = rows Silver says it should hold
     "SELECT count(*) FROM gold.fact_production", "match"),
    ("production_units", f"SELECT coalesce(sum(units_produced), 0) FROM ({EXPECTED_PRODUCTION})",
     "SELECT coalesce(sum(units_produced), 0) FROM gold.fact_production", "match"),
    ("sales_rows", "SELECT count(*) FROM silver.sales_line WHERE NOT is_deleted",  # live sales lines = fact_sales rows
     "SELECT count(*) FROM gold.fact_sales", "match"),
    ("sales_net_inr",  # total money in INR must agree to the paisa
     "SELECT coalesce(sum(round(s.gross_amount * f.rate_to_inr, 2) - round(s.discount_amount * f.rate_to_inr, 2)), 0) "
     "FROM silver.sales_line s JOIN silver.fx_rate f USING (currency) WHERE NOT s.is_deleted",
     "SELECT coalesce(sum(net_sales_amount), 0) FROM gold.fact_sales", "match"),
    ("fact_keys_without_dimension_row", "SELECT 0",  # every fact key must exist in its dimension
     """SELECT (SELECT count(*) FROM gold.fact_production f WHERE f.vehicle_key NOT IN (SELECT vehicle_key FROM gold.dim_vehicle)
                  OR f.plant_key NOT IN (SELECT plant_key FROM gold.dim_plant)
                  OR f.primary_defect_key NOT IN (SELECT defect_key FROM gold.dim_defect)
                  OR f.date_key NOT IN (SELECT date_key FROM gold.dim_date))
             + (SELECT count(*) FROM gold.fact_sales f WHERE f.vehicle_key NOT IN (SELECT vehicle_key FROM gold.dim_vehicle)
                  OR f.dealer_key NOT IN (SELECT dealer_key FROM gold.dim_dealer)
                  OR f.date_key NOT IN (SELECT date_key FROM gold.dim_date))""", "match"),
    ("unknown_vehicle_keys", "SELECT 0",  # facts parked on Unknown (-1): a warning, not a failure
     "SELECT (SELECT count(*) FROM gold.fact_production WHERE vehicle_key = -1) "
     "+ (SELECT count(*) FROM gold.fact_sales WHERE vehicle_key = -1)", "warn"),
    ("unknown_dealer_keys", "SELECT 0", "SELECT count(*) FROM gold.fact_sales WHERE dealer_key = -1", "warn"),
    ("sales_before_production", "SELECT 0", "SELECT count(*) FROM gold.v_lead_time WHERE lead_time_days < 0", "warn"),  # a car sold before it was built: a warning
]


def reconcile_gold(con, batch_id: str) -> list[tuple]:  # run every check; a FAIL stops the batch (see run.py)
    out = []
    for name, expected_sql, actual_sql, kind in GOLD_CHECKS:
        expected = float(con.execute(expected_sql).fetchone()[0])
        actual = float(con.execute(actual_sql).fetchone()[0])
        same = abs(expected - actual) < TOLERANCE  # equal within TOLERANCE (half a paisa)
        status = "PASS" if same else ("WARN" if kind == "warn" else "FAIL")  # warn-type checks never fail the batch
        con.execute("INSERT OR REPLACE INTO audit.gold_reconciliation VALUES (?, ?, ?, ?, ?)",
                    [batch_id, name, expected, actual, status])
        out.append((name, expected, actual, status))
    # per-currency monetary reconciliation, by invoice currency
    for currency, expected, actual in con.execute("""
            SELECT s.currency,
                   sum(round(s.gross_amount * f.rate_to_inr, 2) - round(s.discount_amount * f.rate_to_inr, 2)),
                   (SELECT coalesce(sum(net_sales_amount), 0) FROM gold.fact_sales g WHERE g.source_currency = s.currency)
            FROM silver.sales_line s JOIN silver.fx_rate f USING (currency)
            WHERE NOT s.is_deleted GROUP BY s.currency""").fetchall():
        status = "PASS" if abs(float(expected) - float(actual)) < TOLERANCE else "FAIL"
        con.execute("INSERT OR REPLACE INTO audit.gold_reconciliation VALUES (?, ?, ?, ?, ?)",
                    [batch_id, f"sales_net_inr[{currency}]", float(expected), float(actual), status])
        out.append((f"sales_net_inr[{currency}]", float(expected), float(actual), status))
    return out


def profile(con: duckdb.DuckDBPyConnection, sources: list[str], batch_id: str, out_dir: Path) -> Path:  # per-column stats of the raw batch, saved as CSV
    """Column profile of the raw batch (nulls, distinct values, min/max) for every source file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    parts = [f"SELECT '{s}' AS source, column_name, count, null_percentage, approx_unique, min, max "
             f"FROM (SUMMARIZE SELECT * EXCLUDE (_raw_hash, _row_num, _batch_id, _source_file, _ingest_ts) "
             f"FROM bronze.{s} WHERE _batch_id = '{batch_id}')" for s in sources]
    path = out_dir / f"profile_{batch_id}.csv"
    con.execute(f"COPY ({' UNION ALL '.join(parts)}) TO '{path.as_posix()}' (HEADER)")
    return path
