// ABC Motors team deck: intro, 2 slides per member (1-5), summary and future scope. Notes = what each member says.
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");  // slide library
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa");
const { applyTheme } = require(path.join(process.env.PPTX_SKILL, "scripts", "apply_theme.js"));

const OUT = process.argv[2];

const THEME = {  // deck colours and fonts
  name: "ABC Motors", headFontFace: "Calibri", bodyFontFace: "Calibri",
  colors: { dk1: "1B1F24", lt1: "FFFFFF", dk2: "1F2A36", lt2: "F2F4F7", accent1: "C8102E", accent2: "2F6F8F",
            accent3: "C98A12", accent4: "2E7D4F", accent5: "5F6B7A", accent6: "A7B0BC", hlink: "2F6F8F", folHlink: "5F6B7A" },
};
const HEX = THEME.colors;
const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "ABC Motors Cloud Manufacturing & Sales Warehouse";
const C = pres.SchemeColor;
const RED = C.accent1, STEEL = C.accent2, AMBER = C.accent3, GREEN = C.accent4, SLATE = C.accent5;

pres.defineSlideMaster({
  title: "DARK", background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.7, y: 1.55, w: 11.9, h: 1.5, fontSize: 40, bold: true, align: "left",
                                color: C.background1, valign: "top", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.7, y: 3.05, w: 11.9, h: 0.7, fontSize: 20,
                                color: C.accent6, margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT", background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.3, w: 12.1, h: 0.75, fontSize: 30, bold: true, align: "left",
                                color: C.text2, valign: "middle", margin: 0 }, text: "" } },
    { text: { text: "ABC Motors  |  Data Engineering Hackathon", options: { x: 0.6, y: 7.05, w: 6, h: 0.3, fontSize: 10, color: C.accent5, margin: 0 } } },
  ],
  slideNumber: { x: 12.2, y: 7.05, w: 0.5, h: 0.3, fontSize: 10, color: C.accent5, align: "right" },
});

let n = 0;
const name = (p) => `${p}-${++n}`;
const shadow = () => ({ type: "outer", angle: 90, blur: 6, offset: 2, color: "000000", opacity: 0.14 });

async function icon(Comp, color = "#FFFFFF") {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(Comp, { color, size: 256 }));
  return "image/png;base64," + (await sharp(Buffer.from(svg)).png().toBuffer()).toString("base64");
}
async function iconCircle(s, Comp, x, y, d, fill = RED) {
  s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill }, objectName: name("icon-bg") });
  const p = d * 0.22;
  s.addImage({ data: await icon(Comp), x: x + p, y: y + p, w: d - 2 * p, h: d - 2 * p, objectName: name("icon"), altText: "icon" });
}
function card(s, x, y, w, h, fill = C.background2, line) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: fill },
    line: { color: line || fill, width: line ? 1.25 : 0 }, shadow: shadow(), objectName: name("card") });
}
function text(s, t, o) { s.addText(t, { isTextBox: true, margin: 0, valign: "top", fontSize: 14, color: C.text1, objectName: name("text"), ...o }); }
function arrow(s, x, y, w, h, color = SLATE, o = {}) {
  s.addShape(pres.shapes.LINE, { x, y, w, h, line: { color, width: 2, endArrowType: "triangle" }, objectName: name("arrow"), ...o });
}
function line(s, x1, y1, x2, y2, color = SLATE) {
  s.addShape(pres.shapes.LINE, { x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1) || 0.001, h: Math.abs(y2 - y1) || 0.001,
    flipV: (x2 - x1) * (y2 - y1) < 0, line: { color, width: 1.5 }, objectName: name("link") });
}
function badge(s, label, x, y, w, fill) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h: 0.32, rectRadius: 0.16, fill: { color: fill }, line: { color: fill }, objectName: name("badge") });
  text(s, label, { x, y, w, h: 0.32, fontSize: 11, bold: true, color: C.background1, align: "center", valign: "middle" });
}
const bullets = (items, o = {}) => items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 4, ...o } }));
const BORDER = { type: "solid", pt: 0.75, color: "C9CED6" };
function table(s, rows, o) {
  const head = rows[0].map((t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } }));
  const body = rows.slice(1).map((r, i) => r.map((t) => ({ text: t, options: { fill: { color: i % 2 ? C.background2 : C.background1 } } })));
  s.addTable([head, ...body], { fontSize: 12, color: C.text1, border: BORDER, valign: "middle", margin: 0.05, objectName: name("table"), ...o });
}

