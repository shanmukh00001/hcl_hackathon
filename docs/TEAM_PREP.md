# Team preparation: who learns and explains which files

Read [`PROJECT_OVERVIEW.md`](PROJECT_OVERVIEW.md) first. This file gives each member the files they own: what to
learn in each one, the exact lines to open, what to say to the judges, the questions to expect, and a checklist to
practise. The split matches the deck and the GitHub pull requests.

| # | Member | Part | Pull request | Speaks on slides |
|---|---|---|---|---|
| 1 | @AzfarMd | Data sources & Bronze ingestion, repo and CI | #1 | 4–5 |
| 2 | @shanmukh00001 | Data quality, Silver and CDC merge | #2 | 6–7 |
| 3 | @PavanKumar01-meesala | Gold star schema and KPI SQL | #3 | 8–9 |
| 4 | @Lokesh8237 | AWS (Glue, crawler, Athena), orchestration, audit, tests | #4 | 10–11 |
| 5 | @krishnablji | Power BI, KPIs, deck, opening and closing | #5 | 1–3, 12–16 |

Slide numbers are taken from the speaker notes in `docs/ABC_Motors_Team_Presentation.pptx` (16 slides).

---

## Everyone must know (all 5 members)

Any judge can ask anyone. Learn these by heart:

1. **The flow:** S3 raw → Glue job (Bronze → Silver → Gold) → S3 Parquet → Glue crawler → Athena → Power BI.
2. **The numbers after DAY3:**
   - 19 production rows, 15 sales rows;
   - ₹22,059,000 net revenue; 9.7 days average lead time; 4 cars in stock;
   - first-pass yield 25 % on 4 inspected orders.
3. **Re-running a day changes nothing:** 0 inserted, 0 updated, 0 deleted.
4. **Option A:** orders without quality data are "not inspected", not "perfect".
5. **README_Day3 says 14 sales rows; the correct number is 15.**
6. **13 tests pass, and CI runs them on every pull request.**
7. **No keys anywhere:** a temporary AWS login profile, a private encrypted bucket.

If a question is about someone else's part, answer in one line and hand over: "Member 3 built that, over to them."

---

## Member 1: @AzfarMd — Data sources & Bronze ingestion, repo and CI

### Files to learn

| File | What to learn | Open these lines |
|---|---|---|
| `data/landing/DAY1/*.csv` | the 7 Day 1 files and what each row means (137 rows in total) | open each file once |
| `data/landing/DAY2`, `DAY3` | change files: column `operation` (INSERT/UPDATE/DELETE) and `change_timestamp`; read `README_Day2.txt` and `README_Day3.txt` | the README files |
| `data/reference/defect_codes.csv`, `fx_rates.csv` | why we added them: Dim_Defect needs NONE/PAINT, and the currency rule needs a rate | both files |
| `pipeline/bronze.py` | `SOURCES` (line 10): which file goes to which Bronze table; `source_file` (21): finds a file by name, CSV or JSON; `count_file_rows` (32): independent row count; `reader_sql` (40): all columns as text, comma delimiter forced; `land` (48): writes the rows with `_batch_id`, `_source_file`, `_row_num`, `_ingest_ts`, replaces the same batch, logs new columns | lines 10–75 |
| `sql/schema.sql` | the 4 schemas (bronze, silver, gold, audit); helper macros `norm_code`, `norm_vin`, `valid_vin`, `parse_ts`, `parse_date` (lines 10–16); then the table list | lines 1–20 |
| `requirements.txt`, `pytest.ini` | duckdb 2.0.1 (same as Glue), pytest | — |
| `.github/workflows/ci.yml` | the steps: install → compile → pipeline DAY1–3 → 13 tests; runs on every PR | whole file |

### What to say (about 90 seconds)

> "The organisers gave us three days of files. Day 1 is a full load of 7 files, 137 rows. Days 2 and 3 are change
> files where each row says insert, update or delete, with a timestamp. We copy them unchanged to S3 under
> `raw/DAY1`, `raw/DAY2`, `raw/DAY3`. Bronze keeps every column as text, so nothing is lost or changed. It stamps
> each row with the batch, file, row number and load time. We count the file a second way and the counts must
> match. If a file gains a new column, we add it and log it instead of failing. If a row is malformed, the whole day
> stops and rolls back."

