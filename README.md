# ABC Motors – manufacturing and sales warehouse (bronze → silver → gold)

[![CI](https://github.com/shanmukh00001/hcl_hackathon/actions/workflows/ci.yml/badge.svg)](https://github.com/shanmukh00001/hcl_hackathon/actions/workflows/ci.yml)

Team Mechatronics · HCLTech Data Engineering Hackathon. Raw files in Amazon S3 → AWS Glue job (Bronze → Silver → Gold)
→ Parquet in S3 → Glue crawler → Amazon Athena → Power BI. Judge guide: [`docs/Judge_Guide.pdf`](docs/Judge_Guide.pdf);
deck: [`docs/ABC_Motors_Team_Presentation.pdf`](docs/ABC_Motors_Team_Presentation.pdf).

## Team and contributions

| Member | Part | Main files |
|---|---|---|
| Member 1: [@AzfarMd](https://github.com/AzfarMd) | Data sources & ingestion (Bronze), repo and CI | `data/`, `pipeline/bronze.py`, `sql/schema.sql`, `.github/` |
| Member 2: [@shanmukh00001](https://github.com/shanmukh00001) | Data quality & Silver (cleaning, quarantine, CDC merge) | `pipeline/silver.py`, `lineage.yaml` |
| Member 3: [@PavanKumar01-meesala](https://github.com/PavanKumar01-meesala) | Gold star schema and KPI SQL | `pipeline/gold.py`, `sql/kpi_views.sql` |
| Member 4: [@Lokesh8237](https://github.com/Lokesh8237) | AWS cloud platform, orchestration, audit, tests | `pipeline/run.py`, `pipeline/audit.py`, `pipeline/export.py`, `scripts/`, `tests/` |
| Member 5: [@krishnablji](https://github.com/krishnablji) | Power BI, KPIs, deck and docs | `powerbi/`, `docs/`, `README.md` |

Each part was added as its own pull request, merged in order 1 → 5; CI (compile, full pipeline run, 13 tests) runs on every pull request.

Batch and CDC source files are cleaned, validated and merged into a star schema with exactly
5 dimensions and 2 facts, plus the production and sales KPIs, reconciliation and a quarantine of bad records.
Engine: Python 3.12 + DuckDB (in-process SQL). Gold is also written as Parquet for Power BI or S3 + Athena.

## Run (Windows PowerShell, from this folder)

```powershell
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.venv\Scripts\python.exe -m pipeline.run                 # DAY1, DAY2, DAY3 in name order
.venv\Scripts\python.exe -m pytest -q                    # 13 tests
```

Without uv: `python -m venv .venv` then `.venv\Scripts\pip install -r requirements.txt`.

- One batch only: `.venv\Scripts\python.exe -m pipeline.run --batch DAY2` (re-running a batch changes nothing).
- Source files: the organisers' files, untouched, in `data\landing\DAY1|DAY2|DAY3\`. DAY1 is the full load;
  later batches may hold only `fact_production_*_incremental.csv` / `fact_sales_*_incremental.csv` (CDC after-images).
- `data\reference\` holds our documented seeds for data not supplied: `defect_codes.csv` (NONE, PAINT) and
  `fx_rates.csv` (INR only, rate 1; any other currency is quarantined). A batch file of the same name overrides them.
- Orders with no quality after-image are "not inspected": defect key -1, excluded from FPY / defect / rework rates.
- Start again from empty: delete `warehouse\` and `output\`.

## Outputs

| Path | What |
|---|---|
| `warehouse\carmfg.duckdb` | the warehouse: schemas `bronze`, `silver`, `gold`, `audit` |
| `output\gold\<table>\<table>.parquet` | 5 dimensions + 2 facts for Power BI / S3 |
| `output\kpi\*.csv` | KPI views (summary, production, sales, lead time, inventory ageing) |
| `output\audit\*.csv` | reconciliation, quarantine (with reasons), schema changes, run log |
| `output\run_report.html` | one-page report of KPIs and checks (demo fallback) |
| `output\athena_ddl.sql` | `CREATE EXTERNAL TABLE` statements for the Parquet files |
| `output\profile\profile_<batch>.csv` | column profile of each raw batch |
| `output\pipeline.log` | run log |

## Layout

```
pipeline/bronze.py          land files as text + audit columns; schema evolution
pipeline/silver.py          standardise, validate, de-duplicate, CDC merge, quarantine
pipeline/gold.py            dimensions (stable surrogate keys, -1 unknown) and facts (MERGE)
pipeline/audit.py           reconciliation, run log, profiling
pipeline/export.py          Parquet / CSV / HTML / Athena DDL
pipeline/run.py             orchestration: one transaction per batch, rollback on error
sql/schema.sql              all tables, keys, checks, helper macros
sql/kpi_views.sql           KPI formulas from the brief
lineage.yaml                source-to-target lineage
tests/test_pipeline.py      end-to-end tests
```

## AWS (as deployed, region ap-southeast-2)

Flow: S3 `raw/` → Glue job → S3 `silver/ gold/ audit/` (Parquet) → Glue crawler → Athena `abc_motors_dw` → Power BI.

| Piece | Name and files |
|---|---|
| Job code | `build/carmfg.zip` (`pipeline/*.py` + `sql/*.sql`) and `scripts/glue_etl.py`, both uploaded to S3 `scripts/`; job definition `build/glue_job.json` |
| S3 bucket | `raw/DAYn/` organisers' files, `scripts/` job code, `state/` warehouse file, `silver/ gold/ audit/` Parquet |
| Glue job | `abc-motors-etl` (Glue 5.0, `--additional-python-modules duckdb==2.0.1`), one day per run: `bash scripts/run_glue_batch.sh DAY3` |
| Glue crawler | `abc-motors-crawler`, defined in `build/crawler.json`: crawls S3 `silver/`, `gold/`, `audit/` into database `abc_motors_dw` (10 silver, 7 gold, 6 audit tables) |
| Athena | KPI views from `sql/athena_kpi_views.sql` (`bash scripts/athena_views.sh`) |

Access is a keyless `aws login` profile; no access keys are stored anywhere in this repository.
`build/` is git-ignored: the zip and the two JSON definitions stay on the machine that deploys.

## Power BI

`powerbi/build_pbip.py` writes the PBIP project (`powerbi/ABC_Motors.pbip`): 12 tables read from Athena through the
ODBC DSN `Athena_HCL`, 7 relationships, KPI measures and 4 pages (Overview, Production & Quality, Sales & Lead Time,
CDC & Reconciliation). Open the `.pbip` in Power BI Desktop and press Refresh.
