"""Publish gold as Parquet (for Power BI / S3 + Athena), KPIs and audit tables as CSV, and a one-page HTML run report."""

import html
from pathlib import Path

import duckdb

GOLD_TABLES = ["dim_date", "dim_vehicle", "dim_plant", "dim_dealer", "dim_defect", "fact_production", "fact_sales"]  # the 5 dimensions + 2 facts, written as Parquet
KPI_VIEWS = ["v_kpi_summary", "v_kpi_production", "v_kpi_sales", "v_lead_time", "v_inventory_aging"]  # KPI views, written as CSV
AUDIT_TABLES = ["reconciliation", "gold_reconciliation", "quarantine", "schema_change", "etl_run", "watermark"]  # audit tables: CSV here, Parquet in the Glue job
ATHENA_TYPES = {"INTEGER": "int", "BIGINT": "bigint", "DOUBLE": "double", "BOOLEAN": "boolean", "DATE": "date",  # DuckDB type -> Athena type, for the DDL file
                "VARCHAR": "string", "TIMESTAMP": "timestamp"}


def _athena_type(t: str) -> str:
    return t.lower() if t.startswith("DECIMAL") else ATHENA_TYPES.get(t, "string")


def publish(con: duckdb.DuckDBPyConnection, out: Path) -> None:  # write every output file for this run
    for sub in ("gold", "kpi", "audit"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    ddl = ["-- Athena DDL for the gold Parquet files. Upload output/gold/<table>/ to s3://<bucket>/carmfg/gold/<table>/ first.",
           "CREATE DATABASE IF NOT EXISTS carmfg_gold;"]
    for t in GOLD_TABLES:
        folder = out / "gold" / t
        folder.mkdir(exist_ok=True)
        con.execute(f"COPY gold.{t} TO '{(folder / f'{t}.parquet').as_posix()}' (FORMAT parquet)")  # one Parquet file in its own folder per table
        cols = con.execute(f"DESCRIBE gold.{t}").fetchall()
        body = ",\n  ".join(f"`{c[0]}` {_athena_type(c[1])}" for c in cols)
        ddl.append(f"CREATE EXTERNAL TABLE IF NOT EXISTS carmfg_gold.{t} (\n  {body})\n"
                   f"STORED AS PARQUET LOCATION 's3://<bucket>/carmfg/gold/{t}/';")
    (out / "athena_ddl.sql").write_text("\n\n".join(ddl) + "\n", encoding="utf-8")  # CREATE EXTERNAL TABLE statements (a test checks this file)
    for v in KPI_VIEWS:
        con.execute(f"COPY (SELECT * FROM gold.{v}) TO '{(out / 'kpi' / f'{v}.csv').as_posix()}' (HEADER)")
    for t in AUDIT_TABLES:
        con.execute(f"COPY (SELECT * FROM audit.{t}) TO '{(out / 'audit' / f'{t}.csv').as_posix()}' (HEADER)")
    (out / "run_report.html").write_text(report_html(con), encoding="utf-8")  # one-page HTML summary (demo fallback)


def _table(con, title: str, sql: str) -> str:
    cur = con.execute(sql)
    head = "".join(f"<th>{html.escape(d[0])}</th>" for d in cur.description)
    rows = "".join("<tr>" + "".join(f"<td>{html.escape('' if v is None else str(v))}</td>" for v in r) + "</tr>"
                   for r in cur.fetchall())
    return f"<h2>{html.escape(title)}</h2><table><tr>{head}</tr>{rows}</table>"


def report_html(con) -> str:  # build the HTML report from the KPI and audit tables
    sections = [
        _table(con, "Headline KPIs", "SELECT * FROM gold.v_kpi_summary"),
        _table(con, "Production KPIs by plant", """SELECT p.plant_name, sum(f.units_produced) AS production_volume,
               round(100.0 * sum(f.first_pass_flag) / nullif(count(*) FILTER (WHERE f.is_inspected), 0), 2) AS fpy_pct,
               round(100.0 * sum(f.defect_count) / nullif(sum(f.units_produced), 0), 2) AS defects_per_100
               FROM gold.fact_production f JOIN gold.dim_plant p USING (plant_key)
               GROUP BY p.plant_name ORDER BY p.plant_name"""),
        _table(con, "Sales KPIs by region", """SELECT region, sum(total_vehicles_sold) AS vehicles_sold,
               sum(net_revenue_inr) AS net_revenue_inr FROM gold.v_kpi_sales GROUP BY region ORDER BY region"""),
        _table(con, "Source reconciliation (every row accounted for)",
               "SELECT * FROM audit.reconciliation ORDER BY batch_id, source, loaded_at"),
        _table(con, "Silver to gold reconciliation", "SELECT * FROM audit.gold_reconciliation ORDER BY batch_id, check_name"),
        _table(con, "Quarantined records by reason",
               "SELECT batch_id, source, reason, count(*) AS records FROM audit.quarantine GROUP BY ALL ORDER BY ALL"),
        _table(con, "Schema changes detected", "SELECT * FROM audit.schema_change"),
    ]
    style = ("body{font-family:Calibri,Arial,sans-serif;margin:24px;color:#1b2430}h1{color:#7a1f1f}"
             "table{border-collapse:collapse;margin-bottom:18px;font-size:13px}"
             "td,th{border:1px solid #c9ced6;padding:4px 8px;text-align:left}th{background:#eef1f5}")
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>ABC Motors pipeline run report</title>"
            f"<style>{style}</style></head><body><h1>ABC Motors pipeline run report</h1>{''.join(sections)}</body></html>")
