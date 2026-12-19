"""End-to-end checks on the organisers' DAY1/DAY2/DAY3 files, plus a copy with planted problems."""

import shutil
from pathlib import Path

import duckdb
import pytest

from pipeline.run import connect, run_batch

DATA = Path(__file__).resolve().parents[1] / "data"
GOLD = ["dim_date", "dim_dealer", "dim_defect", "dim_plant", "dim_vehicle", "fact_production", "fact_sales"]


def q(db, sql):  # run one query on a read-only connection
    with duckdb.connect(str(db), read_only=True) as c:
        return c.execute(sql).fetchall()


def snapshot(db):  # fingerprint of every Gold table, to prove nothing changed
    """Row count + content hash of every gold table."""
    return {t: q(db, f"SELECT count(*), md5(string_agg(CAST(x AS VARCHAR), '|' ORDER BY CAST(x AS VARCHAR))) "
                     f"FROM gold.{t} x")[0] for t in GOLD}


def run(root, *batches):  # run days in order, like the real pipeline
    """Run batches on one connection; returns per batch (gold merge counts, fact rows, net revenue)."""
    out = {}
    for b in batches:
        con = connect(root / "wh.duckdb")
        try:
            res = run_batch(con, root / "data" / "landing", b, root / "out")
            rows = con.execute("SELECT (SELECT count(*) FROM gold.fact_production), (SELECT count(*) FROM gold.fact_sales),"
                               " (SELECT sum(net_sales_amount) FROM gold.fact_sales)").fetchone()
        finally:
            con.close()
        out.setdefault(b, []).append((res["gold"]["fact_production"], res["gold"]["fact_sales"], rows))
    return out


def copy_data(tmp_path_factory, name):  # tests use a copy of data/, never the real files
    root = tmp_path_factory.mktemp(name)
    shutil.copytree(DATA, root / "data")
    return root


@pytest.fixture(scope="module")
def env(tmp_path_factory):  # clean DAY1-3, then DAY3 again and the old DAY1 again
    root = copy_data(tmp_path_factory, "real")
    res = run(root, "DAY1", "DAY2", "DAY3")
    before = snapshot(root / "wh.duckdb")
    res.update({f"{k}_rerun": v for k, v in run(root, "DAY3", "DAY1").items()})  # the re-runs used by the idempotency test
    return {"root": root, "db": root / "wh.duckdb", "res": res, "before": before}


def counts(ins, upd, dele):
    return {"inserted": ins, "updated": upd, "deleted": dele}


@pytest.mark.parametrize("batch, production, sales, rows", [
    ("DAY1", counts(18, 0, 0), counts(13, 0, 0), (18, 13, 18_478_500)),  # (ins, upd, del) for production and sales, then rows and INR
    ("DAY2", counts(2, 1, 0), counts(2, 1, 1), (20, 14, 20_376_000)),
    # README_Day3 says 14 sales rows; 13 + 2 - 1 + 2 - 1 = 15
    ("DAY3", counts(0, 2, 1), counts(2, 1, 1), (19, 15, 22_059_000)),
])
def test_each_batch_matches_the_organisers_reconciliation(env, batch, production, sales, rows):
    got_production, got_sales, got_rows = env["res"][batch][0]
    assert (got_production, got_sales) == (production, sales)
    assert got_rows == rows


def test_gold_is_exactly_five_dimensions_and_two_facts(env):
    tables = sorted(r[0] for r in q(env["db"], "SELECT table_name FROM information_schema.tables "
                                               "WHERE table_schema = 'gold' AND table_type = 'BASE TABLE'"))
    assert tables == GOLD


def test_every_source_row_is_accounted_for_and_clean_data_has_no_rejects(env):
    rows = q(env["db"], "SELECT source, file_rows, bronze_rows, duplicates + rejected + valid, status FROM audit.reconciliation")
    for source, file_rows, bronze_rows, buckets, status in rows:
        assert file_rows == bronze_rows == buckets and status == "PASS", source  # file = bronze = dup + rejected + valid
    assert not q(env["db"], "SELECT * FROM audit.gold_reconciliation WHERE status <> 'PASS'")
    assert q(env["db"], "SELECT count(*) FROM audit.quarantine")[0][0] == 0


