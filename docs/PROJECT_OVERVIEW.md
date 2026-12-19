# ABC Motors Cloud Manufacturing & Sales Data Warehouse: project overview

Team Mechatronics · HCLTech Data Engineering Hackathon · repository `shanmukh00001/hcl_hackathon`

This file explains the whole project end to end. Read it first. [`TEAM_PREP.md`](TEAM_PREP.md) then says which
files each member must learn and explain.

---

## 1. The problem in one paragraph

ABC Motors builds cars in two plants (Chennai, Pune) and sells them through three dealers. Production and sales data
arrive as separate files, and every day brings changes: new orders, corrections and deletions. Nobody can answer
questions like "which plant has the most defects?" or "how long does a car wait before it is sold?". We built a
cloud data warehouse that loads every day's files safely, keeps one correct version of each record, and shows the
brief's KPIs in Power BI. Every number can be traced back to the source file.

## 2. The architecture (all of it runs on AWS)

```
 organisers' CSV files
        │  aws s3 sync
        ▼
 S3  raw/DAY1  raw/DAY2  raw/DAY3          (files exactly as received)
        │
        ▼
 AWS Glue job  abc-motors-etl              (Glue 5.0, Python 3.11 + DuckDB 2.0.1)
   1. download code (scripts/carmfg.zip), the day's files and the warehouse state (state/carmfg.duckdb)
   2. Bronze → Silver → Gold in ONE transaction (rollback on any error)
   3. upload state + Parquet tables
        │
        ▼
 S3  silver/  gold/  audit/  kpi/  reports/   (Parquet, one folder per table)
        │
        ▼
 Glue crawler  abc-motors-crawler          (23 folders → 23 tables in database abc_motors_dw)
        │
        ▼
 Amazon Athena                             (serverless SQL + 5 KPI views from sql/athena_kpi_views.sql)
        │  ODBC DSN "Athena_HCL" (Amazon Athena ODBC driver, AWS profile, no stored password)
        ▼
 Power BI  powerbi/ABC_Motors.pbip         (4 pages, KPI measures)
```

| AWS piece | Name | What it does |
|---|---|---|
| S3 bucket | `abc-motors-dw-632715758784` (ap-southeast-2) | private, encrypted; holds raw files, code, state, Parquet, Athena results |
| Glue job | `abc-motors-etl` | runs the pipeline for one day: `--batch DAY2` |
| Glue crawler | `abc-motors-crawler` | turns each S3 folder into an Athena table |
| Athena | database `abc_motors_dw`, workgroup `primary` | SQL over the Parquet files; KPI views |
| CloudWatch | `/aws-glue/jobs/output` | log of every Glue run |

**Why these services.** S3 is cheap and durable storage. Glue runs Python without any server to manage. Athena
queries the files where they sit and charges per query, so nothing has to run all day. Power BI connects through
the official Athena ODBC driver.

**Why DuckDB inside Glue.** The data is small, and DuckDB gives full SQL `MERGE` and transactions with no cluster to
start up. The same code runs on a laptop and in Glue, so every local test is also a test of the cloud job. For big
data, the same SQL moves to Spark with Iceberg tables in Glue.

**How the state works.** Each Glue run is a fresh machine. The warehouse is one DuckDB file. The job downloads it from
`s3://…/state/carmfg.duckdb`, applies the day, and uploads it again. That is how DAY2 "remembers" DAY1.

## 3. The data

| Batch | Files | Rows | Meaning |
|---|---|---|---|
| DAY1 | `calendar`, `plant_master`, `dealer_master`, `model_catalog`, `vehicle_master`, `production_orders_cdc`, `dealer_sales` | 137 | full load: 2 plants, 3 dealers, 4 models, 20 vehicles, 20 production orders (18 completed, 2 in progress), 13 invoices, 75 calendar days |
| DAY2 | `fact_production_day2_incremental`, `fact_sales_day2_incremental` | 3 + 4 | CDC: each row is INSERT, UPDATE or DELETE with a `change_timestamp` |
| DAY3 | `fact_production_day3_incremental`, `fact_sales_day3_incremental` | 3 + 4 | CDC, including deletes of Day 1 rows |
| reference (we added) | `defect_codes.csv` (NONE, PAINT), `fx_rates.csv` (INR = 1) | 3 | needed for Dim_Defect and the currency rule; not supplied |