### Demo part

Open the S3 console at `abc-motors-dw-632715758784/raw/DAY1..DAY3` and show the files. Then show the GitHub Actions
tab with the 5 green runs.

### Questions to expect

| Question | Answer |
|---|---|
| Why keep Bronze as text? | So a bad value cannot fail the load or be changed silently. Typing happens in Silver, where a bad value is quarantined with a reason. |
| How do you know no rows were lost? | The file is counted independently, and file rows = Bronze rows = duplicates + rejected + valid (in `audit.reconciliation`). |
| What if the same day is loaded twice? | `land` deletes that batch's Bronze rows first, so there are never duplicates. |
| What if a column is added? | It is added to the Bronze table and logged in `audit.schema_change`. There is a test for it. |
| What if a JSON quality file arrives? | `source_file`/`reader_sql` read JSON too. |
| What does CI check? | It compiles all Python, runs the whole pipeline for 3 days, and runs the 13 tests on every pull request. |

### Practise

- [ ] Open each Day 1 file and say what one row means.
- [ ] Explain `land()` line by line.
- [ ] Run `.venv\Scripts\python.exe -m pipeline.run --batch DAY1` and read the `bronze` log lines.

---

## Member 2: @shanmukh00001 — Data quality, Silver and CDC merge

### Files to learn

| File | What to learn | Open these lines |
|---|---|---|
| `pipeline/silver.py` | `ref` (line 22) and `sales` (30) build the typed SELECT with a `_reject_reason`; `CDC_OP` (59) maps INSERT/UPDATE/DELETE to I/U/D; `SOURCES` (61–170): one entry per Silver table, with its keys and every validation rule as `WHEN … THEN 'reason'` (more than 40 rules); `apply` (178–241): the core | lines 59–241 |
| `apply` step by step | 1) build `stg` with a row hash and a duplicate number (185); 2) duplicates and rejects go to `audit.quarantine` (190–193); 3) keep the latest change per key (195–199); 4) count **stale** changes, older than Silver (203–205); 5) **MERGE**: a newer delete sets `is_deleted`, a newer change updates, a new key inserts (208–213); 6) non-CDC tables update only when the hash changed (216–219); 7) the statistics (224–237); 8) the watermark (238–240) | lines 178–241 |
| `sql/schema.sql` | Silver tables (lines 19–60) and the macros you use: `norm_vin`, `valid_vin`, `parse_ts`, `parse_date`, `bad_value` | lines 10–60 |
| `lineage.yaml` | which source column becomes which Silver/Gold column | whole file |

### What to say (about 2 minutes)

> "Silver is where raw text becomes trusted data. We fix what is certain: upper-case VINs, trimmed codes, dates in
> several formats. We quarantine what is not certain, with a reason, for example an invalid VIN, an unknown model,
> completion before start, or net not equal to gross minus discount. Nothing is dropped silently.
> For the daily changes we use a SQL MERGE on the business keys. The rules: the newest change_timestamp wins; an
> older change arriving late is counted as stale and ignored; two changes to the same key in one file keep the
> latest; a delete marks the row as deleted, so we keep the audit trail. Each row has a hash, so loading the same
> day again finds nothing changed: 0, 0, 0. A watermark records the latest change per source."

### Demo part

Show the `audit.reconciliation` table on the Power BI **CDC & Reconciliation** page. The DAY2 sales row shows
2 inserted, 1 updated, 1 deleted. The DAY3 re-run rows show 0/0/0.

### Questions to expect

| Question | Answer |
|---|---|
| What is "stale"? | A change whose `change_timestamp` is older than the version Silver already holds. It is counted and not applied, so late old data can never overwrite newer data. |
| Why not delete the row in Silver? | A soft delete (tombstone) keeps the history for audit. Gold removes the row. A delete for a key not seen yet is kept too, because it may cancel a row in another table (a Day 3 delete of a Day 1 order). |
| How is a re-run idempotent? | MERGE on business keys + MD5 row hash + timestamp comparison, so an identical row is "unchanged". |
| Which rules do you check? | VIN 17 characters and valid format, VIN matches the model's engine/fuel, known plant/dealer/model/defect codes, valid timestamps, completion not before start, no negative units or hours, defect count matches defect code, first-pass with no defects, net = gross − discount, amount sign matches quantity, FX rate exists, no exact duplicates. |
| What do you do with bad rows? | They go to `audit.quarantine` with the reason and the raw record. On the organisers' data: 0 rejects. The test plants bad rows to prove each rule fires. |
| What is the watermark for? | It records the last batch and the latest change time per source, so we can see how far each source has been loaded. |

