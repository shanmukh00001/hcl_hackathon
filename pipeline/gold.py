"""Gold: 5 conformed dimensions (SCD type 1, stable surrogate keys) + 2 facts, rebuilt from silver and MERGEd.

Facts are derived from the full silver current state on every run, then merged on their grain key:
changed rows update, new rows insert, rows gone from silver (cancelled/deleted) are removed.
A fact row whose dimension member is not known yet gets key -1 and is re-pointed automatically
on a later run once the member arrives (late-arriving dimension back-fill).
"""

import duckdb

# table, surrogate key, business key, attribute columns, source query
DIMENSIONS = [
    ("dim_vehicle", "vehicle_key", "vin", ["model_code", "model_name", "variant", "engine_type", "fuel_type", "model_year"],  # vehicle = VIN + model details from the catalog
     "SELECT v.vin, v.model_code, m.model_name, v.variant, v.engine_type, v.fuel_type, v.model_year "
     "FROM silver.vehicle v LEFT JOIN silver.model m ON m.model_code = v.model_code"),
    ("dim_plant", "plant_key", "plant_code", ["plant_name", "city", "state", "country", "capacity"],
     "SELECT plant_code, plant_name, city, state, country, capacity_per_day AS capacity FROM silver.plant"),
    ("dim_dealer", "dealer_key", "dealer_code", ["dealer_name", "region", "city", "state"],
     "SELECT dealer_code, dealer_name, region, city, state FROM silver.dealer"),
    ("dim_defect", "defect_key", "defect_code", ["defect_category", "severity", "defect_description"],
     "SELECT defect_code, defect_category, severity, defect_description FROM silver.defect_code"),
]

SPECIAL_MEMBERS = [  # (table, key, business key, first attribute, values)
    ("dim_vehicle", "vehicle_key", "vin", "model_name", [(-1, "UNKNOWN", "Unknown vehicle")]),
    ("dim_plant", "plant_key", "plant_code", "plant_name", [(-1, "UNKNOWN", "Unknown plant")]),
    ("dim_dealer", "dealer_key", "dealer_code", "dealer_name", [(-1, "UNKNOWN", "Unknown dealer")]),
    ("dim_defect", "defect_key", "defect_code", "defect_description",  # -1 = not inspected, 0 = inspected, no defect
     [(-1, "UNKNOWN", "Not inspected / unknown"), (0, "NONE", "No Defect")]),
]

# A daily after-image (silver.production_change) overrides the day-1 order; a tombstone removes it.
# Orders with no after-image carry no quality data: defect key -1, first_pass NULL, is_inspected false (Option A).
FACT_PRODUCTION = """
SELECT coalesce(c.production_order_id, o.production_order_id) AS production_order_id, coalesce(c.vin, o.vin) AS vin,  -- c = daily change (wins), o = Day 1 order
       CAST(strftime(coalesce(c.completion_date, CAST(o.actual_completion AS DATE)), '%Y%m%d') AS INTEGER) AS date_key,  -- completion date of the winning version
       coalesce(v.vehicle_key, -1) AS vehicle_key, coalesce(p.plant_key, -1) AS plant_key,  -- unknown VIN or plant -> -1
       CASE WHEN c.vin IS NULL THEN -1 ELSE coalesce(d.defect_key, -1) END AS primary_defect_key,  -- no change row -> -1 (not inspected)
       coalesce(c.units_produced, o.units_produced) AS units_produced,
       coalesce(c.actual_hours, o.actual_hours) AS actual_hours, o.standard_hours,
       coalesce(c.rework_hours, 0) AS rework_hours, coalesce(c.defect_count, 0) AS defect_count,
       c.first_pass_flag, c.vin IS NOT NULL AS is_inspected,  -- Option A: inspected only if a change row exists
       -- after-images carry a date only, so cycle time is kept only while the day-1 completion time still applies
       CASE WHEN c.vin IS NULL OR c.completion_date = CAST(o.actual_completion AS DATE)
            THEN round(date_diff('minute', o.actual_start, o.actual_completion) / 60.0, 2) END AS cycle_time_hours
FROM silver.production_order o
FULL JOIN silver.production_change c ON c.production_order_id = o.production_order_id AND c.vin = o.vin  -- orders from either side
LEFT JOIN gold.dim_vehicle v ON v.vin = coalesce(c.vin, o.vin)
LEFT JOIN gold.dim_plant p ON p.plant_code = coalesce(c.plant_code, o.plant_code)
LEFT JOIN gold.dim_defect d ON d.defect_code = c.primary_defect_code
WHERE CASE WHEN c.vin IS NOT NULL THEN NOT c.is_deleted ELSE o.status = 'COMPLETED' AND NOT o.is_deleted END"""  # drop deleted rows; Day 1-only orders must be COMPLETED

