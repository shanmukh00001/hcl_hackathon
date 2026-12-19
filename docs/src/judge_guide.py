"""Build docs/Judge_Guide.pdf: what to say to the judges, the full overview, evidence, demo script, Q&A and contributions.

Run:  python docs/src/judge_guide.py      (writes docs/src/judge_guide.html, then prints it to PDF with Microsoft Edge)
MEMBERS below holds each member's GitHub username.
"""
import html
import subprocess
import time
from pathlib import Path

SRC = Path(__file__).resolve().parent
DOCS = SRC.parent
MEMBERS = {  # member number -> GitHub username
    1: "@AzfarMd", 2: "@shanmukh00001", 3: "@PavanKumar01-meesala", 4: "@Lokesh8237", 5: "@krishnablji",
}
ROLE = {1: "Data sources & ingestion", 2: "Data quality & Silver", 3: "Gold star schema", 4: "AWS cloud platform",
        5: "Power BI & KPIs"}
BUCKET = "abc-motors-dw-632715758784"
BT, B, PL = "built & tested", "built", "planned"


def m(n):
    return f"{MEMBERS[n]} ({ROLE[n]})"


def table(head, rows, cls=""):  # HTML table; status words get their colour
    h = "".join(f"<th>{html.escape(c)}</th>" for c in head)
    body = ""
    for r in rows:
        cells = []
        for c in r:
            c = str(c)
            tag = {BT: "ok", B: "b", PL: "pl"}.get(c)
            cells.append(f'<td class="{tag}">{html.escape(c)}</td>' if tag else f"<td>{c}</td>")
        body += "<tr>" + "".join(cells) + "</tr>"
    return f'<table class="{cls}"><tr>{h}</tr>{body}</table>'


def ul(items):
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def flow(steps):  # the architecture boxes and arrows
    out = []
    for i, (t, s) in enumerate(steps):
        out.append(f'<div class="box"><b>{t}</b><span>{s}</span></div>')
        if i < len(steps) - 1:
            out.append('<div class="arr">&#8594;</div>')
    return '<div class="flow">' + "".join(out) + "</div>"


S = []  # sections

S.append(f"""
<h1>ABC Motors Cloud Manufacturing &amp; Sales Data Warehouse</h1>
<p class="sub">Judge guide: what we built, how to explain it, the proof, the demo, likely questions, and who did what.
Every claim is labelled <span class="ok tag">{BT}</span> (run and verified), <span class="b tag">{B}</span> (exists, not separately tested)
or <span class="pl tag">{PL}</span> (not built).</p>
<div class="pitch"><b>The one-sentence pitch.</b> We take the organisers' raw factory and dealer files, land them untouched in Amazon S3,
clean and validate them with an AWS Glue job, apply every daily insert, update and delete safely, publish a star schema of
5 dimensions and 2 facts, query it with Athena, and show 10 business KPIs plus a full audit page in Power BI.
Every number reconciles back to the source file, and re-running a day changes nothing.</div>
<h2>1. The 60-second overview (say this first)</h2>
<ol>
<li><b>Problem:</b> ABC Motors' production and sales data arrive as separate files with daily changes; nobody can answer
"which plant has the most defects" or "how long does a car wait before it is sold".</li>
<li><b>Data:</b> Day 1 is a full load of 7 files (calendar, 2 plants, 3 dealers, 4 models, 20 vehicles, 20 production orders,
13 invoices = 137 rows). Day 2 and Day 3 each bring 2 change files (production and sales) where each row says INSERT, UPDATE or DELETE.</li>
<li><b>Architecture:</b> S3 raw &#8594; AWS Glue job (Bronze &#8594; Silver &#8594; Gold) &#8594; Parquet in S3 &#8594; Glue crawler &#8594;
Athena views &#8594; Power BI.</li>
<li><b>Result:</b> after Day 3 the warehouse holds 19 production rows and 15 sales rows; INR 2.21 crore net revenue; 25% first-pass
yield on the 4 inspected orders; average 9.7 days from build to sale; 4 cars in stock.</li>
<li><b>Proof:</b> 13 automated tests pass; every source check and 27/27 gold checks pass; Athena and Power BI show exactly the local numbers;
re-running Day 3 gives 0 inserts, 0 updates, 0 deletes.</li>
<li><b>One finding:</b> the organisers' README for Day 3 says 14 sales rows; the correct count is 15 (13 + 2 &#8722; 1 + 2 &#8722; 1). Our
reconciliation caught it.</li>
</ol>
""")