### Practise

- [ ] Explain `apply()` from line 178 to 241 without notes.
- [ ] Walk through one DAY3 sales row: INV00014 update and INV00010 delete.
- [ ] Explain the difference between `superseded`, `stale` and `unchanged`.

---

## Member 3: @PavanKumar01-meesala — Gold star schema and KPI SQL

### Files to learn

| File | What to learn | Open these lines |
|---|---|---|
| `pipeline/gold.py` | `DIMENSIONS` (line 12): each dimension's key, business key, attributes and source; `SPECIAL_MEMBERS` (24): Unknown −1 for every dimension, and No Defect 0; `FACT_PRODUCTION` (34–51): a Day 2/3 change overrides the Day 1 order, a tombstone removes it, `is_inspected` (Option A), cycle time; `FACT_SALES` (53–66): converted to INR, net = gross − discount; `upsert_dimension` (80): SCD type 1 update + insert with new keys; `merge_fact` (92): MERGE insert / update if hash changed / delete if gone; `build` (106) | whole file (113 lines) |
| `sql/schema.sql` | Gold tables (lines 63–92): column types and keys | lines 63–92 |
| `sql/kpi_views.sql` | the 5 KPI views: `v_kpi_production` (4), `v_kpi_sales` (24), `v_lead_time` (39), `v_inventory_aging` (53), `v_kpi_summary` (67) | whole file |

### What to say (about 2 minutes)

> "Gold is the star schema the brief asks for: exactly 5 dimensions (date, vehicle, plant, dealer, defect) and 2
> facts (production and sales). Every dimension has integer surrogate keys that never change, and an Unknown member
> with key minus 1. If a sale arrives before its dealer, it still loads against Unknown and is re-linked when the
> dealer arrives. Fact_Production takes the Day 1 order and lets a Day 2 or 3 change override it. A delete removes
> it. Only completed orders are counted. Orders without quality data are marked not inspected, so the quality KPIs
> use only the 4 inspected orders. Facts load with MERGE, so after Day 3 we have 19 production rows and 15 sales
> rows. The organisers' README says 14, but their own numbers give 15."

### Demo part

In Athena run `SELECT count(*) FROM abc_motors_dw.fact_sales` (15) and `SELECT * FROM abc_motors_dw.v_kpi_summary`.

### Questions to expect

| Question | Answer |
|---|---|
| Why surrogate keys? | They are stable and small, independent of source codes, and allow an Unknown member. |
| What is the −1 member? | A placeholder, so a fact is never lost when its dimension row is missing. A Gold check counts how many facts use it. |
| SCD type? | Type 1: changes overwrite. Type 2 for dealers is planned. |
| Why is FPY only 25 %? | Only 4 orders have quality data and 3 of them have paint defects. We refuse to call the other 15 perfect. |
| How is lead time calculated? | Invoice date minus production completion date, for each sold VIN. The average is 9.7 days. |
| Why 15 sales rows and not 14? | 13 + 2 − 1 (DAY2) + 2 − 1 (DAY3) = 15. |
| How is a deleted order removed from Gold? | The fact source excludes tombstones, and `merge_fact` deletes rows that are no longer in the source (`WHEN NOT MATCHED BY SOURCE THEN DELETE`). |

### Practise

- [ ] Draw the star schema from memory: 5 dimensions around 2 facts, and their keys.
- [ ] Explain `FACT_PRODUCTION` line by line, especially the `WHERE` clause and `is_inspected`.
- [ ] Calculate FPY, defects per 100 and lead time by hand from the KPI table.

---

## Member 4: @Lokesh8237 — AWS cloud platform, orchestration, audit and tests

### Files to learn