def test_rerunning_a_batch_or_reloading_the_older_snapshot_changes_nothing(env):
    zero = counts(0, 0, 0)
    for key in ("DAY3_rerun", "DAY1_rerun"):
        assert env["res"][key][0][:2] == (zero, zero), key  # re-runs insert, update and delete nothing
    assert snapshot(env["db"]) == env["before"]  # Gold content identical
    # the day-1 rows changed later are older than silver now, so they are counted stale, not applied
    assert q(env["db"], "SELECT stale FROM audit.reconciliation WHERE batch_id = 'DAY1' AND source = 'dealer_sales' "
                         "ORDER BY loaded_at DESC LIMIT 1")[0][0] == 3
    # a re-run adds its own 0/0/0 row; the first DAY3 run's CDC counts stay for the day-over-day report
    assert q(env["db"], "SELECT count(*), max(inserted + updated + deleted) FROM audit.reconciliation "
                        "WHERE batch_id = 'DAY3' AND source = 'sales_changes'")[0] == (2, 4)


def test_deletes_remove_facts_and_return_vehicles_to_stock(env):
    db = env["db"]
    assert q(db, "SELECT count(*) FROM gold.fact_production WHERE production_order_id = 'PO00018'")[0][0] == 0  # PO00018 was deleted on DAY3
    assert q(db, "SELECT count(*) FROM gold.fact_sales WHERE invoice_id IN ('INV00008', 'INV00010')")[0][0] == 0  # deleted on DAY2 and DAY3
    assert [r[0][-2:] for r in q(db, "SELECT vin FROM gold.v_inventory_aging ORDER BY vin")] == ["08", "10", "19", "20"]  # their cars are back in stock


def test_orders_without_quality_data_are_not_inspected(env):
    db = env["db"]
    inspected = q(db, "SELECT production_order_id, first_pass_flag, defect_count, d.defect_code FROM gold.fact_production f "
                      "JOIN gold.dim_defect d ON d.defect_key = f.primary_defect_key WHERE is_inspected ORDER BY 1")
    assert inspected == [("PO00006", 0, 1, "PAINT"), ("PO00012", 0, 2, "PAINT"),  # only these 4 orders have quality data
                         ("PO00019", 1, 0, "NONE"), ("PO00020", 0, 2, "PAINT")]
    assert q(db, "SELECT count(*), count(first_pass_flag), min(primary_defect_key), max(primary_defect_key) "
                 "FROM gold.fact_production WHERE NOT is_inspected") == [(15, 0, -1, -1)]  # the other 15: not inspected
    assert q(db, "SELECT first_pass_yield_pct, defects_per_100_vehicles FROM gold.v_kpi_summary") == [(25.0, 125.0)]


def test_outputs_exist(env):
    out = env["root"] / "out"
    assert all((out / "gold" / t / f"{t}.parquet").exists() for t in GOLD)
    assert (out / "run_report.html").exists() and (out / "athena_ddl.sql").exists()  # report and Athena DDL written
    assert len((out / "kpi" / "v_kpi_summary.csv").read_text().splitlines()) == 2


# ---------- planted problems on a copy of the real files ----------

def append(path: Path, *lines):
    with path.open("a", encoding="utf-8") as f:
        f.writelines(line + "\n" for line in lines)