S.append(f"""
<h2>2. Architecture</h2>
{flow([("Raw files", "organisers' CSVs<br>DAY1, DAY2, DAY3"), ("Amazon S3", f"raw/DAYn/<br>unchanged"),
       ("AWS Glue job", "abc-motors-etl<br>Python + DuckDB"), ("Amazon S3", "silver/ gold/ audit/<br>Parquet"),
       ("Glue crawler", "23 tables in<br>abc_motors_dw"), ("Amazon Athena", "5 KPI views<br>serverless SQL"),
       ("Power BI", "4 pages via<br>Athena ODBC")])}
<p>Medallion design: <b>Bronze</b> = every row as received, as text, stamped with batch, file, row number and load time;
<b>Silver</b> = typed, validated, de-duplicated, with changes merged; <b>Gold</b> = star schema ready for reporting.</p>
{table(["Component", "What it is", "Status"], [
    ["S3 bucket", f"<code>{BUCKET}</code>, region ap-southeast-2; public access blocked; encrypted (SSE-S3)", BT],
    ["Glue job", "<code>abc-motors-etl</code>, Glue 5.0 (Python 3.11), 2 &#215; G.1X, runs one day per run: <code>--batch DAY2</code>", BT],
    ["Warehouse state", "DuckDB file saved to <code>state/carmfg.duckdb</code> after every run, so the next day continues from it", BT],
    ["Glue crawler", "<code>abc-motors-crawler</code>: one table per folder (10 silver, 7 gold, 6 audit)", BT],
    ["Athena", "database <code>abc_motors_dw</code>; views v_kpi_production, v_kpi_sales, v_lead_time, v_inventory_aging, v_kpi_summary", BT],
    ["Power BI", "<code>powerbi/ABC_Motors.pbip</code>: 12 tables, 7 relationships, 10 KPI measures, 4 pages; DSN Athena_HCL", BT],
    ["Logs", "CloudWatch <code>/aws-glue/jobs/output</code> for every run", BT],
    ["Daily schedule + failure e-mail", "Glue trigger / EventBridge + SNS", PL],
])}
<p><b>Why these choices.</b> S3 is cheap and durable; Glue runs our tested Python without a server to manage (EC2 was the alternative);
Athena queries Parquet in place and charges per query (Redshift would cost more to keep running); the same pipeline code runs on a
laptop and in Glue, so every local test is also a test of the cloud job.</p>
""")

S.append(f"""
<h2>3. The data and our assumptions</h2>
{table(["Batch", "Files", "Rows", "What it means"], [
    ["DAY1", "calendar, plant_master, dealer_master, model_catalog, vehicle_master, production_orders_cdc, dealer_sales", "137",
     "full load; 18 of 20 orders completed, 2 in progress"],
    ["DAY2", "fact_production_day2_incremental, fact_sales_day2_incremental", "3 + 4", "after-images: INSERT / UPDATE / DELETE"],
    ["DAY3", "fact_production_day3_incremental, fact_sales_day3_incremental", "3 + 4", "same; includes deletes of Day 1 rows"],
    ["reference (ours)", "defect_codes.csv (NONE, PAINT), fx_rates.csv (INR = 1)", "3", "not supplied; needed for Dim_Defect and currency rule"],
])}
<b>Assumptions (state them openly):</b>
{ul(["Quality data exists only in the Day 2/3 change files (4 orders). The 15 Day 1 orders that never changed have <b>no</b> quality data, so we mark them <b>not inspected</b> (defect key &#8722;1) instead of counting them as perfect. First-pass yield, defects per 100 and rework per vehicle use inspected orders only (&#8220;Option A&#8221;).",
     "Only COMPLETED production orders become Fact_Production rows; in-progress orders stay in Silver.",
     "A DELETE removes the row from Gold (soft delete in Silver keeps the audit trail).",
     "All sales are in INR; the FX table still exists so another currency would be converted or rejected, never silently summed.",
     "No quality-inspection JSON file was supplied; the Bronze reader supports JSON if it arrives."])}
""")