| File | What to learn | Open these lines |
|---|---|---|
| `scripts/glue_etl.py` | 1) download the code zip, the day's raw files, the reference files and `state/carmfg.duckdb` (lines 55–69); 2) `run_batch` in one transaction, then write Silver and audit tables as Parquet, one folder per table (74–88); 3) always upload the state; upload the data only on success (90–98) | whole file (98 lines) |
| `scripts/run_glue_batch.sh` | starts `abc-motors-etl` with `--batch DAYn` and waits for SUCCEEDED | whole file |
| `scripts/athena_views.sh` + `sql/athena_kpi_views.sql` | creates the 5 KPI views in Athena (`CREATE OR REPLACE VIEW`, so it can be re-run) | both files |
| `pipeline/run.py` | `connect` (line 22); `run_batch` (29–78): `BEGIN TRANSACTION` → Bronze → Silver → Gold → KPI views → Gold checks → COMMIT, or ROLLBACK + FAILED log; `main` (81): `--batch` | lines 22–103 |
| `pipeline/audit.py` | `log_step` (10): run log; `record_source` (15): one reconciliation row per run and source; `GOLD_CHECKS` (34): the 9 Silver-to-Gold checks, money compared to the paisa (`TOLERANCE` 0.005); `reconcile_gold` (61); `profile` (85) | whole file |
| `pipeline/export.py` | `publish` (19): Parquet for Gold, CSVs for KPIs and audit, the run report, Athena DDL | whole file |
| `tests/test_pipeline.py` | fixture `env` (48): clean run of DAY1–3; fixture `bad` (132): planted problems; the 13 tests (lines 66–184) | whole file |

### What to say (about 2–3 minutes)

> "Everything runs on AWS. The raw files sit in S3. A Glue job, abc-motors-etl, processes one day per run. It
> downloads our code, that day's files and the warehouse state from S3. It runs Bronze, Silver and Gold inside one
> transaction, so if anything fails, including a reconciliation check, the whole day rolls back and is logged as
> FAILED. On success it uploads the state and the Parquet tables. A Glue crawler turns each folder into an Athena
> table in abc_motors_dw, and our KPI views sit on top. Every run is logged in CloudWatch. We prove the numbers
> two ways: source-to-Silver counts per file, and 9 Silver-to-Gold checks per day. All of it is tested by 13
> automated tests that run on every pull request."

### Demo part (the live AWS part)

1. Run `bash scripts/run_glue_batch.sh DAY3` (Git Bash, after `aws login --profile hackathon`), or start the job in the
   Glue console with `--batch DAY3`. It takes about 1 minute. The log shows 0 inserted / 0 updated / 0 deleted.
2. Run the crawler `abc-motors-crawler`.
3. In Athena: `SELECT * FROM abc_motors_dw.v_kpi_summary`. The numbers match the slides.

### Questions to expect

| Question | Answer |
|---|---|
| Why Glue and not EC2 or Lambda? | Serverless: no machine to manage, pay per run, built-in logging, IAM role. Lambda limits (time, packages) don't suit an ETL job. |
| Why DuckDB in Glue and not Spark? | Small data: full SQL MERGE and transactions with no cluster start-up. The same code is tested locally. At scale, Spark with Iceberg in Glue. |
| How does Day 2 know about Day 1? | The warehouse state file is downloaded from S3 at the start and uploaded at the end of every run. |
| What if the job fails halfway? | The transaction rolls back. The state is still uploaded with the FAILED row in the run log. No data folders are uploaded. |
| How would you schedule it? | A Glue trigger or EventBridge rule once a day, with an SNS e-mail on failure. Planned, not built. |
| How is it secured? | No keys: a temporary login profile; a private encrypted bucket; the job runs under an IAM role. |
| What do the tests cover? | The organisers' counts per day, idempotency, deletes, Option A, outputs, quarantine rules, schema evolution, late dimension, rollback, malformed CSV. |

### Practise

- [ ] Run one Glue batch yourself and read its CloudWatch log.
- [ ] Explain `run_batch` and why the checks run *before* COMMIT.
- [ ] Run `.venv\Scripts\python.exe -m pytest -q` and say in one line what each test proves.

---

