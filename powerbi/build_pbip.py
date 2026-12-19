"""Generate the ABC Motors Power BI project (PBIP) that reads the Gold tables from Athena.

Run:  python powerbi/build_pbip.py   ->  powerbi/ABC_Motors.pbip (+ .Report / .SemanticModel folders)
Open the .pbip in Power BI Desktop and press Refresh. Data comes through the ODBC DSN Athena_HCL
(IAM profile, no stored password); the output location is passed in the connection string so a
stale DSN value cannot break the refresh.
"""
import json
import shutil
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent  # the powerbi/ folder
NAME = "ABC_Motors"
DB = "abc_motors_dw"  # Athena database made by the Glue crawler
CONN = "dsn=Athena_HCL;S3OutputLocation=s3://abc-motors-dw-632715758784/athena-results/"  # ODBC DSN + where Athena writes results
NS = uuid.UUID("6f1c2d3e-0000-4000-8000-abc000000001")  # fixed namespace: generated IDs stay the same on every build

# table -> [(column, tmdl dataType)], from the Glue catalog (internal _row_hash/_batch_id left out)
TABLES = {
    "dim_date": [("date_key", "int64"), ("full_date", "dateTime"), ("day", "int64"), ("month", "int64"), ("month_name", "string"),
                 ("quarter", "int64"), ("year", "int64"), ("week", "int64"), ("day_name", "string"), ("is_weekend", "boolean")],
    "dim_vehicle": [("vehicle_key", "int64"), ("vin", "string"), ("model_code", "string"), ("model_name", "string"), ("variant", "string"),
                    ("engine_type", "string"), ("fuel_type", "string"), ("model_year", "int64")],
    "dim_plant": [("plant_key", "int64"), ("plant_code", "string"), ("plant_name", "string"), ("city", "string"), ("state", "string"),
                  ("country", "string"), ("capacity", "int64")],
    "dim_dealer": [("dealer_key", "int64"), ("dealer_code", "string"), ("dealer_name", "string"), ("region", "string"), ("city", "string"),
                   ("state", "string")],
    "dim_defect": [("defect_key", "int64"), ("defect_code", "string"), ("defect_category", "string"), ("severity", "string"),
                   ("defect_description", "string")],
    "fact_production": [("production_order_id", "string"), ("vin", "string"), ("date_key", "int64"), ("vehicle_key", "int64"),
                        ("plant_key", "int64"), ("primary_defect_key", "int64"), ("units_produced", "int64"), ("actual_hours", "double"),
                        ("standard_hours", "double"), ("rework_hours", "double"), ("defect_count", "int64"), ("first_pass_flag", "int64"),
                        ("is_inspected", "boolean"), ("cycle_time_hours", "double")],
    "fact_sales": [("invoice_id", "string"), ("line_no", "int64"), ("date_key", "int64"), ("vehicle_key", "int64"), ("dealer_key", "int64"),
                   ("units_sold", "int64"), ("gross_amount", "decimal"), ("discount_amount", "decimal"), ("net_sales_amount", "decimal"),
                   ("source_currency", "string"), ("fx_rate_to_inr", "decimal")],
    "v_lead_time": [("vin", "string"), ("model_name", "string"), ("completion_date", "dateTime"), ("first_invoice_date", "dateTime"),
                    ("lead_time_days", "int64")],
    "v_inventory_aging": [("vin", "string"), ("model_name", "string"), ("plant_code", "string"), ("completion_date", "dateTime"),
                          ("as_of_date", "dateTime"), ("days_in_stock", "int64")],
    # audit tables (S3 audit/<table>/ crawled into Athena): CDC and reconciliation page
    "reconciliation": [("batch_id", "string"), ("source", "string"), ("file_rows", "int64"), ("bronze_rows", "int64"),
                       ("duplicates", "int64"), ("rejected", "int64"), ("valid", "int64"), ("superseded", "int64"), ("stale", "int64"),
                       ("inserted", "int64"), ("updated", "int64"), ("deleted", "int64"), ("unchanged", "int64"),
                       ("status", "string"), ("run_id", "string"), ("loaded_at", "dateTime")],
    "gold_reconciliation": [("batch_id", "string"), ("check_name", "string"), ("expected", "double"), ("actual", "double"),
                            ("status", "string")],
    "watermark": [("source", "string"), ("last_batch_id", "string"), ("max_change_ts", "dateTime"), ("updated_at", "dateTime")],
}
KEYS = {"date_key", "vehicle_key", "plant_key", "dealer_key", "defect_key", "primary_defect_key", "line_no", "month", "year", "day",  # whole numbers Power BI must not sum
        "quarter", "week", "model_year", "capacity", "first_pass_flag"}