S.append(f"""
<h2>4. Layer by layer</h2>
<h3>Bronze ({m(1)})</h3>
{ul(["Every file is read with every column as text, so nothing is changed or lost on the way in.",
     "Audit columns on every row: <code>_batch_id</code>, <code>_source_file</code>, <code>_row_num</code>, <code>_ingest_ts</code>.",
     "Independent row count of the file (not through DuckDB) must equal the Bronze count.",
     "Re-loading a day replaces that day's Bronze rows: no duplicates.",
     "Schema evolution: a new column is added and logged in <code>audit.schema_change</code> instead of crashing (tested with a planted <code>color</code> column).",
     "A malformed CSV row stops the batch (tested): DuckDB is forced to the comma delimiter so it cannot silently read a broken file as one column."])}
<h3>Silver ({m(2)})</h3>
{table(["Rule", "Fixed automatically", "Rejected to audit.quarantine with a reason"], [
    ["VIN", "upper-case, trim", "not 17 characters, missing, unknown model; engine/fuel not matching the model"],
    ["Codes (plant, dealer, model, defect, currency)", "case and spaces", "unknown code"],
    ["Timestamps and dates", "several formats parsed to TIMESTAMP / DATE", "unparseable, completion before start"],
    ["Production", "status text normalised", "negative units, defect count not matching the defect code, first-pass with defects"],
    ["Sales", "&#8212;", "net &#8800; gross &#8722; discount, amount sign not matching quantity, no FX rate, quantity 0, bad date"],
    ["All files", "&#8212;", "exact duplicate rows"],
])}
<p><b>Daily changes (CDC):</b> SQL MERGE on the business keys (order + VIN, invoice + line). A change is applied only if its
<code>change_timestamp</code> is newer than what Silver holds; an older change is counted as <b>stale</b> and ignored; two changes
to the same key in one file keep the latest; a delete marks the row <code>is_deleted</code>. A row-hash means an identical
re-load counts as &#8220;unchanged&#8221;, which is why re-runs show 0/0/0. A watermark per source records the last batch and
latest change time (<code>audit.watermark</code>).</p>
<h3>Gold ({m(3)})</h3>
{table(["Table", "Key", "Rows after Day 3", "Notes"], [
    ["Dim_Date", "date_key yyyymmdd", "75", "from the supplied calendar, validated against full_date"],
    ["Dim_Vehicle", "vehicle_key", "21 (20 + Unknown)", "VIN, model, variant, engine, fuel, model year"],
    ["Dim_Plant", "plant_key", "3 (2 + Unknown)", "Chennai, Pune; capacity"],
    ["Dim_Dealer", "dealer_key", "4 (3 + Unknown)", "South, West, North"],
    ["Dim_Defect", "defect_key", "3 (Unknown &#8722;1, NONE 0, PAINT)", "&#8722;1 = not inspected"],
    ["Fact_Production", "order + VIN", "18 &#8594; 20 &#8594; 19", "units, actual/standard/rework hours, defects, first-pass flag, cycle time, is_inspected"],
    ["Fact_Sales", "invoice + line", "13 &#8594; 14 &#8594; 15", "units, gross, discount, net (INR), currency, FX rate"],
])}
{ul(["Surrogate keys never change; every dimension has an Unknown member (key &#8722;1) so a fact that arrives before its dimension is still loaded, then re-linked when the dimension arrives (late-arriving back-fill, tested with a dealer that appears a day late).",
     "SCD type 1: changed attributes overwrite.",
     "Each batch is one transaction: any failure rolls back everything and logs FAILED (tested)."])}
""")