## Member 5: @krishnablji — Power BI, KPIs, deck, opening and closing

### Files to learn

| File | What to learn | Open these lines |
|---|---|---|
| `powerbi/ABC_Motors.pbip` | open it in Power BI Desktop and press Refresh | — |
| `powerbi/build_pbip.py` | `CONN` (line 16): DSN `Athena_HCL` + Athena results location; `TABLES` (20): the 12 tables and their column types; `MEASURES` (56–87): DAX for each KPI (FPY and defects use `is_inspected`); `RELS` (88): 7 relationships; `PAGES` (165–222): the 4 pages and their visuals; `build` (229) writes the project | lines 16–222 |
| `sql/kpi_views.sql` | the KPI formulas (the Power BI measures use the same formulas) | whole file |
| `docs/ABC_Motors_Team_Presentation.pptx` | the whole story and your slides (1–3, 12–16) | the speaker notes |
| `docs/Judge_Guide.pdf` | demo order, timing and Q&A for everyone | whole file |
| `README.md` | how to run everything, team table | whole file |

### What to say (opening, about 1.5 minutes)

> "ABC Motors builds cars in Chennai and Pune and sells them through three dealers. Its production and sales data
> come as separate files with daily changes, so nobody can see quality, revenue or how long cars wait. We built a
> warehouse on AWS that loads each day safely, keeps one correct version of every record, and shows the KPIs in
> Power BI, all reconciled back to the source files. Member 1 brings in the files, Member 2 cleans them, Member 3
> builds the star schema, Member 4 runs it on AWS, and I'll show the dashboard."

### What to say (dashboard, about 2 minutes)

> "Power BI reads Athena directly through ODBC, with no copy of the data. Overview: 19 cars built, 15 sold,
> ₹2.2 crore net revenue, 3 % discount, 9.7 days from build to sale, 4 cars in stock. Production & Quality: Pune
> built 10 and Chennai 9; all 5 defects are paint defects at Chennai. Sales: revenue by region and by month.
> The last page shows the incremental loading itself: what each day inserted, updated and deleted, the 27 Gold checks
> all passing, and the watermarks."

### Demo part

Open `ABC_Motors.pbip` → **Refresh** → go through the 4 pages: Overview, Production & Quality, Sales & Lead Time,
CDC & Reconciliation. Close with the summary slide and next steps.

### Questions to expect

| Question | Answer |
|---|---|
| How does Power BI get the data? | ODBC DSN `Athena_HCL` → Athena → Parquet in S3. The login uses the AWS profile; no password is stored. |
| Import or DirectQuery? | Import, refreshed on demand (the data is small). DirectQuery is possible through the same DSN. |
| Why is the report a PBIP? | It is text (PBIR + TMDL), so it can live in git, be reviewed, and be rebuilt by `build_pbip.py`. |
| Why is FPY 25 %? | Only 4 orders were inspected, and 3 had paint defects (Option A). |
| What is next? | Daily schedule + SNS alerts, quality data for every order, dealer history (SCD2), partitioned Parquet/Iceberg at scale. |

### Practise

- [ ] Refresh the report and read every KPI card aloud with its meaning.
- [ ] Rehearse the opening and closing within time.
- [ ] Explain one DAX measure (First Pass Yield %) and why it filters `is_inspected`.

---

## Rehearsal order (about 12 minutes + questions)

| Time | Who | Part |
|---|---|---|
| 0:00 | @krishnablji | problem, goal, architecture, team |
| 1:30 | @AzfarMd | data, S3 raw, Bronze |
| 3:00 | @shanmukh00001 | Silver, quarantine, CDC rules |
| 4:30 | @PavanKumar01-meesala | star schema, Athena counts |
| 6:00 | @Lokesh8237 | live Glue run of DAY3, crawler, Athena KPI view |
| 9:00 | @krishnablji | Power BI 4 pages |
| 11:00 | @krishnablji | summary and next steps |

**Before the demo:**

- Run `aws login --profile hackathon`.
- Open the S3, Glue and Athena consoles in browser tabs.
- Open the `.pbip` and refresh it once.
- Keep `docs/ABC_Motors_Team_Presentation.pdf` open as a backup if the network fails.