**Assumptions (say them openly to the judges)**

1. Quality data (defects, first-pass flag, rework) exists only in the Day 2/3 change files, for 4 orders. The other 15
   orders have no quality data, so we mark them **not inspected** (`is_inspected = false`, defect key −1). We do not
   count them as perfect cars. First-pass yield, defects per 100 and rework per vehicle use inspected orders only.
   We call this **Option A**.
2. Only COMPLETED production orders become fact rows. In-progress orders stay in Silver.
3. A DELETE removes the row from Gold. Silver keeps it as a soft-deleted "tombstone", so the audit trail survives.
4. All sales are in INR. The FX table still exists: another currency would be converted, or rejected if it has no rate.
   It would never be summed silently.
5. No quality-inspection JSON file was supplied. The Bronze reader supports JSON if one arrives.

## 4. The medallion layers

### Bronze: "keep exactly what arrived" (`pipeline/bronze.py`)

- Every column is read as **text**, so nothing is changed or lost on the way in.
- Each row gets audit columns: `_batch_id`, `_source_file`, `_row_num`, `_ingest_ts`.
- The file's rows are counted a second way, without DuckDB, and the two counts must match.
- Loading the same day again replaces that day's Bronze rows, so nothing is duplicated.
- **Schema evolution:** a new column in a file is added and logged in `audit.schema_change`. It does not crash the load.
- A malformed CSV row stops the whole batch. The reader is forced to use a comma delimiter, so it cannot quietly read
  a broken file as one column.

### Silver: "clean, validate, apply changes" (`pipeline/silver.py`)

- **Standardise:** VIN in upper case and trimmed; codes trimmed and upper-cased; timestamps and dates in several formats
  parsed into real `TIMESTAMP`/`DATE` values.
- **Validate:** each failed rule writes the row to `audit.quarantine` with a reason. Examples: `invalid VIN`,
  `unknown model_code`, `completion before start`, `net does not equal gross - discount`, `no FX rate for currency`,
  `defect_count does not match primary_defect_code`, `first pass with defects or rework`, `duplicate record`.
- **CDC MERGE** on business keys (production: `production_order_id + vin`; sales: `invoice_id + line_no`):
  - two changes to the same key in one file: the one with the latest `change_timestamp` is kept;
  - a change older than what Silver already holds is **stale**: it is counted and not applied;
  - a newer change updates the row; a DELETE sets `is_deleted = true` (tombstone);
  - an MD5 row hash means an identical reload counts as "unchanged". That is why re-running a day shows 0/0/0.
- **Watermark:** `audit.watermark` stores the last batch and the latest change time per source.

### Gold: "star schema for reporting" (`pipeline/gold.py`)

| Table | Key | Rows after DAY3 |
|---|---|---|
| Dim_Date | `date_key` (yyyymmdd) | 75 |
| Dim_Vehicle | `vehicle_key` | 21 (20 + Unknown) |
| Dim_Plant | `plant_key` | 3 (2 + Unknown) |
| Dim_Dealer | `dealer_key` | 4 (3 + Unknown) |
| Dim_Defect | `defect_key` | 3 (−1 Not inspected, 0 No Defect, PAINT) |
| Fact_Production | `production_order_id + vin` | 18 → 20 → **19** |
| Fact_Sales | `invoice_id + line_no` | 13 → 14 → **15** |

- **Surrogate keys** are integers that never change once given.
- Every dimension has an **Unknown member (−1)**. A fact that arrives before its dimension row is still loaded, and it is
  re-linked when the dimension arrives (late-arriving dimension back-fill). There is a test for this.