S.append(f"""
<h2>5. KPIs (formulas from the brief, values after Day 3)</h2>
{table(["KPI", "Formula", "Value"], [
    ["Production volume", "SUM(units_produced)", "19"],
    ["Avg manufacturing hours", "SUM(actual_hours) / SUM(units_produced), units &gt; 0", "17.13 h"],
    ["First-pass yield", "SUM(first_pass_flag) / COUNT(inspected orders)", "25.0 % (1 of 4)"],
    ["Defects per 100 vehicles", "100 &#215; SUM(defect_count) / SUM(inspected units)", "125.0 (5 defects / 4)"],
    ["Rework hours per vehicle", "SUM(rework_hours) / SUM(inspected units)", "1.88 h"],
    ["Total vehicles sold", "SUM(units_sold)", "15"],
    ["Net revenue", "SUM(net_sales_amount)", "INR 22,059,000"],
    ["Average selling price", "net / units for positive sales", "INR 1,470,600"],
    ["Discount rate", "100 &#215; SUM(discount) / SUM(gross)", "3.04 %"],
    ["Production-to-sale lead time", "invoice date &#8722; completion date per sold VIN", "9.7 days"],
    ["Extra: inventory aging", "built, not sold, days in stock", "4 cars"],
    ["Extra: sales realization, cycle time", "in v_kpi_sales / Fact_Production", "available"],
])}
<p>By plant: Pune 10 cars at 16.5 h each; Chennai 9 cars at 17.8 h, and all 5 recorded defects (paint, on 3 orders) are at Chennai.
Top dealer: Metro Auto Chennai, INR 85.5 lakh. The quality KPIs are indicative: they rest on 4 inspected orders.</p>
""")

S.append(f"""
<h2>6. Incremental loading and reconciliation: the evidence</h2>
{table(["Batch", "Production (Gold) ins / upd / del", "Sales (Gold) ins / upd / del", "Production rows", "Sales rows", "Net revenue INR"], [
    ["DAY1", "18 / 0 / 0", "13 / 0 / 0", "18", "13", "18,478,500"],
    ["DAY2", "2 / 1 / 0", "2 / 1 / 1", "20", "14", "20,376,000"],
    ["DAY3", "0 / 2 / 1", "2 / 1 / 1", "19", "15", "22,059,000"],
    ["DAY3 again", "0 / 0 / 0", "0 / 0 / 0", "19", "15", "22,059,000"],
], "num")}
{ul(["These match the organisers' expected counts in README_Day2/Day3, except their final sales total (14), which is arithmetically 15.",
     "<b>Source-to-Silver</b> (audit.reconciliation, one row per run and source): rows in file = Bronze rows = duplicates + rejected + valid, plus inserted / updated / deleted / stale / unchanged. All PASS (17 rows for DAY1&#8211;3, plus one row per source for each re-run).",
     "<b>Silver-to-Gold</b> (audit.gold_reconciliation, 9 checks per day): production rows and units, sales rows, net INR total and per currency, fact keys without a dimension row, unknown dealer/vehicle keys, sales before production (warning). 27/27 PASS.",
     "<b>Run log</b> (audit.etl_run): every run with status, rows, start/end and error text.",
     "<b>Exceptions</b> (audit.quarantine): every rejected row with its reason and the raw record. 0 on the organisers' data; the planted-problem test shows each rule firing.",
     "All of it is on the Power BI page &#8220;CDC &amp; Reconciliation&#8221;."])}
""")

