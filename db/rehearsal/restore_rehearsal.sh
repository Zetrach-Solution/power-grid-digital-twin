#!/bin/bash
# Restore measurement: the backup's own format (pg_dump -Fc), restored with pg_restore into a throwaway.
# proprietary (the NDA smart-meter data) is excluded from the dump, so it never lands in a file or a
# throwaway. Usage: restore_rehearsal.sh [NAME]   Output: the dump file name, the timings, RESTOREDONE.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
N=${1:-pgdt_rehearsal_restore}
LOG=${REH_LOG_DIR:-${TMPDIR:-/tmp}}
D="$LOG/restore_rehearsal.dump"
# The dump is about 2 GB: removed on exit unless REH_KEEP_DUMP=1.
trap '[ "${REH_KEEP_DUMP:-0}" = 1 ] || rm -f "$D"' EXIT
t0=$(date +%s)
reh_from_live pg_dump -d lab_database -Fc -N proprietary > "$D"
reh_dump_ok "the custom-format dump" "$?"
echo "dump (-Fc, no proprietary): $(( $(date +%s)-t0 ))s, $(wc -c < "$D") bytes"
t1=$(date +%s)
reh_start "$N" "$REH_POSTGIS"
reh_wait "$N"
reh_from_live pg_dumpall --roles-only | reh_psql "$N" -q >/dev/null 2>&1
reh_dump_ok "the roles dump" "${PIPESTATUS[0]}"
reh_cp "$D" "$N:/tmp/r.dump"
echo "container ready + dump copied in: $(( $(date +%s)-t1 ))s"
t2=$(date +%s)
reh_exec "$N" pg_restore -U postgres -d lab_database --no-owner -j 4 /tmp/r.dump > "$LOG/restore_rehearsal.out" 2>&1
echo "pg_restore -j 4: exit $?, $(( $(date +%s)-t2 ))s, lines with 'error': $(grep -c error "$LOG/restore_rehearsal.out")"
reh_psql "$N" -Atc "select count(*) from public_data.flow_measured; select pg_size_pretty(pg_database_size('lab_database'))"
echo RESTOREDONE