- Dimensions use SCD type 1: a changed attribute overwrites the old value.
- Facts are loaded with `MERGE`: insert new rows, update changed rows (row hash), and delete rows that disappeared.

### Audit: "prove it" (`pipeline/audit.py`, tables in schema `audit`)

| Table | What it holds |
|---|---|
| `reconciliation` | one row per run and source: file rows = Bronze rows = duplicates + rejected + valid, then inserted / updated / deleted / stale / unchanged, PASS/FAIL |
| `gold_reconciliation` | 9 checks per day comparing Silver with Gold: production rows and units, sales rows, net INR (total and per currency), fact keys without a dimension row, unknown dealer and vehicle keys, sales before production (a warning) |
| `etl_run` | every run: SUCCESS/FAILED, rows, start, end, error text |
| `quarantine` | every rejected row with its reason and the raw record |
| `schema_change` | new columns seen in a file |
| `watermark` | last batch and latest change time per source |

**Transaction rule** (`pipeline/run.py`): a whole day runs inside `BEGIN … COMMIT`. Any error, including a failed
reconciliation check, causes `ROLLBACK`, and a FAILED row is written to the run log.

## 5. Incremental results (what the judges should see)

| Run | Production ins / upd / del | Sales ins / upd / del | Production rows | Sales rows | Net revenue (INR) |
|---|---|---|---|---|---|
| DAY1 | 18 / 0 / 0 | 13 / 0 / 0 | 18 | 13 | 18,478,500 |
| DAY2 | 2 / 1 / 0 | 2 / 1 / 1 | 20 | 14 | 20,376,000 |
| DAY3 | 0 / 2 / 1 | 2 / 1 / 1 | 19 | 15 | 22,059,000 |
| DAY3 again | 0 / 0 / 0 | 0 / 0 / 0 | 19 | 15 | 22,059,000 |

**Finding:** the organisers' README_Day3 says 14 sales rows after Day 3. By its own numbers it is 13 + 2 − 1 + 2 − 1 = **15**.
Our reconciliation caught this.

## 6. KPIs (values after DAY3)

| KPI | Formula | Value |
|---|---|---|
| Production volume | SUM(units_produced) | 19 |
| Avg manufacturing hours | SUM(actual_hours) / SUM(units_produced) | 17.13 |
| First-pass yield | SUM(first_pass_flag) / inspected orders | 25.0 % (1 of 4) |
| Defects per 100 vehicles | 100 × SUM(defect_count) / inspected units | 125.0 (5 defects / 4 cars) |
| Rework hours per vehicle | SUM(rework_hours) / inspected units | 1.88 |
| Vehicles sold | SUM(units_sold) | 15 |
| Net revenue | SUM(net_sales_amount) | ₹22,059,000 |
| Average selling price | net / units, positive sales only | ₹1,470,600 |
| Discount rate | 100 × SUM(discount) / SUM(gross) | 3.04 % |
| Production-to-sale lead time | invoice date − completion date | 9.7 days |
| Inventory aging (extra) | built, not sold | 4 cars in stock |

All 5 recorded defects are paint defects, on 3 orders, all at Chennai. Pune built 10 cars and Chennai 9.

Local views are in `sql/kpi_views.sql` and the same formulas in Athena are in `sql/athena_kpi_views.sql`. The views are
`v_kpi_production`, `v_kpi_sales`, `v_lead_time`, `v_inventory_aging` and `v_kpi_summary`.

## 7. Power BI (`powerbi/`)

- `build_pbip.py` writes the whole report as a **PBIP project**: a text-based report (PBIR) and semantic model (TMDL).
  It can be reviewed in git and rebuilt in one command.
- 12 tables come from Athena through `Odbc.Query` on DSN `Athena_HCL`: 5 dimensions, 2 facts, 2 views and 3 audit
  tables. There are 7 relationships, from the facts to the dimensions.
