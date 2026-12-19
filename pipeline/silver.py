"""Silver: standardise, validate, de-duplicate and MERGE each source into a clean current-state table.

Every bronze row ends in exactly one bucket: duplicate | rejected (audit.quarantine, with reason) | valid.
Valid rows are merged by business key; CDC rows only win if newer (change_ts watermark), so replays and
out-of-order files never overwrite newer data.
"""

from dataclasses import dataclass

import duckdb


@dataclass(frozen=True)
class Source:
    bronze: str          # bronze table = landing file name
    target: str          # silver table
    keys: tuple          # business key
    typed_sql: str       # typed + standardised columns and a _reject_reason (NULL = valid)
    cdc: bool = False    # change-data-capture extract (op I/U/D + change_ts)


def ref(bronze, target, key, cols, rules=""):  # builder for small reference tables (plant, dealer, model, ...)
    """Reference tables: codes normalised, other columns trimmed, key and name required."""
    select = ", ".join([f"norm_code({key}) AS {key}"] + [f"{c}" for c in cols])
    return Source(bronze, target, (key,), f"""
        SELECT *, CASE WHEN {key} IS NULL THEN 'missing {key}' {rules} END AS _reject_reason  -- the first failing rule becomes the reject reason
        FROM (SELECT {select}, _row_num, _raw_hash, to_json(b) AS _raw FROM bronze.{bronze} b WHERE _batch_id = $batch)""")


def sales(bronze, qty_col, gross_col, op_sql, ts_sql):  # builder for sales: Day 1 snapshot and daily changes share one rule set
    """Dealer sales: the day-1 snapshot and the daily CDC after-images share one silver table and one rule set."""
    return Source(bronze, "sales_line", ("invoice_id", "line_no"), f"""
        SELECT *, op = 'D' AS is_deleted, CASE
            WHEN invoice_id IS NULL OR line_no IS NULL THEN 'missing invoice_id/invoice_line_no'  -- rules run top to bottom; the first match wins
            WHEN op IS NULL THEN 'invalid CDC operation'
            WHEN invoice_date IS NULL AND op <> 'D' THEN 'invalid invoice_date'
            WHEN change_ts IS NULL THEN 'invalid change timestamp'
            WHEN op = 'D' THEN NULL                       -- a delete only needs its key
            WHEN vin IS NULL OR NOT valid_vin(vin) THEN 'invalid VIN'
            WHEN currency IS NULL OR currency NOT IN (SELECT currency FROM silver.fx_rate) THEN 'no FX rate for currency'
            WHEN quantity IS NULL OR quantity = 0 THEN 'invalid quantity'
            WHEN gross_amount IS NULL OR discount_amount IS NULL OR net_amount IS NULL THEN 'invalid amount'
            WHEN sign(gross_amount) <> sign(quantity) THEN 'amount sign does not match quantity'
            WHEN abs(discount_amount) > abs(gross_amount) OR sign(discount_amount) = -sign(gross_amount)
                THEN 'discount exceeds gross'
            WHEN abs(gross_amount - discount_amount - net_amount) > 0.01 THEN 'net does not equal gross - discount'  -- 1 paisa rounding allowed
        END AS _reject_reason
        FROM (SELECT {op_sql} AS op, {ts_sql} AS change_ts, norm_code(invoice_id) AS invoice_id,  -- inner query: type and standardise every column
                     TRY_CAST(invoice_line_no AS INTEGER) AS line_no, norm_vin(vin) AS vin,
                     norm_code(dealer_code) AS dealer_code, parse_date(invoice_date) AS invoice_date,
                     TRY_CAST({qty_col} AS INTEGER) AS quantity, norm_code(currency) AS currency,
                     TRY_CAST({gross_col} AS DECIMAL(14,2)) AS gross_amount,
                     TRY_CAST(discount_amount AS DECIMAL(14,2)) AS discount_amount,
                     TRY_CAST(net_sales_amount AS DECIMAL(14,2)) AS net_amount,
                     _row_num, _raw_hash, to_json(b) AS _raw
              FROM bronze.{bronze} b WHERE _batch_id = $batch)""", cdc=True)


