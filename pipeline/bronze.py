"""Bronze: land each source file as-is (every column VARCHAR) plus audit columns. Re-running a batch replaces it."""

import json
from pathlib import Path

import duckdb

# bronze table -> file name pattern in the batch folder. Load order matters: reference data first,
# so silver can validate codes against it.
SOURCES = {  # which file feeds which bronze table (* matches any day)
    "calendar": "calendar.csv", "plant_master": "plant_master.csv", "dealer_master": "dealer_master.csv",
    "model_catalog": "model_catalog.csv", "defect_codes": "defect_codes.csv", "fx_rates": "fx_rates.csv",
    "vehicle_master": "vehicle_master.csv", "production_orders_cdc": "production_orders_cdc.csv",
    "production_changes": "fact_production_*_incremental.csv", "dealer_sales": "dealer_sales.csv",
    "sales_changes": "fact_sales_*_incremental.csv",
}
# Must arrive with the first (full) batch; later batches may carry only the incremental fact files.
MASTER = ["calendar", "plant_master", "dealer_master", "model_catalog", "defect_codes", "fx_rates", "vehicle_master"]  # master files: required in the first batch


def source_file(folder: Path, source: str) -> Path | None:  # find the file: batch folder first, then data/reference
    """The source's file in the batch folder, else in landing/../reference (our documented seed files), else None."""
    for d in (folder, folder.parent.parent / "reference"):
        found = sorted(d.glob(SOURCES[source]))
        if len(found) > 1:  # two matching files would be ambiguous: stop
            raise ValueError(f"{source}: more than one file matches {SOURCES[source]} in {d}")
        if found:
            return found[0]
    return None


def count_file_rows(path: Path) -> int:  # count lines ourselves, to cross-check DuckDB
    """Independent row count (not via DuckDB) used for source-to-bronze reconciliation."""
    if path.suffix == ".json":
        return len(json.loads(path.read_text(encoding="utf-8")))
    with path.open(encoding="utf-8") as f:
        return sum(1 for line in f if line.strip()) - 1  # minus header


def reader_sql(path: Path) -> str:  # SQL that reads a CSV or JSON file with every column as text
    p = path.as_posix().replace("'", "''")
    if path.suffix == ".json":
        return f"SELECT COLUMNS(*)::VARCHAR FROM read_json('{p}', format = 'array')"
    # fixed delimiter: without it a row with a missing field makes DuckDB silently read the file as one column
    return f"SELECT * FROM read_csv('{p}', all_varchar = true, header = true, delim = ',', quote = '\"')"


def land(con: duckdb.DuckDBPyConnection, folder: Path, source: str, batch_id: str) -> int | None:  # load one file into bronze.<source>; returns its row count
    """Land one source file; None when an optional file is absent from this batch."""
    path = source_file(folder, source)
    table = f"bronze.{source}"
    exists = con.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'bronze' AND table_name = ?",  # does the bronze table exist yet?
                         [source]).fetchone()[0]
    if path is None:  # file not in this batch (normal on days 2 and 3)
        if source in MASTER and not exists:
            raise FileNotFoundError(f"{source}: master file {SOURCES[source]} missing from the first batch {folder}")
        return None
    con.execute(f"""CREATE OR REPLACE TEMP TABLE incoming AS  -- staging copy of the file plus audit columns
        SELECT src.*, md5(CAST(src AS VARCHAR)) AS _raw_hash,  -- fingerprint of the raw row: finds exact duplicates
               row_number() OVER () AS _row_num, ? AS _batch_id, ? AS _source_file, now() AS _ingest_ts  -- row number, batch, file name, load time
        FROM ({reader_sql(path)}) src""", [batch_id, path.name])
    if not exists:  # first time: create the table from the file's columns
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM incoming WITH NO DATA")
    else:  # schema evolution: new source columns are added (as VARCHAR) and logged, never dropped
        have = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = 'bronze' "
                                          "AND table_name = ?", [source]).fetchall()}
        for (col,) in con.execute("SELECT column_name FROM (DESCRIBE incoming)").fetchall():
            if col not in have:
                con.execute(f'ALTER TABLE {table} ADD COLUMN "{col}" VARCHAR')
                con.execute("DELETE FROM audit.schema_change WHERE batch_id = ? AND source = ? AND column_name = ?",
                            [batch_id, source, col])
                con.execute("INSERT INTO audit.schema_change VALUES (?, ?, ?, 'column added', now())", [batch_id, source, col])
    con.execute(f"DELETE FROM {table} WHERE _batch_id = ?", [batch_id])  # re-running a batch replaces its rows: no duplicates
    con.execute(f"INSERT INTO {table} BY NAME SELECT * FROM incoming")  # BY NAME: columns match by name, so a new column is fine
    return con.execute("SELECT count(*) FROM incoming").fetchone()[0]
