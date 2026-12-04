#!/bin/bash
# A throwaway full-size copy for the write-window rehearsal: the schema, flow_measured and the few tables
# migrations 025 and 028 read. The live database is only read. Usage: window_copy.sh [NAME]
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
N=${1:-pgdt_rehearsal_w1}
LOG=${REH_LOG_DIR:-${TMPDIR:-/tmp}}
t0=$(date +%s)
reh_start "$N" "$REH_POSTGIS"
reh_wait "$N"
echo "container up $(( $(date +%s)-t0 ))s"
reh_from_live pg_dumpall --roles-only | reh_psql "$N" -q -v ON_ERROR_STOP=0 >/dev/null 2>"$LOG/w1_roles.err"
reh_dump_ok "the roles dump" "${PIPESTATUS[0]}"
echo "roles $(( $(date +%s)-t0 ))s"
reh_from_live pg_dump -d lab_database --section=pre-data | reh_psql "$N" -q -v ON_ERROR_STOP=0 >/dev/null 2>"$LOG/w1_schema.err"
reh_dump_ok "the pre-data dump" "${PIPESTATUS[0]}"
echo "schema $(( $(date +%s)-t0 ))s; schema errors: $(grep -c ERROR "$LOG/w1_schema.err")"
reh_from_live pg_dump -d lab_database -a --disable-triggers \
  -t 'public_data.flow_measured*' -t metadata.table_catalog -t metadata.schema_migrations -t lab_data.estimation_run \
  | reh_psql "$N" -q -v ON_ERROR_STOP=1 >/dev/null 2>"$LOG/w1_data.err"
reh_dump_ok "the data dump" "${PIPESTATUS[0]}"
echo "data done $(( $(date +%s)-t0 ))s"
reh_from_live pg_dump -d lab_database --section=post-data | reh_psql "$N" -q -v ON_ERROR_STOP=0 >/dev/null 2>"$LOG/w1_post.err"
reh_dump_ok "the post-data dump" "${PIPESTATUS[0]}"
echo "post-data $(( $(date +%s)-t0 ))s"
reh_psql "$N" -Atc "select count(*) from public_data.flow_measured"
echo done