INSP = "fact_production[is_inspected] = TRUE ()"  # filter: inspected orders only (Option A)
# Same formulas as sql/athena_kpi_views.sql (quality KPIs only over inspected orders: Option A)
MEASURES = {
    "fact_production": [
        ("Production Volume", "SUM ( fact_production[units_produced] )", "#,0"),
        ("Avg Manufacturing Hours", "DIVIDE ( SUM ( fact_production[actual_hours] ), [Production Volume] )", "0.00"),
        ("Inspected Orders", f"CALCULATE ( COUNTROWS ( fact_production ), {INSP} )", "#,0"),
        ("Inspected Units", f"CALCULATE ( SUM ( fact_production[units_produced] ), {INSP} )", "#,0"),
        ("First Pass Yield %", f"DIVIDE ( CALCULATE ( SUM ( fact_production[first_pass_flag] ), {INSP} ), [Inspected Orders] )", "0.0%"),
        ("Defects per 100 Vehicles", "100 * DIVIDE ( SUM ( fact_production[defect_count] ), [Inspected Units] )", "0.0"),
        ("Rework Hours per Vehicle", "DIVIDE ( SUM ( fact_production[rework_hours] ), [Inspected Units] )", "0.00"),
    ],
    "fact_sales": [
        ("Vehicles Sold", "SUM ( fact_sales[units_sold] )", "#,0"),
        ("Net Revenue INR", "SUM ( fact_sales[net_sales_amount] )", "₹#,0"),
        ("Avg Selling Price INR", "DIVIDE ( CALCULATE ( SUM ( fact_sales[net_sales_amount] ), fact_sales[units_sold] > 0 ), "
                                  "CALCULATE ( SUM ( fact_sales[units_sold] ), fact_sales[units_sold] > 0 ) )", "₹#,0"),
        ("Discount Rate %", "DIVIDE ( SUM ( fact_sales[discount_amount] ), SUM ( fact_sales[gross_amount] ) )", "0.00%"),
    ],
    "v_lead_time": [("Avg Lead Time Days", "AVERAGE ( v_lead_time[lead_time_days] )", "0.0")],
    "v_inventory_aging": [("Vehicles in Stock", "COUNTROWS ( v_inventory_aging )", "#,0")],
    "reconciliation": [
        ("Rows Inserted", "SUM ( reconciliation[inserted] )", "#,0"),
        ("Rows Updated", "SUM ( reconciliation[updated] )", "#,0"),
        ("Rows Deleted", "SUM ( reconciliation[deleted] )", "#,0"),
        ("Stale Changes Ignored", "SUM ( reconciliation[stale] )", "#,0"),
        ("Rows Quarantined", "SUM ( reconciliation[rejected] ) + SUM ( reconciliation[duplicates] )", "#,0"),
        ("Source Checks Failed", 'CALCULATE ( COUNTROWS ( reconciliation ), reconciliation[status] <> "PASS" ) + 0', "#,0"),
    ],
    "gold_reconciliation": [
        ("Gold Checks", "COUNTROWS ( gold_reconciliation )", "#,0"),
        ("Gold Checks Failed", 'CALCULATE ( COUNTROWS ( gold_reconciliation ), gold_reconciliation[status] <> "PASS" ) + 0', "#,0"),
    ],
}
RELS = [("fact_production", "date_key", "dim_date", "date_key"), ("fact_production", "vehicle_key", "dim_vehicle", "vehicle_key"),  # 7 relationships: fact key -> dimension key
        ("fact_production", "plant_key", "dim_plant", "plant_key"), ("fact_production", "primary_defect_key", "dim_defect", "defect_key"),
        ("fact_sales", "date_key", "dim_date", "date_key"), ("fact_sales", "vehicle_key", "dim_vehicle", "vehicle_key"),
        ("fact_sales", "dealer_key", "dim_dealer", "dealer_key")]


