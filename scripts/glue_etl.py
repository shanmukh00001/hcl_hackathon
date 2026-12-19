"""AWS Glue entry point: run one batch of the tested pipeline against S3.

Job arguments: --bucket <name> --batch DAY1|DAY2|DAY3
  reads   s3://<bucket>/raw/<batch>/, reference/, scripts/carmfg.zip (pipeline code), state/carmfg.duckdb
  writes  silver/<table>/<table>.parquet, gold/<table>/<table>.parquet, kpi/, audit/, reports/, state/carmfg.duckdb
Runs must be sequential (job MaxConcurrentRuns = 1): each batch merges into the state left by the previous one.
"""

import argparse
import logging
import shutil
import sys
import zipfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

SILVER = ["calendar", "plant", "dealer", "model", "defect_code", "fx_rate", "vehicle",
          "production_order", "production_change", "sales_line"]

p = argparse.ArgumentParser()
p.add_argument("--bucket", required=True)
p.add_argument("--batch", required=True)
args, _ = p.parse_known_args()  # Glue adds its own arguments (--JOB_ID, ...); ignore them

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
log = logging.getLogger("glue_etl")
log.info("python %s, batch %s, bucket %s", sys.version.split()[0], args.batch, args.bucket)

s3 = boto3.client("s3")
work = Path("/tmp/carmfg")
shutil.rmtree(work, ignore_errors=True)
work.mkdir(parents=True)


def download_prefix(prefix: str, dest: Path) -> int:
    n = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=args.bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            target = dest / obj["Key"][len(prefix):]
            target.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(args.bucket, obj["Key"], str(target))
            n += 1
    return n


def upload_dir(local: Path, prefix: str) -> None:
    for f in local.rglob("*"):
        if f.is_file():
            s3.upload_file(str(f), args.bucket, f"{prefix}{f.relative_to(local).as_posix()}")


# 1. code, raw batch, seeds, previous state
code = work / "code"
s3.download_file(args.bucket, "scripts/carmfg.zip", str(work / "carmfg.zip"))
zipfile.ZipFile(work / "carmfg.zip").extractall(code)
sys.path.insert(0, str(code))
if download_prefix(f"raw/{args.batch}/", work / "data" / "landing" / args.batch) == 0:
    raise FileNotFoundError(f"no files under s3://{args.bucket}/raw/{args.batch}/")
download_prefix("reference/", work / "data" / "reference")
db = work / "carmfg.duckdb"
try:
    s3.download_file(args.bucket, "state/carmfg.duckdb", str(db))
    log.info("previous state loaded")
except ClientError as exc:
    if exc.response["Error"]["Code"] not in ("404", "NoSuchKey"):
        raise
    log.info("no previous state: first batch")

from pipeline.export import AUDIT_TABLES  # noqa: E402  (code arrives from S3 above)
from pipeline.run import connect, run_batch  # noqa: E402

# 2. bronze -> silver -> gold in one transaction; on failure the batch is rolled back and logged as FAILED
out = work / "out"
con = connect(db)
error = None
try:
    run_batch(con, work / "data" / "landing", args.batch, out)
    # one folder per table so the Glue crawler makes one Athena table each (audit feeds the CDC/reconciliation page)
    for schema, tables in (("silver", SILVER), ("audit", AUDIT_TABLES)):
        for t in tables:
            (out / schema / t).mkdir(parents=True, exist_ok=True)
            con.execute(f"COPY {schema}.{t} TO '{(out / schema / t / f'{t}.parquet').as_posix()}' (FORMAT parquet)")
except Exception as exc:  # keep the FAILED run-log row in state, then fail the job
    error = exc
finally:
    con.close()

# 3. publish: state always (it holds the run log), data only on success
s3.upload_file(str(db), args.bucket, "state/carmfg.duckdb")
if error:
    raise error
for sub in ("silver", "gold", "kpi", "audit"):
    upload_dir(out / sub, f"{sub}/")
s3.upload_file(str(out / "run_report.html"), args.bucket, f"reports/run_report_{args.batch}.html")
s3.upload_file(str(out / "athena_ddl.sql"), args.bucket, "reports/athena_ddl.sql")
log.info("batch %s published to s3://%s", args.batch, args.bucket)