S.append(f"""
<h2>7. Brief checklist: where each requirement is</h2>
{table(["Requirement (from the brief)", "Where", "Status"], [
    ["Profile identifiers, orders, sales, relationships", "audit.profile &#8594; output/profile, run report", BT],
    ["Standardise VIN, model, plant, dealer, currency, timestamps, defect codes", "pipeline/silver.py", BT],
    ["Quarantine invalid and duplicate records", "audit.quarantine (tested with planted rows)", BT],
    ["Land batch files and CDC extracts in Bronze", "pipeline/bronze.py, S3 raw/", BT],
    ["Deduplicate, conform dimensions in Silver", "pipeline/silver.py", BT],
    ["Publish facts and dimensions in Gold (5 + 2)", "pipeline/gold.py", BT],
    ["Cycle time, first-pass yield, defect rate, sales realization, inventory aging", "Fact_Production, KPI views", BT],
    ["Orchestration", "one Glue run per day (manual start); daily trigger", PL],
    ["Logging", "audit.etl_run + CloudWatch", BT],
    ["Schema evolution", "audit.schema_change (tested)", BT],
    ["Idempotent MERGE / upserts", "silver.apply, gold.merge_fact (re-run = 0/0/0, tested)", BT],
    ["Data lineage", "lineage.yaml + batch/file/line on every Bronze row", B],
    ["Source-to-target reconciliation", "audit.reconciliation, audit.gold_reconciliation", BT],
    ["VIN unique, 17 chars; order/VIN unique", "Silver rules + Gold key", BT],
    ["Net = gross &#8722; discount; standard currency + FX policy", "Silver rule + fx_rate", BT],
    ["Returns negative, cancellations distinct", "negative quantity allowed when amounts are negative too; DELETE = cancellation; ASP uses positive sales only; no returns in the data", B],
    ["Day-over-day CDC counts incl. quarantined, by source and date", "audit.reconciliation + Power BI page", BT],
    ["Production and sales reconciliation (counts and money, by currency)", "gold checks", BT],
    ["Sales reconciliation by invoice date", "not split by date (totals and currency only)", PL],
    ["Late-arriving dimensions: unknown keys, back-fill", "Unknown members + back-fill (tested)", BT],
    ["Watermarks, audit columns, exception logs", "audit.watermark, Bronze columns, quarantine", BT],
    ["Security: no keys in code, private encrypted bucket, IAM role", "keyless AWS login profile; bucket settings; Glue role", BT],
    ["Least-privilege IAM, S3 versioning, SNS alerts", "&#8212;", PL],
])}
""")

S.append(f"""
<h2>8. Testing</h2>
<p><code>python -m pytest</code> runs 13 tests in about 11 seconds, locally and in GitHub Actions on every pull request.</p>
{table(["Test", "What it proves"], [
    ["each batch matches the organisers' reconciliation (&#215;3)", "row counts and money after DAY1, DAY2, DAY3"],
    ["gold is exactly five dimensions and two facts", "the brief's star schema"],
    ["every source row is accounted for", "file = Bronze = dup + rejected + valid; 0 rejects on clean data"],
    ["re-running a batch or reloading the older snapshot changes nothing", "idempotency; DAY1 reload = 3 stale; re-run keeps earlier CDC counts"],
    ["deletes remove facts and return vehicles to stock", "CDC delete handling"],
    ["orders without quality data are not inspected", "Option A: 4 inspected, FPY 25 %, defects 125"],
    ["outputs exist", "Parquet, KPI CSVs, audit CSVs, run report"],
    ["planted problems are quarantined with reasons", "bad VIN, duplicate, fuel mismatch, net mismatch; lowercase VIN fixed"],
    ["new column is logged and late dealer is back-filled", "schema evolution; late-arriving dimension"],
    ["failed batch rolls back and is logged", "one transaction per day; FAILED in run log"],
    ["malformed CSV row fails the batch", "no silent mis-parse"],
])}
""")