def gid(*parts):  # stable ID from a name
    return str(uuid.uuid5(NS, "/".join(parts)))


def q(name):  # TMDL object name quoting
    return f"'{name}'" if not name.replace("_", "").isalnum() else name


def table_tmdl(t, cols):  # TMDL text for one table: measures, columns, Athena query
    out = [f"table {t}", f"\tlineageTag: {gid(t)}", ""]
    for m, expr, fmt in MEASURES.get(t, []):
        out += [f"\tmeasure {q(m)} = {expr}", f"\t\tformatString: {fmt}", f"\t\tlineageTag: {gid(t, m)}", ""]
    for c, dt in cols:
        hidden = c.endswith("_key") and t.startswith("fact")  # hide raw keys on the facts
        summ = "sum" if dt in ("double", "decimal") or (dt == "int64" and c not in KEYS) else "none"  # numbers sum by default, keys never
        out += [f"\tcolumn {c}", f"\t\tdataType: {dt}"]
        if dt == "dateTime":
            out.append("\t\tformatString: yyyy-mm-dd")
        if hidden:
            out.append("\t\tisHidden")
        out += [f"\t\tlineageTag: {gid(t, c)}", f"\t\tsummarizeBy: {summ}", f"\t\tsourceColumn: {c}"]
        if t == "dim_date" and c == "month_name":
            out.append("\t\tsortByColumn: month")
        out += ["", "\t\tannotation SummarizationSetBy = Automatic", ""]
    sql = f"SELECT {', '.join(c for c, _ in cols)} FROM {DB}.{t}"  # the query Power BI sends to Athena
    out += [f"\tpartition {t} = m", "\t\tmode: import", "\t\tsource =", "\t\t\t\tlet",  # import mode: data is copied in on Refresh
            f'\t\t\t\t    Source = Odbc.Query("{CONN}", "{sql}")', "\t\t\t\tin", "\t\t\t\t    Source", "",
            "\tannotation PBI_ResultType = Table", ""]
    return "\n".join(out)