- 4 pages:
  - **Overview:** KPI cards, production by plant, revenue by dealer, units by model;
  - **Production & Quality:** hours by model, defects by plant, order table;
  - **Sales & Lead Time:** revenue by region, units by month, lead-time and stock tables;
  - **CDC & Reconciliation:** inserted/updated/deleted/stale per day, Gold checks, source checks per run, watermarks.

## 8. Testing and CI

- `tests/test_pipeline.py` has **13 tests** (`python -m pytest -q`):
  - the organisers' counts after each day (×3);
  - exactly 5 dimensions and 2 facts;
  - every source row accounted for;
  - re-running a day or reloading an older snapshot changes nothing;
  - deletes remove facts and return cars to stock;
  - Option A inspection;
  - all output files exist;
  - planted bad rows are quarantined with reasons;
  - a new column is logged and a late dealer is back-filled;
  - a failed batch rolls back;
  - a malformed CSV row fails the batch.
- `.github/workflows/ci.yml` runs on every pull request and every push to `main`: install, compile all Python, run the
  pipeline for DAY1–DAY3, run the 13 tests. All 5 member PRs passed.

## 9. Security

- There are no access keys anywhere. AWS access uses a temporary `aws login` profile.
- The bucket blocks public access and is encrypted (SSE-S3). The Glue job runs under an IAM role.
- Power BI uses an ODBC DSN tied to that profile, with no stored password.
- **Planned, not built:** an IAM role limited to this bucket, S3 versioning, and an SNS e-mail alert on failure.

## 10. What is built and what is planned

| Status | Items |
|---|---|
| **Built & tested** | Bronze/Silver/Gold, CDC MERGE with stale handling, watermarks, quarantine, schema evolution, late-dimension back-fill, transactions with rollback, both reconciliations, run log, Glue job, crawler, Athena views, Power BI 4 pages, CI |
| **Built** | lineage document (`lineage.yaml`); handling of returns (negative sales allowed when amounts are negative too; no returns in the data) |
| **Planned** | daily schedule (Glue trigger or EventBridge) with an SNS failure e-mail; sales reconciliation split by invoice date; least-privilege IAM; S3 versioning; SCD type 2 for dealers |

## 11. How to run it

```powershell
python -m venv .venv; .venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python.exe -m pipeline.run                 # all days locally
.venv\Scripts\python.exe -m pipeline.run --batch DAY3    # one day (re-run = no change)
.venv\Scripts\python.exe -m pytest -q                    # 13 tests
```

On AWS (Git Bash, profile `hackathon`): `bash scripts/run_glue_batch.sh DAY3`. Then run the crawler `abc-motors-crawler`.
Then, in Athena: `SELECT * FROM abc_motors_dw.v_kpi_summary`. Finally open `powerbi/ABC_Motors.pbip` and press
**Refresh**.

## 12. Repository map

```
.github/workflows/ci.yml     CI: compile, pipeline run, tests
data/landing/DAY1..3/        organisers' files (unchanged)
data/reference/              defect codes, FX rates (ours)
pipeline/bronze.py           land files as text + audit columns, schema evolution
pipeline/silver.py           clean, validate, quarantine, CDC MERGE, watermark
pipeline/gold.py             5 dimensions + 2 facts
pipeline/audit.py            reconciliation, run log, profiling
pipeline/export.py           Parquet, CSV, report, Athena DDL
pipeline/run.py              one transaction per day, rollback on error
sql/schema.sql               every table, key and helper macro
sql/kpi_views.sql            KPI views (local DuckDB)
sql/athena_kpi_views.sql     KPI views (Athena)
scripts/glue_etl.py          the Glue job
scripts/run_glue_batch.sh    start a Glue run and wait
scripts/athena_views.sh      create the Athena views
tests/test_pipeline.py       13 tests
powerbi/                     Power BI project + generator
docs/                        deck, judge guide, these guides
lineage.yaml                 source-to-target lineage
```
