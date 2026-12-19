"""Orchestrator: python -m pipeline.run [--batch DAY2] (default: every batch folder in name order).

One batch = one transaction: bronze -> silver -> gold -> KPI views -> reconciliation. Any error rolls the whole
batch back (no half-loaded data); the failure is logged and the batch can simply be re-run.
"""

import argparse
import logging
import sys
import uuid
from datetime import datetime
from pathlib import Path

import duckdb

from pipeline import audit, bronze, export, gold, silver

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("carmfg")


def connect(db_path: Path) -> duckdb.DuckDBPyConnection:  # open the DuckDB file and make sure every table exists
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute((ROOT / "sql" / "schema.sql").read_text(encoding="utf-8"))  # schema.sql is safe to run every time (IF NOT EXISTS)
    return con


def run_batch(con: duckdb.DuckDBPyConnection, landing: Path, batch_id: str, out: Path) -> dict:  # load one day: Bronze -> Silver -> Gold -> checks
    folder = landing / batch_id
    run_id = uuid.uuid4().hex[:12]  # unique id of this run (kept in the audit tables)
    started = datetime.now()
    log.info("run %s: batch %s from %s", run_id, batch_id, folder)
    con.execute("BEGIN TRANSACTION")  # everything until COMMIT is one transaction
    try:
        results = {}
        if not folder.is_dir():
            raise FileNotFoundError(f"batch folder {folder} not found")
        landed = []
        for name in bronze.SOURCES:  # 1. Bronze: land every file present in the folder
            rows = bronze.land(con, folder, name, batch_id)
            if rows is None:
                log.info("  bronze %-22s not in this batch", name)
                continue
            landed.append(name)
            log.info("  bronze %-22s %4d rows", name, rows)
        for src in silver.SOURCES:  # 2. Silver: clean, validate and MERGE each landed source
            if src.bronze not in landed:
                continue
            stats = silver.apply(con, src, batch_id)
            file_rows = bronze.count_file_rows(bronze.source_file(folder, src.bronze))  # independent count of the file, for reconciliation
            status = audit.record_source(con, run_id, batch_id, src.bronze, file_rows, stats)
            results[src.bronze] = {**stats, "status": status}
            log.info("  silver %-20s valid %3d  rejected %2d  dup %d  ins %3d  upd %2d  del %d  stale %d  [%s]",
                     src.bronze, stats["valid"], stats["rejected"], stats["duplicates"], stats["inserted"],
                     stats["updated"], stats["deleted"], stats["stale"], status)
        results["gold"] = gold.build(con, batch_id)  # 3. Gold: refresh dimensions, MERGE facts
        log.info("  gold   %s", results["gold"])
        con.execute((ROOT / "sql" / "kpi_views.sql").read_text(encoding="utf-8"))  # 4. (re)create the KPI views
        checks = audit.reconcile_gold(con, batch_id)  # 5. Silver-to-Gold checks
        results["gold_checks"] = checks
        failed = [c for c in checks if c[3] == "FAIL"] + [s for s, r in results.items()
                                                           if isinstance(r, dict) and r.get("status") == "FAIL"]
        if failed:  # any FAIL rolls the whole day back
            raise RuntimeError(f"reconciliation failed: {failed}")
        audit.log_step(con, run_id, batch_id, "batch", "SUCCESS", sum(r.get("valid", 0) for r in results.values()
                                                                    if isinstance(r, dict)), started)
        con.execute("COMMIT")  # all good: the day becomes permanent
    except Exception as exc:
        con.execute("ROLLBACK")  # undo everything this day did
        audit.log_step(con, run_id, batch_id, "batch", "FAILED", 0, started, str(exc)[:500])  # written after the rollback, so the FAILED row is kept
        log.error("batch %s FAILED and was rolled back: %s", batch_id, exc)
        raise
    audit.profile(con, landed, batch_id, out / "profile")  # after COMMIT: profile and export files
    export.publish(con, out)
    for name, expected, actual, status in checks:
        log.info("  check  %-34s expected %14.2f actual %14.2f  %s", name, expected, actual, status)
    return results


def main(argv=None) -> int:  # command line: python -m pipeline.run [--batch DAY2]
    p = argparse.ArgumentParser(description="ABC Motors bronze/silver/gold pipeline")
    p.add_argument("--batch", help="batch folder name (e.g. DAY2); default: all batches in order")
    p.add_argument("--landing", type=Path, default=ROOT / "data" / "landing")
    p.add_argument("--db", type=Path, default=ROOT / "warehouse" / "carmfg.duckdb")
    p.add_argument("--out", type=Path, default=ROOT / "output")
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(a.out / "pipeline.log")])
    # shortcut: plain name sort, so DAY10 would run before DAY2; switch to dated folder names past 9 batches
    batches = [a.batch] if a.batch else sorted(d.name for d in a.landing.iterdir() if d.is_dir())
    con = connect(a.db)
    try:
        for b in batches:
            run_batch(con, a.landing, b, a.out)
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