FACT_SALES = """
SELECT s.invoice_id, s.line_no, CAST(strftime(s.invoice_date, '%Y%m%d') AS INTEGER) AS date_key,  -- grain: one row per invoice line
       coalesce(v.vehicle_key, -1) AS vehicle_key, coalesce(d.dealer_key, -1) AS dealer_key,
       s.quantity AS units_sold,
       CAST(round(s.gross_amount * f.rate_to_inr, 2) AS DECIMAL(18, 2)) AS gross_amount,  -- converted to INR
       CAST(round(s.discount_amount * f.rate_to_inr, 2) AS DECIMAL(18, 2)) AS discount_amount,
       CAST(round(s.gross_amount * f.rate_to_inr, 2) - round(s.discount_amount * f.rate_to_inr, 2) AS DECIMAL(18, 2))
           AS net_sales_amount,
       s.currency AS source_currency, f.rate_to_inr AS fx_rate_to_inr
FROM silver.sales_line s
JOIN silver.fx_rate f ON f.currency = s.currency  -- every sale has a rate (Silver rejects the rest)
LEFT JOIN gold.dim_vehicle v ON v.vin = s.vin
LEFT JOIN gold.dim_dealer d ON d.dealer_code = s.dealer_code
WHERE NOT s.is_deleted"""  # deleted sales are left out, so merge_fact removes them

FACTS = [("fact_production", ("production_order_id", "vin"), FACT_PRODUCTION),
         ("fact_sales", ("invoice_id", "line_no"), FACT_SALES)]


def build_dim_date(con: duckdb.DuckDBPyConnection) -> None:  # Dim_Date from the supplied calendar
    """Dim_Date comes from the supplied calendar (validated in silver); a fact date outside it fails reconciliation."""
    con.execute("""INSERT OR REPLACE INTO gold.dim_date
        SELECT date_key, full_date, "day", "month", monthname(full_date), "quarter", "year", week, day_name,
               dayofweek(full_date) IN (0, 6)  -- weekend = Sunday (0) or Saturday (6)
        FROM silver.calendar""")


def upsert_dimension(con, table, key, bk, attrs, source_sql) -> dict:  # SCD type 1: update changed rows, add new ones with new keys
    con.execute(f"CREATE OR REPLACE TEMP TABLE dim_src AS {source_sql}")
    changed = " OR ".join(f"d.{a} IS DISTINCT FROM s.{a}" for a in attrs)
    updated = con.execute(f"UPDATE gold.{table} d SET {', '.join(f'{a} = s.{a}' for a in attrs)} "  # changed attributes overwrite (type 1)
                          f"FROM dim_src s WHERE d.{bk} = s.{bk} AND ({changed})").fetchone()[0]
    inserted = con.execute(f"""INSERT INTO gold.{table} ({key}, {bk}, {', '.join(attrs)})
        SELECT (SELECT greatest(coalesce(max({key}), 0), 0) FROM gold.{table}) + row_number() OVER (ORDER BY s.{bk}),  -- next free surrogate key, never reused
               s.{bk}, {', '.join(f's.{a}' for a in attrs)}
        FROM dim_src s WHERE s.{bk} NOT IN (SELECT {bk} FROM gold.{table})""").fetchone()[0]
    return {"inserted": inserted, "updated": updated}


def merge_fact(con, table, keys, source_sql, batch_id) -> dict:  # MERGE a fact table on its grain key
    measure_cols = [r[0] for r in con.execute(f"SELECT * FROM ({source_sql}) LIMIT 0").description]  # every column of the fact query
    row_hash = "md5(concat_ws('|', " + ", ".join(f"coalesce(CAST({c} AS VARCHAR), '~')" for c in measure_cols) + "))"
    con.execute(f"CREATE OR REPLACE TEMP TABLE fact_src AS SELECT *, {row_hash} AS _row_hash, ? AS _batch_id "
                f"FROM ({source_sql})", [batch_id])
    on = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    actions = [a for (a,) in con.execute(f"""MERGE INTO gold.{table} t USING fact_src s ON {on}
        WHEN MATCHED AND t._row_hash <> s._row_hash THEN UPDATE  -- changed row: update
        WHEN NOT MATCHED THEN INSERT BY NAME  -- new row: insert
        WHEN NOT MATCHED BY SOURCE THEN DELETE  -- row gone from Silver (deleted): remove
        RETURNING merge_action""").fetchall()]
    return {"inserted": actions.count("INSERT"), "updated": actions.count("UPDATE"), "deleted": actions.count("DELETE")}


def build(con: duckdb.DuckDBPyConnection, batch_id: str) -> dict:  # called once per batch by run.py
    build_dim_date(con)
    for table, key, bk, first_attr, members in SPECIAL_MEMBERS:
        for k, code, label in members:
            con.execute(f"INSERT OR IGNORE INTO gold.{table} ({key}, {bk}, {first_attr}) VALUES (?, ?, ?)", [k, code, label])  # Unknown (-1) and No Defect (0) members
    result = {t: upsert_dimension(con, t, k, bk, attrs, sql) for t, k, bk, attrs, sql in DIMENSIONS}  # dimensions first, so the facts can find their keys
    result.update({t: merge_fact(con, t, keys, sql, batch_id) for t, keys, sql in FACTS})  # then the two facts
    return result