S.append(f"""
<h2>9. Demo script for the judges (about 12 minutes)</h2>
{table(["Time", "Who", "Show", "Say"], [
    ["0:00", MEMBERS[5], "slide 1&#8211;3", "problem, goal, architecture in one picture; who explains which part"],
    ["1:30", MEMBERS[1], f"S3 console: <code>{BUCKET}/raw/DAY1..3</code>", "the organisers' files, unchanged; Bronze keeps every row as text with its file and line"],
    ["3:00", MEMBERS[2], "slides 6&#8211;7; quarantine and reconciliation tables", "fix what is certain, quarantine what is not; newer change wins, older is stale"],
    ["4:30", MEMBERS[3], "slides 8&#8211;9; Athena: <code>SELECT count(*) FROM abc_motors_dw.fact_sales</code>", "5 dims + 2 facts; Unknown members; 15 not 14"],
    ["6:00", MEMBERS[4], "Glue console: run <code>abc-motors-etl</code> with <code>--batch DAY3</code> (or <code>scripts/run_glue_batch.sh DAY3</code>)", "re-run: 0 inserted / 0 updated / 0 deleted; CloudWatch log; state saved to S3"],
    ["8:00", MEMBERS[4], "Glue crawler run, then Athena <code>SELECT * FROM v_kpi_summary</code>", "same numbers as local; serverless SQL"],
    ["9:00", MEMBERS[5], "Power BI: Refresh; pages Overview, Production &amp; Quality, Sales &amp; Lead Time, CDC &amp; Reconciliation", "10 KPIs; the new DAY3 re-run row with 0/0/0; 27/27 checks"],
    ["11:00", MEMBERS[5], "slides 14&#8211;15", "summary, what is planned next"],
])}
<p><b>Before the demo:</b> run <code>aws login --profile hackathon</code>; open Power BI with <code>powerbi/ABC_Motors.pbip</code> and refresh once;
open the S3, Glue and Athena consoles in tabs; keep <code>docs/ABC_Motors_Team_Presentation.pdf</code> as a backup if the network fails.</p>
""")

S.append(f"""
<h2>10. Questions the judges may ask</h2>
{table(["Question", "Answer"], [
    ["Why DuckDB inside Glue and not Spark?", "The data is small; DuckDB gives full SQL MERGE and transactions with no cluster start-up. The same SQL moves to Spark/Iceberg in Glue for large volumes (future scope)."],
    ["How do you make re-runs safe?", "MERGE on business keys + row hash + change timestamp; one transaction per day; re-run = 0/0/0 (shown live)."],
    ["What if an old change arrives late?", "It is older than what Silver holds, so it is counted as stale and not applied."],
    ["What if a sale arrives before its dealer?", "It gets dealer key &#8722;1 (Unknown) and is re-linked when the dealer arrives; a gold check counts unknown keys."],
    ["Why is first-pass yield only 25 %?", "Only 4 orders have quality data; 3 have paint defects. We refuse to treat the other 15 as defect-free."],
    ["Why 15 sales rows when the README says 14?", "13 + 2 &#8722; 1 + 2 &#8722; 1 = 15; the README's own Day 3 counts give 15."],
    ["How is it secured?", "No keys anywhere: temporary AWS login profile; bucket private and encrypted; Glue runs under an IAM role; Power BI uses an ODBC DSN with that profile, no stored password."],
    ["How would you schedule it?", "A Glue trigger or EventBridge rule per day, SNS e-mail on failure (planned)."],
    ["How do you know numbers are right?", "Independent file counts, 9 gold checks per day, and Athena = local = Power BI."],
    ["What about returns or other currencies?", "Deletes are handled; ASP excludes non-positive sales; non-INR rows convert through fx_rate or are rejected if no rate."],
])}
""")

contrib = [
    [m(1), "Explored the organisers' files; S3 raw landing; Bronze reader, audit columns, independent counts, schema evolution; repo set-up and CI", "data/, pipeline/bronze.py, sql/schema.sql, requirements.txt, pytest.ini, .github/workflows/ci.yml", "PR 1"],
    [m(2), "Cleaning and validation rules, quarantine, CDC MERGE with stale/latest-wins, watermarks, lineage", "pipeline/silver.py, lineage.yaml", "PR 2"],
    [m(3), "Star schema: 5 dimensions, 2 facts, surrogate and Unknown keys, late back-fill, KPI SQL views", "pipeline/gold.py, sql/kpi_views.sql", "PR 3"],
    [m(4), "Run orchestration and transaction, audit and reconciliation, exports; Glue job, crawler, Athena views; tests", "pipeline/run.py, audit.py, export.py, scripts/, sql/athena_kpi_views.sql, tests/", "PR 4"],
    [m(5), "Power BI model and 4 pages, KPI measures, deck, judge guide, README", "powerbi/, docs/, README.md", "PR 5"],
]
S.append(f"""
<h2>11. Team contributions</h2>
{table(["Member", "Contribution", "Files in the repository", "GitHub"], contrib)}
<p>The repository <code>github.com/shanmukh00001/hcl_hackathon</code> is built from these five pull requests, merged in order 1 &#8594; 5;
each touches only its own files, so there are no merge conflicts, and CI (compile + 13 tests) runs on each one.</p>
<h2>12. Limitations and what comes next</h2>
{ul(["Next: daily schedule + SNS failure alert; IAM role limited to this bucket; S3 versioning.",
     "Later: a quality-inspection feed for every order; dealer history (SCD type 2); sales reconciliation by invoice date.",
     "At scale: partition Parquet by date, Iceberg tables for MERGE, Spark transforms in Glue."])}
<h2>13. How to run it</h2>
<pre>python -m venv .venv &amp;&amp; .venv\\Scripts\\pip install -r requirements.txt
python -m pipeline.run                 # all days locally: DAY1, DAY2, DAY3
python -m pipeline.run --batch DAY3    # one day (re-run = no change)
python -m pytest                       # 13 tests
bash scripts/run_glue_batch.sh DAY3    # same pipeline on AWS Glue (profile: hackathon)
python powerbi/build_pbip.py           # regenerate the Power BI project, then open ABC_Motors.pbip and Refresh</pre>
""")

