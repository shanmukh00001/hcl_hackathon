#!/usr/bin/env bash
# Run one batch of the Glue job and wait: scripts/run_glue_batch.sh DAY2
# Uses the keyless AWS login profile "hackathon"; no keys are stored here.
set -u
P="--profile hackathon --region ap-southeast-2"  # AWS CLI profile and region
for try in 1 2 3 4 5 6; do   # Glue may refuse a start for a short while after the previous run finished
  ID=$(aws glue start-job-run --job-name abc-motors-etl --arguments "{\"--batch\":\"$1\"}" $P --query JobRunId --output text) && break  # start the run
  sleep 20
done
[ -n "${ID:-}" ] || { echo "$1: could not start run"; exit 1; }  # give up after 6 tries
while :; do  # poll every 15 s until the run ends
  S=$(aws glue get-job-run --job-name abc-motors-etl --run-id "$ID" $P --query JobRun.JobRunState --output text)
  case $S in SUCCEEDED|FAILED|ERROR|TIMEOUT|STOPPED) break;; esac
  sleep 15
done
echo "$1 $ID $(aws glue get-job-run --job-name abc-motors-etl --run-id "$ID" $P \
  --query 'JobRun.[JobRunState,ExecutionTime,ErrorMessage]' --output text)"
[ "$S" = SUCCEEDED ]  # exit code 0 only on success