@pytest.fixture(scope="module")
def bad(tmp_path_factory):  # same data with planted problems
    root = copy_data(tmp_path_factory, "bad")
    land = root / "data" / "landing"
    vm = land / "DAY1" / "vehicle_master.csv"
    append(vm, vm.read_text().splitlines()[-1],                      # exact duplicate
           "BADVIN,SED01,Plus,1.5L I4,Petrol,2026",                     # wrong length
           "SYNTHCAR000000099,SED01,Base,2.0L I4,Diesel,2026",          # fuel/engine not the model's
           "  synthcar000000021 ,SED01,Base,1.5L I4,Petrol,2026")       # fixable: case and spaces
    append(land / "DAY1" / "dealer_sales.csv",
           "INV09999,1,SYNTHCAR000000001,DL01,2026-10-20,1,1000000,10000.0,999999.0,INR")  # net <> gross - discount
    append(land / "DAY2" / "fact_sales_day2_incremental.csv",        # sale at a dealer not in the master yet
           "DAY2,2026-12-16T09:20:00,INSERT,INV00018,1,SYNTHCAR000000018,DL04,2026-11-03,1,1500000,30000.0,1470000.0,INR")
    sc = land / "DAY3" / "fact_sales_day3_incremental.csv"           # source adds a new 'color' column on day 3
    lines = sc.read_text().splitlines()
    sc.write_text("\n".join([lines[0] + ",color"] + [line + ",Red" for line in lines[1:]]) + "\n")
    dm = land / "DAY3" / "dealer_master.csv"                         # the late dealer's master row arrives on day 3
    shutil.copy(land / "DAY1" / "dealer_master.csv", dm)
    append(dm, "DL04,Gateway Motors Kolkata,East,Kolkata,West Bengal")
    run(root, "DAY1", "DAY2")  # the DL04 sale arrives before its dealer
    after_day2 = q(root / "wh.duckdb", "SELECT count(*) FROM gold.fact_sales WHERE dealer_key = -1")[0][0]  # so 1 sale sits on the Unknown dealer
    run(root, "DAY3")  # dealer DL04 arrives: the sale is re-linked
    return {"root": root, "db": root / "wh.duckdb", "after_day2": after_day2}


def test_planted_problems_are_quarantined_with_reasons(bad):
    assert set(q(bad["db"], "SELECT source, reason FROM audit.quarantine")) == {
        ("vehicle_master", "duplicate record"), ("vehicle_master", "invalid VIN format"),
        ("vehicle_master", "engine/fuel does not match model catalog"),
        ("dealer_sales", "net does not equal gross - discount")}
    assert not q(bad["db"], "SELECT * FROM audit.reconciliation WHERE status <> 'PASS'")
    assert q(bad["db"], "SELECT count(*) FROM silver.vehicle WHERE vin = 'SYNTHCAR000000021'")[0][0] == 1  # the fixable VIN was cleaned, not rejected


def test_new_column_is_logged_and_late_dealer_is_backfilled(bad):
    assert q(bad["db"], "SELECT source, column_name FROM audit.schema_change") == [("sales_changes", "color")]  # new column logged
    assert bad["after_day2"] == 1
    assert q(bad["db"], "SELECT d.dealer_code FROM gold.fact_sales f JOIN gold.dim_dealer d USING (dealer_key) "
                        "WHERE invoice_id = 'INV00018'") == [("DL04",)]  # re-linked from -1 to the real dealer


def test_failed_batch_rolls_back_and_is_logged(bad):
    land = bad["root"] / "data" / "landing"
    shutil.copytree(land / "DAY3", land / "DAY4")
    append(next((land / "DAY4").glob("fact_sales_*")),                # invoice date outside the supplied calendar
           "DAY4,2026-12-18T09:00:00,INSERT,INV00019,1,SYNTHCAR000000019,DL01,2027-01-05,1,1500000,0,1500000,INR,Red")
    before = snapshot(bad["db"])
    with pytest.raises(RuntimeError, match="fact_keys_without_dimension_row"):  # a date outside the calendar fails a gold check
        run(bad["root"], "DAY4")
    assert snapshot(bad["db"]) == before
    assert q(bad["db"], "SELECT status FROM audit.etl_run WHERE batch_id = 'DAY4'") == [("FAILED",)]  # and the failure is logged


def test_malformed_csv_row_fails_the_batch(bad):
    land = bad["root"] / "data" / "landing"
    shutil.copytree(land / "DAY3", land / "DAY5")
    append(next((land / "DAY5").glob("fact_sales_*")), "DAY5,2026-12-18T09:00:00,INSERT,INV00020,1")  # fields missing
    before = snapshot(bad["db"])
    with pytest.raises(duckdb.InvalidInputException):  # the broken row stops the batch
        run(bad["root"], "DAY5")
    assert snapshot(bad["db"]) == before