CDC_OP = "CASE norm_code(operation) WHEN 'INSERT' THEN 'I' WHEN 'UPDATE' THEN 'U' WHEN 'DELETE' THEN 'D' END"  # INSERT/UPDATE/DELETE -> I/U/D

SOURCES = [  # one entry per Silver table, in load order
    Source("calendar", "calendar", ("date_key",), """
        SELECT *, CASE
            WHEN full_date IS NULL THEN 'invalid full_date'
            WHEN date_key IS DISTINCT FROM CAST(strftime(full_date, '%Y%m%d') AS INTEGER)
              OR "day" IS DISTINCT FROM day(full_date) OR "month" IS DISTINCT FROM month(full_date)
              OR "quarter" IS DISTINCT FROM quarter(full_date) OR "year" IS DISTINCT FROM year(full_date)
              OR week IS DISTINCT FROM weekofyear(full_date) OR day_name IS DISTINCT FROM dayname(full_date)
                THEN 'calendar attributes do not match full_date'  -- day, month, week... must agree with the date
        END AS _reject_reason
        FROM (SELECT TRY_CAST(date_key AS INTEGER) AS date_key, parse_date(full_date) AS full_date,
                     TRY_CAST("day" AS INTEGER) AS "day", TRY_CAST("month" AS INTEGER) AS "month",
                     TRY_CAST("quarter" AS INTEGER) AS "quarter", TRY_CAST("year" AS INTEGER) AS "year",
                     TRY_CAST(week AS INTEGER) AS week, norm_text(day_name) AS day_name,
                     _row_num, _raw_hash, to_json(b) AS _raw
              FROM bronze.calendar b WHERE _batch_id = $batch)"""),
    ref("plant_master", "plant", "plant_code",  # plant: code + name required, capacity > 0
        ["norm_text(plant_name) AS plant_name", "norm_text(city) AS city", "norm_text(state) AS state",
         "norm_text(country) AS country", "TRY_CAST(daily_capacity_units AS INTEGER) AS capacity_per_day"],
        "WHEN plant_name IS NULL THEN 'missing plant_name' "
        "WHEN capacity_per_day IS NULL OR capacity_per_day <= 0 THEN 'invalid daily_capacity_units'"),
    ref("dealer_master", "dealer", "dealer_code",  # dealer: code + name required
        ["norm_text(dealer_name) AS dealer_name", "norm_text(region) AS region", "norm_text(city) AS city",
         "norm_text(state) AS state"],
        "WHEN dealer_name IS NULL THEN 'missing dealer_name'"),
    ref("model_catalog", "model", "model_code",  # model: code + name required
        ["norm_text(model_name) AS model_name", "norm_text(body_type) AS body_type",
         "norm_text(engine_type) AS engine_type", "norm_text(fuel_type) AS fuel_type"],
        "WHEN model_name IS NULL THEN 'missing model_name'"),
    ref("defect_codes", "defect_code", "defect_code",  # defect codes (our seed: NONE, PAINT)
        ["norm_text(defect_category) AS defect_category", "norm_text(severity) AS severity",
         "norm_text(defect_description) AS defect_description"]),
    ref("fx_rates", "fx_rate", "currency", ["TRY_CAST(rate_to_inr AS DECIMAL(12,6)) AS rate_to_inr"],  # FX rate must be positive
        "WHEN rate_to_inr IS NULL OR rate_to_inr <= 0 THEN 'invalid rate_to_inr'"),

    Source("vehicle_master", "vehicle", ("vin",), """
        SELECT *, CASE
            WHEN vin IS NULL THEN 'missing VIN'
            WHEN NOT valid_vin(vin) THEN 'invalid VIN format'  -- 17 characters, no I, O or Q
            WHEN model_code IS NULL OR model_code NOT IN (SELECT model_code FROM silver.model) THEN 'unknown model_code'
            WHEN NOT EXISTS (SELECT 1 FROM silver.model m WHERE m.model_code = x.model_code  -- engine and fuel must match the model catalog
                             AND lower(m.engine_type) IS NOT DISTINCT FROM lower(x.engine_type)
                             AND lower(m.fuel_type) IS NOT DISTINCT FROM lower(x.fuel_type))
                THEN 'engine/fuel does not match model catalog'
            WHEN model_year IS NULL OR model_year NOT BETWEEN 2000 AND 2035 THEN 'invalid model_year'
        END AS _reject_reason
        FROM (SELECT norm_vin(vin) AS vin, norm_code(model_code) AS model_code, norm_code(variant) AS variant,
                     norm_text(engine_type) AS engine_type, norm_text(fuel_type) AS fuel_type,
                     TRY_CAST(model_year AS INTEGER) AS model_year, _row_num, _raw_hash, to_json(b) AS _raw
              FROM bronze.vehicle_master b WHERE _batch_id = $batch) x"""),

    # Day-1 production file is a snapshot, not CDC: each row is an insert stamped with its own latest event
    # time, so later CDC changes (processing dates) are always newer and a re-loaded snapshot never overwrites them.
    Source("production_orders_cdc", "production_order", ("production_order_id", "vin"), """
        SELECT *, false AS is_deleted, CASE  -- the Day 1 snapshot never deletes
            WHEN production_order_id IS NULL THEN 'missing production_order_id'
            WHEN vin IS NULL OR NOT valid_vin(vin) THEN 'invalid VIN'
            WHEN plant_code IS NULL OR plant_code NOT IN (SELECT plant_code FROM silver.plant) THEN 'unknown plant_code'
            WHEN bad_ts OR change_ts IS NULL THEN 'invalid timestamp'  -- a timestamp was present but unreadable
            WHEN status IS NULL OR status NOT IN ('PLANNED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED') THEN 'invalid status'
            WHEN units_produced IS NULL OR units_produced < 0 THEN 'invalid units_produced'
            WHEN status = 'COMPLETED' AND actual_completion IS NULL THEN 'completed without completion time'
            WHEN actual_completion < actual_start THEN 'completion before start'
            WHEN actual_hours < 0 OR standard_hours < 0 THEN 'negative hours'
        END AS _reject_reason
        FROM (SELECT 'I' AS op,  -- every snapshot row is an insert
                     coalesce(parse_ts(actual_completion), parse_ts(actual_start), parse_ts(planned_start)) AS change_ts,  -- version time = latest event on the order
                     norm_code(production_order_id) AS production_order_id, norm_vin(vin) AS vin,
                     norm_code(plant_code) AS plant_code, parse_ts(planned_start) AS planned_start,
                     parse_ts(actual_start) AS actual_start, parse_ts(actual_completion) AS actual_completion,
                     replace(norm_code(status), ' ', '_') AS status, TRY_CAST(units_produced AS INTEGER) AS units_produced,
                     TRY_CAST(standard_hours AS DOUBLE) AS standard_hours, TRY_CAST(actual_hours AS DOUBLE) AS actual_hours,
                     bad_value(planned_start, parse_ts(planned_start)) OR bad_value(actual_start, parse_ts(actual_start))
                       OR bad_value(actual_completion, parse_ts(actual_completion)) AS bad_ts,
                     _row_num, _raw_hash, to_json(b) AS _raw
              FROM bronze.production_orders_cdc b WHERE _batch_id = $batch)""", cdc=True),

    # Daily fact-level CDC after-images: completion + quality measures per order/VIN (no inspection file is supplied).
    Source("production_changes", "production_change", ("production_order_id", "vin"), f"""
        SELECT *, op = 'D' AS is_deleted, CASE
            WHEN production_order_id IS NULL THEN 'missing production_order_id'
            WHEN vin IS NULL OR NOT valid_vin(vin) THEN 'invalid VIN'
            WHEN op IS NULL THEN 'invalid CDC operation'
            WHEN change_ts IS NULL THEN 'invalid change_timestamp'
            WHEN op = 'D' THEN NULL                       -- a delete only needs its key
            WHEN plant_code IS NULL OR plant_code NOT IN (SELECT plant_code FROM silver.plant) THEN 'unknown plant_code'
            WHEN completion_date IS NULL THEN 'invalid completion_date'
            WHEN units_produced IS NULL OR units_produced < 0 THEN 'invalid units_produced'
            WHEN actual_hours IS NULL OR actual_hours < 0 OR rework_hours IS NULL OR rework_hours < 0 THEN 'invalid hours'
            WHEN defect_count IS NULL OR defect_count < 0 THEN 'invalid defect_count'
            WHEN primary_defect_code IS NULL OR primary_defect_code NOT IN (SELECT defect_code FROM silver.defect_code)
                THEN 'unknown primary_defect_code'
            WHEN (defect_count = 0) <> (primary_defect_code = 'NONE') THEN 'defect_count does not match primary_defect_code'  -- 0 defects must mean code NONE, and back
            WHEN first_pass_flag IS NULL OR first_pass_flag NOT IN (0, 1) THEN 'invalid first_pass_flag'
            WHEN first_pass_flag = 1 AND (defect_count > 0 OR rework_hours > 0) THEN 'first pass with defects or rework'  -- a first-pass car cannot have defects or rework
        END AS _reject_reason
        FROM (SELECT {CDC_OP} AS op, parse_ts(change_timestamp) AS change_ts,  -- the change time in the file decides which version wins
                     norm_code(production_order_id) AS production_order_id, norm_vin(vin) AS vin,
                     norm_code(plant_code) AS plant_code, parse_date(completion_date) AS completion_date,
                     TRY_CAST(units_produced AS INTEGER) AS units_produced, TRY_CAST(actual_hours AS DOUBLE) AS actual_hours,
                     TRY_CAST(rework_hours AS DOUBLE) AS rework_hours, TRY_CAST(defect_count AS INTEGER) AS defect_count,
                     norm_code(primary_defect_code) AS primary_defect_code,
                     TRY_CAST(first_pass_flag AS INTEGER) AS first_pass_flag,
                     _row_num, _raw_hash, to_json(b) AS _raw
              FROM bronze.production_changes b WHERE _batch_id = $batch)""", cdc=True),

    # snapshot rows are inserts as of their invoice date, so the daily changes are always newer
    sales("dealer_sales", "quantity", "gross_sales_amount", "'I'", "CAST(parse_date(invoice_date) AS TIMESTAMP)"),  # Day 1 sales: version time = invoice date
    sales("sales_changes", "units_sold", "gross_amount", CDC_OP, "parse_ts(change_timestamp)"),  # daily sales changes: version time = change_timestamp
]