def field(kind, entity, prop):
    return {kind: {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def proj(kind, entity, prop, active=False):
    p = {"field": field(kind, entity, prop), "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if active:
        p["active"] = True
    return p


def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def visual(name, x, y, w, h, z, vtype, query, title=None):  # one visual's JSON (PBIR format)
    v = {"visualType": vtype, "query": {"queryState": query}, "drillFilterOtherVisuals": True}
    if vtype.endswith("Chart"):
        v["objects"] = {"labels": [{"properties": {"show": lit("true")}}]}
    if title:
        v["visualContainerObjects"] = {"title": [{"properties": {"show": lit("true"), "text": lit(f"'{title}'")}}]}
    return {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.16.0/schema.json",
            "name": name, "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z}, "visual": v}


def card(name, x, y, w, h, z, measures):  # KPI card with one or more measures
    return visual(name, x, y, w, h, z, "cardVisual", {"Data": {"projections": [proj("Measure", t, m) for t, m in measures]}})


def chart(name, x, y, w, h, z, vtype, cat, val, title):  # bar/column chart: category + measure(s)
    vals = val if isinstance(val, list) else [val]  # several measures = one series each
    return visual(name, x, y, w, h, z, vtype, {"Category": {"projections": [proj("Column", *cat, active=True)]},
                                               "Y": {"projections": [proj("Measure", *v) for v in vals]}}, title)


def table_visual(name, x, y, w, h, z, cols, title):  # plain table visual
    return visual(name, x, y, w, h, z, "tableEx", {"Values": {"projections": [proj(k, t, c) for k, t, c in cols]}}, title)


FP, FS = "fact_production", "fact_sales"
PAGES = [  # the 4 report pages and their visuals
    ("overview", "Overview", [
        card("kpiprod", 20, 20, 1240, 130, 1, [(FP, "Production Volume"), (FP, "Avg Manufacturing Hours"), (FP, "First Pass Yield %"),
                                                 (FP, "Defects per 100 Vehicles"), (FP, "Rework Hours per Vehicle")]),
        card("kpisales", 20, 165, 1240, 130, 2, [(FS, "Vehicles Sold"), (FS, "Net Revenue INR"), (FS, "Avg Selling Price INR"),
                                                  (FS, "Discount Rate %"), ("v_lead_time", "Avg Lead Time Days")]),
        chart("prodplant", 20, 315, 400, 385, 3, "clusteredColumnChart", ("dim_plant", "plant_name"), (FP, "Production Volume"),
              "Vehicles built by plant"),
        chart("revdealer", 440, 315, 400, 385, 4, "clusteredBarChart", ("dim_dealer", "dealer_name"), (FS, "Net Revenue INR"),
              "Net revenue by dealer (INR)"),
        card("stock", 860, 315, 400, 120, 5, [("v_inventory_aging", "Vehicles in Stock"), (FP, "Inspected Orders")]),
        chart("soldmodel", 860, 450, 400, 250, 6, "clusteredColumnChart", ("dim_vehicle", "model_name"), (FS, "Vehicles Sold"),
              "Vehicles sold by model"),
    ]),
    ("production", "Production & Quality", [
        chart("hoursmodel", 20, 20, 610, 330, 1, "clusteredColumnChart", ("dim_vehicle", "model_name"), (FP, "Avg Manufacturing Hours"),
              "Avg manufacturing hours by model"),
        chart("defplant", 650, 20, 610, 330, 2, "clusteredColumnChart", ("dim_plant", "plant_name"), (FP, "Defects per 100 Vehicles"),
              "Defects per 100 inspected vehicles by plant"),
        table_visual("prodtable", 20, 370, 1240, 330, 3,
                     [("Column", FP, "production_order_id"), ("Column", FP, "vin"), ("Column", "dim_plant", "plant_name"),
                      ("Column", "dim_defect", "defect_description"), ("Column", FP, "units_produced"), ("Column", FP, "actual_hours"),
                      ("Column", FP, "rework_hours"), ("Column", FP, "defect_count"), ("Column", FP, "is_inspected")],
                     "Production orders (quality KPIs use inspected orders only)"),
    ]),
    ("sales", "Sales & Lead Time", [
        chart("revregion", 20, 20, 610, 330, 1, "clusteredColumnChart", ("dim_dealer", "region"), (FS, "Net Revenue INR"),
              "Net revenue by region (INR)"),
        chart("revmonth", 650, 20, 610, 330, 2, "clusteredColumnChart", ("dim_date", "month_name"), (FS, "Vehicles Sold"),
              "Vehicles sold by month"),
        table_visual("leadtable", 20, 370, 610, 330, 3,
                     [("Column", "v_lead_time", "vin"), ("Column", "v_lead_time", "model_name"),
                      ("Column", "v_lead_time", "lead_time_days")], "Production-to-sale lead time (days)"),
        table_visual("stocktable", 650, 370, 610, 330, 4,
                     [("Column", "v_inventory_aging", "vin"), ("Column", "v_inventory_aging", "model_name"),
                      ("Column", "v_inventory_aging", "plant_code"), ("Column", "v_inventory_aging", "days_in_stock")],
                     "Vehicles in stock (built, not sold)"),
    ]),
    ("audit", "CDC & Reconciliation", [
        card("auditkpi", 20, 20, 1240, 120, 1, [("reconciliation", "Rows Inserted"), ("reconciliation", "Rows Updated"),
                                                 ("reconciliation", "Rows Deleted"), ("reconciliation", "Stale Changes Ignored"),
                                                 ("reconciliation", "Rows Quarantined"), ("reconciliation", "Source Checks Failed"),
                                                 ("gold_reconciliation", "Gold Checks"), ("gold_reconciliation", "Gold Checks Failed")]),
        chart("cdcbatch", 20, 155, 500, 270, 2, "clusteredColumnChart", ("reconciliation", "batch_id"),
              [("reconciliation", "Rows Inserted"), ("reconciliation", "Rows Updated"), ("reconciliation", "Rows Deleted"),
               ("reconciliation", "Stale Changes Ignored")], "Day-over-day CDC: inserted / updated / deleted / stale"),
        table_visual("goldchecks", 540, 155, 720, 270, 3,
                     [("Column", "gold_reconciliation", c) for c in ("batch_id", "check_name", "expected", "actual", "status")],
                     "Silver-to-gold reconciliation checks"),
        table_visual("srcchecks", 20, 440, 860, 260, 4,
                     [("Column", "reconciliation", c) for c in ("batch_id", "source", "file_rows", "valid", "rejected", "duplicates",
                                                                "inserted", "updated", "deleted", "stale", "status", "loaded_at")],
                     "Source-to-silver reconciliation (one row per run and source)"),
        table_visual("wm", 900, 440, 360, 260, 5,
                     [("Column", "watermark", c) for c in ("source", "last_batch_id", "max_change_ts")], "Incremental watermarks"),
    ]),
]


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def build(ref_theme: Path):  # write the whole PBIP project
    rep, sm = HERE / f"{NAME}.Report", HERE / f"{NAME}.SemanticModel"
    for d in (rep, sm):
        shutil.rmtree(d, ignore_errors=True)  # start clean (this also deletes the Power BI cache)
    write(HERE / f"{NAME}.pbip", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
                                  "version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
                                  "settings": {"enableAutoRecovery": True}})
    plat = "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json"
    for d, kind in ((rep, "Report"), (sm, "SemanticModel")):
        write(d / ".platform", {"$schema": plat, "metadata": {"type": kind, "displayName": NAME},
                                "config": {"version": "2.0", "logicalId": gid(kind)}})
    # semantic model
    write(sm / "definition.pbism", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
                                    "version": "4.2", "settings": {}})
    write(sm / "definition/database.tmdl", "database\n\tcompatibilityLevel: 1606\n")
    order = json.dumps(list(TABLES))
    write(sm / "definition/model.tmdl", "model Model\n\tculture: en-IN\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
          "\tsourceQueryCulture: en-IN\n\tdataAccessOptions\n\t\tlegacyRedirects\n\t\treturnErrorValuesAsNull\n\n"
          f"annotation PBI_QueryOrder = {order}\n\nannotation PBI_ProTooling = [\"DevMode\"]\n\n"
          + "".join(f"ref table {t}\n" for t in TABLES))
    for t, cols in TABLES.items():
        write(sm / f"definition/tables/{t}.tmdl", table_tmdl(t, cols))
    write(sm / "definition/relationships.tmdl", "\n".join(
        f"relationship {gid('rel', f, fc)}\n\tfromColumn: {f}.{fc}\n\ttoColumn: {t}.{tc}\n" for f, fc, t, tc in RELS))
    # report
    write(rep / "definition.pbir", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
                                    "version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    write(rep / "definition/version.json", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
                                            "version": "2.0.0"})
    theme = "Fluent2-CY26SU12"
    (rep / "StaticResources/SharedResources/BaseThemes").mkdir(parents=True, exist_ok=True)
    shutil.copy(ref_theme, rep / f"StaticResources/SharedResources/BaseThemes/{theme}.json")
    ver = {"visual": "2.16.0", "report": "3.5.0", "page": "2.4.0"}
    write(rep / "definition/report.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.5.0/schema.json",
        "themeCollection": {"baseTheme": {"name": theme, "reportVersionAtImport": ver, "type": "SharedResources"}},
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources",
                              "items": [{"name": theme, "path": f"BaseThemes/{theme}.json", "type": "BaseTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized", "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True}})
    write(rep / "definition/pages/pages.json", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json",
                                                "pageOrder": [p for p, _, _ in PAGES], "activePageName": PAGES[0][0]})
    for pid, title, visuals in PAGES:
        write(rep / f"definition/pages/{pid}/page.json", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.2.0/schema.json",
                                                         "name": pid, "displayName": title, "displayOption": "FitToPage", "height": 720, "width": 1280})
        for v in visuals:
            write(rep / f"definition/pages/{pid}/visuals/{v['name']}/visual.json", v)
    # self-check: every measure and column a visual uses exists in the model
    known = {(t, c) for t, cols in TABLES.items() for c, _ in cols} | {(t, m) for t, ms in MEASURES.items() for m, _, _ in ms}
    for _, _, visuals in PAGES:
        for v in visuals:
            for well in v["visual"]["query"]["queryState"].values():
                for p in well["projections"]:
                    f = next(iter(p["field"].values()))
                    assert (f["Expression"]["SourceRef"]["Entity"], f["Property"]) in known, p["queryRef"]
    print("wrote", HERE / f"{NAME}.pbip")


if __name__ == "__main__":
    build(HERE / "Fluent2-CY26SU12.json")  # Power BI Desktop's built-in base theme file
