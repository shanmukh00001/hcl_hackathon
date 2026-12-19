#!/usr/bin/env bash
# Create the KPI views in Athena: scripts/athena_views.sh   (re-runnable: CREATE OR REPLACE VIEW)
# Uses the keyless AWS login profile "hackathon"; no keys are stored here.
set -u
P="--profile hackathon --region ap-southeast-2"
OUT="s3://abc-motors-dw-632715758784/athena-results/"
SQL_FILE="$(dirname "$0")/../sql/athena_kpi_views.sql"

# one statement per Athena call; drop comment lines, split on ';'
sed 's/--.*$//' "$SQL_FILE" | tr '\n' ' ' | tr ';' '\n' | while read -r stmt; do
  [ -z "${stmt// /}" ] && continue
  Q=$(aws athena start-query-execution --query-string "$stmt" --work-group primary \
      --result-configuration OutputLocation=$OUT $P --query QueryExecutionId --output text) || exit 1
  while :; do
    S=$(aws athena get-query-execution --query-execution-id "$Q" $P --query QueryExecution.Status.State --output text)
    case $S in SUCCEEDED|FAILED|CANCELLED) break;; esac
    sleep 1
  done
  echo "$S  $(echo "$stmt" | grep -o 'VIEW [a-z_.]*')"
  [ "$S" = SUCCEEDED ] || { aws athena get-query-execution --query-execution-id "$Q" $P \
      --query QueryExecution.Status.StateChangeReason --output text; exit 1; }
done