const MEMBERS = [
  ["Member 1", "Data sources & ingestion", STEEL],
  ["Member 2", "Data quality & Silver", GREEN],
  ["Member 3", "Gold star schema", RED],
  ["Member 4", "AWS cloud platform", AMBER],
  ["Member 5", "Power BI & KPIs", C.text2],
];
function slide(master, section, title, notes) {  // new slide with its speaker notes
  const s = pres.addSlide({ masterName: master, sectionTitle: section });
  s.addText(title, { placeholder: "title" });
  s.addNotes(notes);
  return s;
}
function memberSlide(m, title, notes) {  // slide owned by one team member
  const [who, role, color] = MEMBERS[m - 1];
  const s = slide("CONTENT", `${who} · ${role}`, title, `${who} (${role})\n\n${notes}`);
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 9.55, y: 0.42, w: 3.15, h: 0.46, rectRadius: 0.23, fill: { color }, line: { color }, objectName: name("member") });
  text(s, `${who} · ${role}`, { x: 9.55, y: 0.42, w: 3.15, h: 0.46, fontSize: 13, bold: true, color: C.background1, align: "center", valign: "middle" });
  return s;
}
async function flowCards(s, items, color, y = 1.35, h = 2.55) {
  for (const [i, [ic, t, sub]] of items.entries()) {
    const x = 0.6 + i * 3.08;
    card(s, x, y, 2.85, h);
    await iconCircle(s, ic, x + 0.98, y + 0.2, 0.85, color);
    text(s, t, { x: x + 0.15, y: y + 1.17, w: 2.55, h: 0.45, fontSize: 17, bold: true, color: C.text2, align: "center" });
    text(s, sub, { x: x + 0.15, y: y + 1.65, w: 2.55, h: h - 1.75, fontSize: 13, color: SLATE, align: "center" });
    if (i < items.length - 1) arrow(s, x + 2.88, y + 1.25, 0.18, 0);
  }
}
async function rowCards(s, items, color, y0, dy) {
  for (const [i, [ic, t, sub]] of items.entries()) {
    const x = 0.6 + i * 2.08;
    card(s, x, y0, 1.75, dy);
    await iconCircle(s, ic, x + 0.5, y0 + 0.2, 0.75, typeof color === "function" ? color(i) : color);
    text(s, t, { x: x + 0.08, y: y0 + 1.07, w: 1.6, h: 0.65, fontSize: 14, bold: true, color: C.text2, align: "center" });
    text(s, sub, { x: x + 0.08, y: y0 + 1.72, w: 1.6, h: dy - 1.8, fontSize: 12, color: SLATE, align: "center" });
    if (i < items.length - 1) arrow(s, x + 1.78, y0 + 1.25, 0.28, 0);
  }
}
function teamCards(s) {
  MEMBERS.forEach(([who, role], i) => {
    const x = 0.7 + i * 2.42;
    card(s, x, 4.35, 2.2, 1.3, C.accent5);
    text(s, who, { x: x + 0.18, y: 4.5, w: 1.9, h: 0.4, fontSize: 18, bold: true, color: C.background1 });
    text(s, role, { x: x + 0.18, y: 4.95, w: 1.9, h: 0.6, fontSize: 13, color: C.background2 });
  });
}
function statCard(s, x, y, w, h, big, label, color, bigSize = 30) {
  card(s, x, y, w, h);
  text(s, big, { x: x + 0.2, y: y + 0.12, w: w - 0.4, h: 0.6, fontSize: bigSize, bold: true, color });
  text(s, label, { x: x + 0.2, y: y + 0.75, w: w - 0.4, h: h - 0.85, fontSize: 13, color: SLATE });
}