CSS = """
@page { size: A4; margin: 14mm 13mm; }
body { font-family: Calibri, Arial, sans-serif; font-size: 10.5pt; color: #1b1f24; line-height: 1.35; }
h1 { font-size: 21pt; margin: 0 0 4px; color: #1f2a36; } h2 { font-size: 14pt; color: #c8102e; margin: 16px 0 6px; page-break-after: avoid; }
h3 { font-size: 11.5pt; color: #2f6f8f; margin: 10px 0 4px; } .sub { color: #5f6b7a; margin: 0 0 8px; }
.pitch { background: #1f2a36; color: #fff; padding: 9px 12px; border-radius: 6px; }
table { border-collapse: collapse; width: 100%; margin: 6px 0; page-break-inside: auto; } tr { page-break-inside: avoid; }
th { background: #1f2a36; color: #fff; text-align: left; padding: 4px 6px; font-size: 9.5pt; }
td { border: 1px solid #c9ced6; padding: 3px 6px; vertical-align: top; font-size: 9.5pt; }
td.ok, .tag.ok { color: #2e7d4f; font-weight: bold; } td.b, .tag.b { color: #2f6f8f; font-weight: bold; } td.pl, .tag.pl { color: #c98a12; font-weight: bold; }
.tag { padding: 0 3px; } code { font-family: Consolas, monospace; font-size: 9pt; background: #f2f4f7; padding: 0 2px; }
pre { background: #f2f4f7; padding: 8px; font-size: 9pt; }
.flow { display: flex; align-items: stretch; gap: 4px; margin: 6px 0; }
.box { flex: 1; background: #f2f4f7; border-radius: 6px; padding: 6px; text-align: center; font-size: 9pt; }
.box b { display: block; color: #1f2a36; font-size: 9.5pt; } .box span { color: #5f6b7a; }
.arr { align-self: center; color: #5f6b7a; font-size: 13pt; } ul, ol { margin: 4px 0 4px 18px; padding: 0; }
"""


def main():  # write the HTML, then print it to PDF with Edge
    out = SRC / "judge_guide.html"
    out.write_text(f"<!doctype html><html><head><meta charset='utf-8'><title>ABC Motors judge guide</title><style>{CSS}</style>"
                   f"</head><body>{''.join(S)}</body></html>", encoding="utf-8")
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    pdf = DOCS / "Judge_Guide.pdf"
    prof = Path.home() / "AppData" / "Local" / "Temp" / "edge-pdf-profile"
    pdf.unlink(missing_ok=True)
    subprocess.run([str(edge), "--headless=new", "--disable-gpu", f"--user-data-dir={prof}", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", out.as_uri()], check=True, timeout=120)
    for _ in range(60):  # Edge can return before the PDF is written
        if pdf.exists() and pdf.stat().st_size:
            break
        time.sleep(1)
    print("wrote", pdf)


if __name__ == "__main__":
    main()