def _columns(con, schema: str, table: str) -> list[str]:  # column names of a Silver table
    return [r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = ? "
                                      "AND table_name = ? ORDER BY ordinal_position", [schema, table]).fetchall()]


def apply(con: duckdb.DuckDBPyConnection, src: Source, batch_id: str) -> dict:  # clean one source and MERGE it into its Silver table; returns the counts
    cols = _columns(con, "silver", src.target)
    business = [c for c in cols if not c.startswith("_")]
    keys = ", ".join(src.keys)
    key_expr = " || '/' || ".join(f"coalesce(CAST({k} AS VARCHAR), '?')" for k in src.keys)
    row_hash = "md5(concat_ws('|', " + ", ".join(f"coalesce(CAST({c} AS VARCHAR), '~')" for c in business) + "))"  # MD5 of all business columns: same hash = same row

    con.execute(f"""CREATE OR REPLACE TEMP TABLE stg AS  -- stg = this batch, typed, with reject reasons
        SELECT *, {row_hash} AS _row_hash, $batch AS _batch_id,
               row_number() OVER (PARTITION BY _raw_hash ORDER BY _row_num) AS _dup_rn  -- 2nd+ copy of an identical raw row = duplicate
        FROM ({src.typed_sql})""", {"batch": batch_id})

    con.execute("DELETE FROM audit.quarantine WHERE batch_id = ? AND source = ?", [batch_id, src.bronze])  # re-run safe: clear this batch's earlier rejects first
    con.execute(f"""INSERT INTO audit.quarantine
        SELECT ?, ?, {key_expr}, CASE WHEN _dup_rn > 1 THEN 'duplicate record' ELSE _reject_reason END, _raw, now()  -- duplicates and rule failures, with the raw row
        FROM stg WHERE _dup_rn > 1 OR _reject_reason IS NOT NULL""", [batch_id, src.bronze])

    order = "change_ts DESC, _row_num DESC" if src.cdc else "_row_num DESC"  # CDC: newest change first; snapshot: last row in the file
    con.execute(f"""CREATE OR REPLACE TEMP TABLE upd AS
        SELECT {', '.join(cols)} FROM (
            SELECT *, row_number() OVER (PARTITION BY {keys} ORDER BY {order}) AS _rn  -- rank the clean rows of each key
            FROM stg WHERE _dup_rn = 1 AND _reject_reason IS NULL) WHERE _rn = 1""")  # upd = one winning row per key

    on = " AND ".join(f"t.{k} = s.{k}" for k in src.keys)  # join on the business key
    if src.cdc:  # newer change wins; a delete keeps the last known values and only flags the row
        stale = con.execute(f"SELECT count(*) FROM upd s JOIN silver.{src.target} t ON {on} "  # older than Silver and different: counted, not applied
                            "WHERE s.change_ts < t.change_ts AND (s._row_hash <> t._row_hash OR s.is_deleted <> t.is_deleted)"
                            ).fetchone()[0]
        # a delete for a key this table has not seen is kept as a tombstone: it may cancel a row held elsewhere
        # (a day-3 delete of a day-1 production order lands in production_change, not production_order)
        actions = con.execute(f"""MERGE INTO silver.{src.target} t USING upd s ON {on}
            WHEN MATCHED AND s.change_ts > t.change_ts AND s.is_deleted  -- newer delete: flag only, keep the last values
                THEN UPDATE SET is_deleted = true, change_ts = s.change_ts, _batch_id = s._batch_id
            WHEN MATCHED AND s.change_ts > t.change_ts THEN UPDATE  -- newer change: replace the row
            WHEN NOT MATCHED THEN INSERT BY NAME
            RETURNING merge_action, is_deleted""").fetchall()  # what happened to each row, for the counts
    else:
        stale = 0
        actions = con.execute(f"""MERGE INTO silver.{src.target} t USING upd s ON {on}
            WHEN MATCHED AND s._row_hash <> t._row_hash THEN UPDATE  -- master data: update only if something changed
            WHEN NOT MATCHED THEN INSERT BY NAME
            RETURNING merge_action, false""").fetchall()

    def n(sql):
        return con.execute(sql).fetchone()[0]

    stats = {  # the numbers that go to audit.reconciliation
        "bronze_rows": n("SELECT count(*) FROM stg"),
        "duplicates": n("SELECT count(*) FROM stg WHERE _dup_rn > 1"),
        "rejected": n("SELECT count(*) FROM stg WHERE _dup_rn = 1 AND _reject_reason IS NOT NULL"),
        "valid": n("SELECT count(*) FROM stg WHERE _dup_rn = 1 AND _reject_reason IS NULL"),
        "superseded": n("SELECT count(*) FROM stg WHERE _dup_rn = 1 AND _reject_reason IS NULL") - n("SELECT count(*) FROM upd"),  # older changes to a key inside the same file
        "stale": stale,
        "inserted": sum(1 for a, d in actions if a == "INSERT" and not d),  # a delete counts as deleted, never as inserted or updated
        "updated": sum(1 for a, d in actions if a == "UPDATE" and not d),
        "deleted": sum(1 for _, d in actions if d),
    }
    stats["unchanged"] = n("SELECT count(*) FROM upd") - stats["inserted"] - stats["updated"] - stats["deleted"] - stale  # same version as Silver already holds (e.g. a re-run)
    cdc = dict(con.execute("SELECT op, count(*) FROM stg GROUP BY op").fetchall()) if src.cdc else {}
    stats.update(cdc_inserts=cdc.get("I", 0), cdc_updates=cdc.get("U", 0), cdc_deletes=cdc.get("D", 0))
    if src.cdc:
        con.execute("""INSERT OR REPLACE INTO audit.watermark
            SELECT ?, ?, (SELECT max(change_ts) FROM silver.{src.target}), now()""".format(src=src), [src.bronze, batch_id])
    return stats