(async () => {
  // 1 ---- Title
  pres.addSection({ title: "Introduction" });
  let s = slide("DARK", "Introduction", "ABC Motors Cloud Manufacturing & Sales Data Warehouse",
    "Member 5 opens.\nGood morning. We are a team of five. In the next twenty minutes we will show how raw factory and dealer files become trusted business numbers in Power BI, using AWS. Each of us will explain one part of the journey.");
  s.addText("From raw factory and dealer files to trusted KPIs in Power BI, on AWS", { placeholder: "body" });
  await iconCircle(s, fa.FaCar, 0.7, 0.55, 0.8);
  teamCards(s);
  text(s, "Team Mechatronics  ·  Data Engineering Hackathon  ·  HCLTech", { x: 0.7, y: 6.35, w: 11.9, h: 0.4, fontSize: 16, color: C.accent6 });

  // 2 ---- Problem and goal
  s = slide("CONTENT", "Introduction", "Why ABC Motors needs a data warehouse",
    "Member 5.\nABC Motors builds cars in two plants, Chennai and Pune, and sells them through three dealers in the South, West and North of India. Each system keeps its own files, and changes arrive every day as separate change files. Nobody can answer simple questions such as which plant has the most defects, or how long a car waits before it is sold. Our goal: one trusted warehouse on AWS, refreshed daily, feeding a Power BI dashboard with ten agreed KPIs.");
  const probs = [[fa.FaIndustry, "2 plants, 3 dealers", "Chennai and Pune; dealers in South, West, North"],
                 [fa.FaRandom, "Separate systems", "vehicles, production orders, dealer sales, calendar"],
                 [fa.FaExclamationTriangle, "Changes every day", "day 2 and 3 send inserts, updates and deletes"],
                 [fa.FaQuestionCircle, "Gaps in the data", "no defect list; no quality data for most day-1 orders"]];
  for (const [i, [ic, t, sub]] of probs.entries()) {
    const y = 1.35 + i * 1.2;
    card(s, 0.6, y, 6.0, 1.02);
    await iconCircle(s, ic, 0.8, y + 0.18, 0.66, STEEL);
    text(s, t, { x: 1.7, y: y + 0.15, w: 4.8, h: 0.38, fontSize: 18, bold: true, color: C.text2 });
    text(s, sub, { x: 1.7, y: y + 0.55, w: 4.8, h: 0.35, fontSize: 14, color: SLATE });
  }
  text(s, "Our goal", { x: 7.1, y: 1.35, w: 5.6, h: 0.45, fontSize: 22, bold: true, color: RED });
  text(s, bullets(["One central warehouse on AWS",
                   "Bad data caught and explained, never silently dropped",
                   "Loads every day; safe to re-run",
                   "Gold star schema: 5 dimension tables + 2 fact tables",
                   "10 business KPIs on a Power BI dashboard"]), { x: 7.1, y: 1.9, w: 5.6, h: 3.0, fontSize: 18 });
  card(s, 7.1, 5.15, 5.6, 1.25, C.text2);
  text(s, "In one line: raw files in, trusted numbers out, and every number can be traced back to its source file.",
       { x: 7.35, y: 5.3, w: 5.1, h: 0.95, fontSize: 16, color: C.background1, valign: "middle" });

  // 3 ---- Architecture overview with ownership
  s = slide("CONTENT", "Introduction", "End-to-end architecture and who explains each part",
    "Member 5.\nThis is the whole journey in one picture, and all of it runs on AWS today. Data moves left to right. The badge under each step shows who will explain it. Member 1 brings the raw files into S3. Member 2 cleans them. Member 3 builds the gold tables. Member 4 runs everything with an AWS Glue job, a Glue crawler and Athena. Member 5 turns it into KPIs in Power BI. Over to Member 1.");
  const steps = [[fa.FaFileCsv, "Raw data files", "CSV · daily CDC\n7 files day 1, then 2", 1],
                 [fa.FaCloudUploadAlt, "S3 landing + Bronze", "raw copy in S3,\nuntouched, audited", 1],
                 [fa.FaFilter, "Silver", "cleaned, validated,\nde-duplicated", 2],
                 [fa.FaStar, "Gold", "5 dimensions\n+ 2 facts", 3],
                 [fa.FaAws, "Glue Catalog + Athena", "crawler tables +\nSQL over Parquet", 4],
                 [fa.FaChartBar, "Power BI", "dashboard with\n10 KPIs", 5]];
  await rowCards(s, steps.map(([a, b, c]) => [a, b, c]), (i) => MEMBERS[steps[i][3] - 1][2], 1.45, 2.95);
  steps.forEach(([, , , m], i) => badge(s, `Member ${m}`, 0.6 + i * 2.08 + 0.3, 4.55, 1.15, MEMBERS[m - 1][2]));
  card(s, 0.6, 5.2, 12.1, 0.75, C.text2);
  text(s, [{ text: "Underneath every step (Member 4):  ", options: { bold: true } },
           { text: "AWS Glue job (Python + DuckDB) · run log · reconciliation · quarantine · IAM role · CloudWatch logs" }],
       { x: 0.85, y: 5.2, w: 11.6, h: 0.75, fontSize: 15, color: C.background1, valign: "middle" });
  text(s, "Medallion design: Bronze = as received, Silver = cleaned, Gold = ready for reporting.",
       { x: 0.6, y: 6.2, w: 12.1, h: 0.4, fontSize: 14, italic: true, color: SLATE });

  // 4 ---- M1 raw data
  pres.addSection({ title: "Member 1 · Data sources & ingestion" });
  s = memberSlide(1, "Raw data: what arrives every day",
    "These are the organisers' files, unchanged. Day one is a full load of seven files: the calendar, two plants, three dealers, four car models, twenty vehicles, twenty production orders and thirteen dealer invoices. Days two and three each bring two change files, one for production and one for sales; every row says insert, update or delete. Two things were missing, a defect list and exchange rates, so we added two small seed files and documented them as our assumptions.");
  table(s, [["File", "Format", "What it holds", "Typical problems"],
            ["calendar, plant_master, dealer_master, model_catalog", "CSV (day 1)", "75 dates, 2 plants, 3 dealers, 4 models", "codes must match the facts"],
            ["vehicle_master", "CSV (day 1)", "20 VINs: model, variant, engine, fuel", "VIN format; fuel must match the model"],
            ["production_orders_cdc", "CSV snapshot (day 1)", "20 orders: plant, times, hours, status", "2 still in progress; no quality data"],
            ["dealer_sales", "CSV snapshot (day 1)", "13 invoices: dealer, VIN, price, discount", "net must equal gross − discount"],
            ["fact_production / fact_sales incremental", "CSV change files (day 2, 3)", "INSERT / UPDATE / DELETE, full rows", "late changes; deletes of day-1 rows"]],
        { x: 0.6, y: 1.3, w: 12.1, colW: [3.0, 2.0, 3.6, 3.5], fontSize: 13, rowH: 0.55 });
  [["7", "files on day 1"], ["137", "rows on day 1"], ["2 + 2", "change files on day 2 and 3"], ["3", "daily batches run on AWS"]]
    .forEach(([b, l], i) => statCard(s, 0.6 + i * 3.08, 5.0, 2.85, 1.25, b, l, STEEL));
  text(s, "Stored unchanged in s3://abc-motors-dw-632715758784/raw/DAY1, DAY2, DAY3. Our seed files (not supplied): defect codes NONE and PAINT; INR rate 1.",
       { x: 0.6, y: 6.5, w: 12.1, h: 0.35, fontSize: 12, italic: true, color: SLATE });

  // 5 ---- M1 landing + bronze
  s = memberSlide(1, "S3 landing and the Bronze layer",
    "First rule of ingestion: never change the raw data. Files are uploaded to an S3 folder per day: raw/DAY1, raw/DAY2, raw/DAY3. The Glue job reads one day at a time. Bronze copies every row exactly as received and stamps it with the batch date, file name, line number and load time. That stamp lets us trace any number back to its source. We count rows independently so nothing is lost. If a source adds a column, we store and log it instead of crashing. Now Member 2 will explain how we clean this data.");
  await flowCards(s, [[fa.FaFolderOpen, "1. Upload", "s3://abc-motors-dw-…/raw/\nDAY1/dealer_sales.csv"],
                      [fa.FaDatabase, "2. Load Bronze", "every row kept as text,\nnothing fixed or dropped"],
                      [fa.FaTags, "3. Stamp", "batch date · file · line\nnumber · load time"],
                      [fa.FaCalculator, "4. Count", "file rows = Bronze rows,\nchecked independently"]], STEEL);
  text(s, "Why this matters", { x: 0.6, y: 4.25, w: 6, h: 0.4, fontSize: 18, bold: true, color: RED });
  text(s, bullets(["Raw evidence always available for audit and re-processing",
                   "Re-loading a day replaces that day, never duplicates it",
                   "New source column (e.g. 'color') added and logged automatically"]),
       { x: 0.6, y: 4.7, w: 7.3, h: 1.6, fontSize: 16 });
  card(s, 8.3, 4.3, 4.4, 2.0, C.text2);
  text(s, [{ text: "Tools\n", options: { bold: true, color: C.background1, fontSize: 16 } },
           { text: "Amazon S3 (raw/ folder)\nAWS Glue job, one day per run\npipeline/bronze.py", options: { color: C.background2 } }],
       { x: 8.55, y: 4.45, w: 3.9, h: 1.75, fontSize: 14 });

  // 6 ---- M2 cleaning
  pres.addSection({ title: "Member 2 · Data quality & Silver" });
  s = memberSlide(2, "Cleaning and validating data",
    "My job is to make the data trustworthy. Our rule: if we are certain what a value should be, we fix it, like a VIN typed in lowercase. If we are not certain, we never guess: the row goes to a quarantine table with the reason written next to it. The organisers' files turned out to be clean: all 137 day-one rows passed every check. To prove the checks work, our tests plant bad rows, such as a wrong VIN, a diesel engine on a petrol model, a duplicate and a net amount that does not add up, and every one is caught with its reason. A broken CSV row stops the whole batch.");
  table(s, [["Data", "Fixed automatically", "Rejected to quarantine (with reason)"],
            ["Vehicles", "upper-case and trim VIN", "VIN not 17 characters, unknown model, engine/fuel not the model's"],
            ["Production", "status text, code case", "unknown plant, completion before start, negative units"],
            ["Production changes", "operation names", "unknown defect code, defect count not matching code"],
            ["Sales", "currency code case", "net ≠ gross − discount, no FX rate, quantity 0, bad date"],
            ["All files", "—", "exact duplicate rows; a malformed row fails the batch"]],
        { x: 0.6, y: 1.3, w: 7.6, colW: [1.5, 2.6, 3.5], fontSize: 13, rowH: 0.55 });
  [["137", "valid on day 1", GREEN], ["0", "rejected: the files are clean", RED], ["4", "planted problems caught in tests", AMBER]].forEach(([b, l, c], i) => {
    const y = 1.3 + i * 1.32;
    card(s, 8.7, y, 4.0, 1.12);
    text(s, b, { x: 8.95, y: y + 0.15, w: 1.5, h: 0.8, fontSize: 36, bold: true, color: c, valign: "middle" });
    text(s, l, { x: 10.4, y: y + 0.15, w: 2.2, h: 0.8, fontSize: 15, color: SLATE, valign: "middle" });
  });
  card(s, 0.6, 5.35, 12.1, 0.95, C.text2);
  text(s, "Check for every file, every day: rows in file = duplicates + rejected + valid.   Day 1: 137 = 0 + 0 + 137",
       { x: 0.85, y: 5.35, w: 11.6, h: 0.95, fontSize: 17, bold: true, color: C.background1, valign: "middle" });

  // 7 ---- M2 CDC / silver
  s = memberSlide(2, "Silver: applying daily changes",
    "After day one, the systems send changes, not full copies. Each change says insert, update or delete, with a timestamp. We apply a change only if it is newer than what we hold, so an old change arriving late cannot overwrite fresh data. Over days two and three we applied 6 inserts, 5 updates and 3 deletes. If day three is loaded a second time, nothing changes. If the old day-one file is loaded again, its 3 outdated rows are ignored and counted as stale. Member 3 will now show the gold tables.");
  table(s, [["Change received", "What Silver does"],
            ["Insert (I)", "add the order if it is new"],
            ["Update (U)", "replace only if the change is newer"],
            ["Delete (D)", "mark as deleted, removed from reports (kept as a marker if the row came on day 1)"],
            ["Older change arrives late", "ignored and counted as stale"],
            ["Same order changed twice in one file", "latest change wins"]],
        { x: 0.6, y: 1.3, w: 6.6, colW: [2.9, 3.7], fontSize: 14, rowH: 0.55 });
  [["6", "inserts (days 2 + 3)"], ["5", "updates applied"], ["3", "deletes applied"]].forEach(([b, l], i) => {
    const x = 7.6 + i * 1.72;
    card(s, x, 1.3, 1.55, 1.45);
    text(s, b, { x: x + 0.12, y: 1.4, w: 1.3, h: 0.65, fontSize: 32, bold: true, color: STEEL, align: "center" });
    text(s, l, { x: x + 0.1, y: 2.05, w: 1.35, h: 0.6, fontSize: 12, color: SLATE, align: "center" });
  });
  card(s, 7.6, 3.0, 5.1, 1.6, C.background1, GREEN);
  text(s, [{ text: "Safe to re-run\n", options: { bold: true, color: GREEN, fontSize: 18 } },
           { text: "Loading day 3 a second time: 0 inserted · 0 updated · 0 deleted. Old day-1 file again: 3 stale rows ignored.", options: { color: C.text1 } }],
       { x: 7.85, y: 3.15, w: 4.6, h: 1.35, fontSize: 15 });
  text(s, bullets(["Tool: SQL MERGE in DuckDB inside the AWS Glue job, matched on business keys (order + VIN, invoice + line)",
                   "Every Silver row keeps its batch date for lineage",
                   "Code: pipeline/silver.py"]), { x: 0.6, y: 4.85, w: 12.1, h: 1.3, fontSize: 15 });

  // 8 ---- M3 dimension tables
  pres.addSection({ title: "Member 3 · Gold star schema" });
  s = memberSlide(3, "Gold: the 5 dimension tables",
    "Dimension tables describe the who, what, where and when. We have exactly five, as the brief requires: Date, Vehicle, Plant, Dealer and Defect. Each has a numeric key that never changes, plus the business code and descriptive columns. Each also has an Unknown row with key minus one, so a sale that arrives before its dealer is still counted, and is re-linked automatically when the dealer arrives. Defect also has a No Defect row with key zero.");
  const dims = [
    ["Dim_Date", "date_key (yyyymmdd)", ["full_date", "day, day_name", "week, month, month_name", "quarter, year", "is_weekend"], "75 rows (1 Oct – 14 Dec 2026)", "20261009 · Friday · Q4"],
    ["Dim_Vehicle", "vehicle_key", ["vin (17 characters)", "model_code, model_name", "variant", "engine_type, fuel_type", "model_year"], "21 rows (20 + Unknown)", "EV003 · Volt · BASE · Electric"],
    ["Dim_Plant", "plant_key", ["plant_code", "plant_name", "city, state, country", "capacity"], "3 rows (2 + Unknown)", "PL01 · Chennai Assembly · Tamil Nadu"],
    ["Dim_Dealer", "dealer_key", ["dealer_code", "dealer_name", "region", "city, state"], "4 rows (3 + Unknown)", "DL03 · Capital Cars Delhi · North"],
    ["Dim_Defect", "defect_key", ["defect_code", "defect_category", "severity", "defect_description"], "3 rows (PAINT + No Defect + Unknown)", "PAINT · Paint · paint defect"],
  ];
  dims.forEach(([t, key, cols, rows, ex], i) => {
    const x = 0.6 + i * 2.45;
    card(s, x, 1.3, 2.3, 4.95);
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.3, w: 2.3, h: 0.6, rectRadius: 0.08, fill: { color: RED }, line: { color: RED }, objectName: name("dimhead") });
    text(s, t, { x: x + 0.15, y: 1.3, w: 2.0, h: 0.6, fontSize: 17, bold: true, color: C.background1, valign: "middle" });
    text(s, [{ text: "Key: ", options: { bold: true, color: RED } }, { text: key }], { x: x + 0.15, y: 2.05, w: 2.05, h: 0.55, fontSize: 13 });
    text(s, bullets(cols, { paraSpaceAfter: 2 }), { x: x + 0.15, y: 2.65, w: 2.05, h: 2.0, fontSize: 13 });
    text(s, rows, { x: x + 0.15, y: 4.7, w: 2.05, h: 0.5, fontSize: 12, bold: true, color: STEEL });
    text(s, "e.g. " + ex, { x: x + 0.15, y: 5.25, w: 2.05, h: 0.9, fontSize: 12, italic: true, color: SLATE });
  });
  text(s, "Every dimension has an Unknown row (key −1) for late-arriving data. Dim_Date is the supplied calendar. Updates overwrite (SCD type 1).",
       { x: 0.6, y: 6.4, w: 12.1, h: 0.45, fontSize: 13, italic: true, color: SLATE });

  // 9 ---- M3 facts + star
  s = memberSlide(3, "Gold: the 2 fact tables",
    "Fact tables hold the numbers. Fact Production has one row per production order per vehicle: units built, hours, rework, defects and whether the car passed its first inspection. Quality data only arrives with the daily change files, so the fifteen day-one orders that never changed are marked not inspected instead of being counted as perfect. Fact Sales has one row per invoice line: units sold, price, discount and net amount, always in rupees. Both point to the dimensions through their keys, which gives a star shape. Because Date and Vehicle are shared, we can measure how long a car waits between being built and being sold. After the three days we hold 19 production rows and 15 sales rows. The organisers' note says 14 sales rows; 13 plus 2 minus 1, plus 2 minus 1 is 15, and we reconcile to 15. Member 4 will now show how this runs on AWS.");
  [["Fact_Production", "1 row = 1 production order × 1 VIN", "Keys: date, vehicle, plant, primary defect",
    "units_produced · actual_hours · standard_hours · rework_hours · defect_count · first_pass_flag · is_inspected", "18 → 20 → 19 rows"],
   ["Fact_Sales", "1 row = 1 invoice line × 1 VIN", "Keys: date, vehicle, dealer",
    "units_sold · gross_amount · discount_amount · net_sales_amount (INR)", "13 → 14 → 15 rows"]]
    .forEach(([t, grain, keys, meas, rows], i) => {
      const y = 1.3 + i * 2.6;
      card(s, 0.6, y, 6.6, 2.35, C.text2);
      text(s, t, { x: 0.85, y: y + 0.15, w: 3.5, h: 0.45, fontSize: 20, bold: true, color: C.background1 });
      text(s, rows, { x: 4.3, y: y + 0.2, w: 2.7, h: 0.4, fontSize: 13, color: C.accent6, align: "right" });
      text(s, [{ text: grain + "\n", options: { bold: true } }, { text: keys + "\n" }, { text: meas, options: { color: C.accent6 } }],
           { x: 0.85, y: y + 0.7, w: 6.1, h: 1.55, fontSize: 13, color: C.background1 });
    });
  const cx = 10.15, cy = 3.6;
  const pts = [["Date", 8.0, 1.5], ["Vehicle", 11.05, 1.5], ["Plant", 7.6, 3.55], ["Dealer", 11.45, 3.55], ["Defect", 9.53, 5.4]];
  pts.forEach(([, x, y]) => line(s, x + 0.62, y + 0.25, cx, cy + 0.2, C.accent6));
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: cx - 0.85, y: cy - 0.2, w: 1.7, h: 0.8, rectRadius: 0.08, fill: { color: C.text2 }, line: { color: C.text2 }, objectName: name("fact") });
  text(s, "2 facts", { x: cx - 0.85, y: cy - 0.2, w: 1.7, h: 0.8, fontSize: 16, bold: true, color: C.background1, align: "center", valign: "middle" });
  pts.forEach(([t, x, y]) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w: 1.25, h: 0.5, rectRadius: 0.08, fill: { color: RED }, line: { color: RED }, objectName: name("dim") });
    text(s, t, { x, y, w: 1.25, h: 0.5, fontSize: 13, bold: true, color: C.background1, align: "center", valign: "middle" });
  });
  text(s, "Rows after day 1 → 2 → 3. The organisers' note says 14 sales rows; 13 + 2 − 1 + 2 − 1 = 15.", { x: 0.6, y: 6.4, w: 6.6, h: 0.4, fontSize: 12, italic: true, color: SLATE });
  text(s, "Star schema: facts in the middle, dimensions around them", { x: 7.6, y: 6.2, w: 5.1, h: 0.4, fontSize: 12, italic: true, color: SLATE, align: "center" });

  // 10 ---- M4 AWS
  pres.addSection({ title: "Member 4 · AWS cloud platform" });
  s = memberSlide(4, "Running it on AWS",
    "This is the warehouse running in the cloud, and it is live. The organisers' files sit in one S3 bucket under raw. An AWS Glue job runs our tested pipeline for one day at a time and writes the silver and gold tables back to S3 as Parquet. A Glue crawler registers those folders as seventeen tables, and Athena lets anyone query them with plain SQL, paying only per query. Power BI connects to Athena. Every run logs to CloudWatch. We ran day one, two and three, then day three again, and Athena shows exactly the same numbers as our local run.");
  await rowCards(s, [[fa.FaCloudUploadAlt, "Amazon S3", "raw/DAY1-3\norganiser files"], [fa.FaCogs, "AWS Glue job", "abc-motors-etl\nPython + DuckDB"],
                     [fa.FaBox, "Amazon S3", "silver/ and gold/\nParquet"], [fa.FaBook, "Glue crawler", "17 tables in\nabc_motors_dw"],
                     [fa.FaSearch, "Amazon Athena", "5 KPI views,\nserverless SQL"], [fa.FaChartBar, "Power BI", "Athena ODBC\nconnector"]], AMBER, 1.35, 2.55);
  table(s, [["AWS service", "Why we chose it", "Alternative considered"],
            ["Amazon S3", "cheap, durable storage for every layer", "—"],
            ["AWS Glue job (Glue 5.0)", "serverless run of our tested pipeline, one day per run", "EC2 server (always on, more to manage)"],
            ["Glue crawler + Data Catalog + Athena", "tables found automatically; SQL over S3, pay per query", "Amazon Redshift (higher running cost)"],
            ["CloudWatch", "logs of every Glue run", "—"]],
        { x: 0.6, y: 4.15, w: 12.1, colW: [3.2, 5.3, 3.6], fontSize: 13, rowH: 0.42 });
  text(s, "Built and verified on AWS: 4 Glue runs succeeded (day 1, 2, 3, and 3 again) · Athena counts = local counts · daily schedule planned",
       { x: 0.6, y: 6.5, w: 12.1, h: 0.35, fontSize: 12, italic: true, color: GREEN });

  // 11 ---- M4 security etc
  s = memberSlide(4, "Security, monitoring, recovery",
    "Three questions every manager asks: is it secure, will we know if it breaks, and can it recover? Security: no passwords or keys in our code; AWS access uses a temporary login profile; the bucket is private and encrypted; the Glue job runs under an IAM role. Monitoring: every run writes a row to a run log, the Glue job logs to CloudWatch, and 44 reconciliation checks over the three days compare counts and rupee totals between layers. All pass. Reliability: each day loads as one transaction, so if anything fails nothing is half-written; the warehouse state is saved to S3 after each run; we fix the cause and run it again. Still planned: e-mail alerts, S3 versioning and an IAM role limited to this one bucket. Member 5 will now show the dashboard and KPIs.");
  const pillars = [[fa.FaShieldAlt, "Secure", ["No keys or passwords in code", "Temporary AWS login profile", "Private S3 bucket, encrypted (SSE-S3)", "Glue runs under an IAM role"]],
                   [fa.FaHeartbeat, "Monitored", ["Run log: status, rows, errors", "44 / 44 reconciliation checks PASS", "Quarantine report by reason", "Glue job logs in CloudWatch"]],
                   [fa.FaUndo, "Recoverable", ["One transaction per day", "Any error: full rollback, FAILED logged", "Re-running is always safe", "State saved to S3 after each run"]]];
  for (const [i, [ic, t, items]] of pillars.entries()) {
    const x = 0.6 + i * 4.1;
    card(s, x, 1.35, 3.8, 4.4);
    await iconCircle(s, ic, x + 0.3, 1.55, 0.8, AMBER);
    text(s, t, { x: x + 1.25, y: 1.7, w: 2.4, h: 0.5, fontSize: 20, bold: true, color: C.text2 });
    text(s, bullets(items), { x: x + 0.3, y: 2.6, w: 3.3, h: 3.0, fontSize: 15 });
  }
  text(s, "Built and verified: all of the above. Planned: SNS e-mail alert on failure, S3 versioning, IAM role narrowed to this bucket only.",
       { x: 0.6, y: 6.0, w: 12.1, h: 0.6, fontSize: 13, italic: true, color: SLATE });

  // 12 ---- M5 Power BI
  pres.addSection({ title: "Member 5 · Power BI & KPIs" });
  s = memberSlide(5, "Power BI on the Gold tables",
    "Power BI is where the business sees the result. It connects to Amazon Athena with the Athena connector, signed in through the same temporary AWS profile, so no password is stored in the report. It loads the five dimensions and two facts, links them on their keys exactly like our star schema, and the KPI formulas are written once as DAX measures. The report covers production, quality and sales, and every card shows the same number as Athena.");
  await flowCards(s, [[fa.FaSearch, "1. Connect", "Amazon Athena connector\n(ODBC, AWS profile,\nno stored password)"],
                      [fa.FaTable, "2. Load", "5 dimension tables\n+ 2 fact tables"],
                      [fa.FaProjectDiagram, "3. Model", "7 relationships on keys\n= our star schema"],
                      [fa.FaCalculator, "4. Measures", "10 KPIs written once\nas DAX measures"]], C.text2, 1.35, 2.6);
  [["Production", "volume by plant and model, hours per vehicle"],
   ["Quality", "first-pass yield, defects per 100, rework"],
   ["Sales", "units and revenue by dealer, region and month; lead time"]].forEach(([t, d], i) => {
    const x = 0.6 + i * 4.1;
    card(s, x, 4.25, 3.8, 1.55, C.background1, C.accent6);
    text(s, t, { x: x + 0.25, y: 4.4, w: 3.3, h: 0.4, fontSize: 16, bold: true, color: RED });
    text(s, d, { x: x + 0.25, y: 4.85, w: 3.3, h: 0.85, fontSize: 14, color: C.text1 });
  });
  text(s, "Built and verified: Power BI connected to Athena; all 10 KPI cards match the Athena views.",
       { x: 0.6, y: 6.1, w: 12.1, h: 0.4, fontSize: 12, italic: true, color: GREEN });

  // 13 ---- M5 KPIs
  s = memberSlide(5, "The 10 business KPIs",
    "Here are the ten KPIs from the brief, on the organisers' data after day three. We built 19 vehicles, each taking about 17 hours. We sold 15 for 2.21 crore rupees, an average of 14.7 lakh per car, with a 3 percent discount, and a car waits about 10 days between being built and being sold. The quality numbers come from only the 4 orders that have quality data, so we show them as indicative: 1 of the 4 passed first time. All 5 recorded defects, paint defects on 3 orders, were at the Chennai plant, which is where a plant manager would look first.");
  const kpis = [["19", "production volume"], ["17.13 h", "avg manufacturing hours"], ["25%*", "first-pass yield"], ["125*", "defects per 100 vehicles"], ["1.88 h*", "rework hours per vehicle"],
                ["15", "vehicles sold"], ["₹2.21 Cr", "net revenue"], ["₹14.71 L", "avg selling price"], ["3.04%", "discount rate"], ["9.7 days", "production-to-sale lead time"]];
  kpis.forEach(([b, l], i) => statCard(s, 0.6 + (i % 5) * 2.45, 1.75 + Math.floor(i / 5) * 1.85, 2.3, 1.6, b, l, i < 5 ? STEEL : RED, 28));
  text(s, "Production & quality", { x: 0.6, y: 1.3, w: 4, h: 0.35, fontSize: 14, bold: true, color: STEEL });
  text(s, "Sales", { x: 0.6, y: 3.42, w: 4, h: 0.3, fontSize: 14, bold: true, color: RED });
  text(s, "By plant: Pune 10 vehicles, 16.5 h each  ·  Chennai 9 vehicles, 17.8 h each, all 5 defects (paint)  ·  Top dealer: Metro Auto Chennai ₹85.5 L",
       { x: 0.6, y: 5.6, w: 12.1, h: 0.4, fontSize: 14, color: C.text1 });
  text(s, "* Based on the 4 orders that have quality data; the other 15 have none and are marked not inspected.",
       { x: 0.6, y: 6.5, w: 12.1, h: 0.35, fontSize: 12, italic: true, color: SLATE });

  // 14 ---- Summary
  pres.addSection({ title: "Conclusion" });
  s = slide("CONTENT", "Conclusion", "Summary: what we delivered",
    "Member 5 sums up.\nRaw files from the organisers now flow through Bronze, Silver and Gold into one star schema with five dimensions and two facts. Bad data is caught with a reason, daily changes are applied safely, and a re-run changes nothing. It all runs on AWS: S3, a Glue job, a Glue crawler and Athena, with Power BI on top. Ten KPIs are calculated and every number reconciles back to the source files. Thirteen automated tests prove it.");
  const sum = [[fa.FaFileCsv, "Raw → Bronze", "11 organiser files in S3, untouched, traced to file and line", 1],
               [fa.FaFilter, "Bronze → Silver", "every row checked; daily inserts, updates, deletes applied", 2],
               [fa.FaStar, "Silver → Gold", "5 dimension + 2 fact tables; every row reconciled", 3],
               [fa.FaAws, "AWS platform", "S3, Glue job, crawler, Athena: built and verified", 4],
               [fa.FaChartBar, "Power BI & KPIs", "10 KPIs on Athena views; Power BI matches", 5]];
  for (const [i, [ic, t, d, m]] of sum.entries()) {
    const y = 1.3 + i * 0.98;
    card(s, 0.6, y, 7.6, 0.82);
    await iconCircle(s, ic, 0.75, y + 0.11, 0.6, MEMBERS[m - 1][2]);
    text(s, t, { x: 1.55, y: y + 0.1, w: 2.2, h: 0.62, fontSize: 16, bold: true, color: C.text2, valign: "middle" });
    text(s, d, { x: 3.75, y: y + 0.1, w: 4.3, h: 0.62, fontSize: 13, color: SLATE, valign: "middle" });
  }
  [["13 / 13", "automated tests pass"], ["44 / 44", "reconciliation checks pass"], ["0", "changes when a day is re-run"]].forEach(([b, l], i) => {
    const y = 1.3 + i * 1.6;
    card(s, 8.7, y, 4.0, 1.4, C.text2);
    text(s, b, { x: 8.95, y: y + 0.15, w: 3.5, h: 0.65, fontSize: 32, bold: true, color: C.background1 });
    text(s, l, { x: 8.95, y: y + 0.8, w: 3.5, h: 0.4, fontSize: 14, color: C.accent6 });
  });
  text(s, "Correct, re-runnable, and every number traceable to its source.", { x: 0.6, y: 6.35, w: 12.1, h: 0.4, fontSize: 16, bold: true, color: RED });

  // 15 ---- Future scope
  s = slide("CONTENT", "Conclusion", "Future scope",
    "Member 5.\nWith more time, these are the next steps in order. First, schedule the Glue job to run every day and send an e-mail if it fails. Second, tighten security: an IAM role limited to this bucket, and S3 versioning for backups. Later: a quality-inspection feed for every order, history of dealer changes, and automated tests on every code change. For much larger data, partition the files by date and move the heavy work to Spark in Glue.");
  [["Next", AMBER, ["Daily schedule (Glue trigger) + SNS alert on failure", "IAM role limited to this bucket", "S3 versioning for backups"]],
   ["Later", STEEL, ["Quality inspection feed for every order", "Dealer history over time (SCD type 2)", "Automated tests in a CI pipeline"]],
   ["At scale", RED, ["Partition Parquet by date in S3", "Iceberg tables for MERGE at scale", "Spark transforms in Glue for big volumes"]]].forEach(([t, col, items], i) => {
    const x = 0.6 + i * 4.1;
    card(s, x, 1.35, 3.8, 4.3);
    badge(s, t.toUpperCase(), x + 0.3, 1.6, 1.6, col);
    text(s, bullets(items), { x: x + 0.3, y: 2.2, w: 3.3, h: 3.3, fontSize: 16 });
  });

  // 16 ---- Thank you
  s = slide("DARK", "Conclusion", "Thank you", "Member 5: Thank you. We are happy to take your questions; each of us will answer on the part we presented.");
  s.addText("Questions are welcome. Each member answers on their own part.", { placeholder: "body" });
  await iconCircle(s, fa.FaCar, 0.7, 0.55, 0.8);
  teamCards(s);

  await pres.writeFile({ fileName: OUT });  // save the .pptx
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
