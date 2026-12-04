#!/bin/bash
# A rehearsal database for the grid migrations: the live schema, the data 026 and 027 and the PV tables
# need, then 026 and 027 applied (about 14 minutes). Never pgdt-db or the frozen database: the live
# database is only read, with pg_dump (db/rehearsal/lib.sh enforces it). Usage: grid_rehearsal.sh [NAME]
#
# The image is the repository's own db/Dockerfile, built once:
#   docker build -t pgdt-rehearsal-h3:w1 -f db/Dockerfile db/
set -u
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../.." && pwd)
. "$HERE/lib.sh"
N=${1:-pgdt_grid}
IMAGE=${REH_H3_IMAGE:-pgdt-rehearsal-h3:w1}
LOG=${REH_LOG_DIR:-${TMPDIR:-/tmp}}
t0=$(date +%s)
reh_start "$N" "$IMAGE"
reh_wait "$N"
reh_from_live pg_dumpall --roles-only | reh_psql "$N" -q >/dev/null 2>&1
reh_dump_ok "the roles dump" "${PIPESTATUS[0]}"
reh_from_live pg_dump -d lab_database -s | reh_psql "$N" -q >/dev/null 2>"$LOG/grid_schema.err"
reh_dump_ok "the schema dump" "${PIPESTATUS[0]}"
reh_h3_guard "$LOG/grid_schema.err"
echo "schema $(( $(date +%s)-t0 ))s, errors $(grep -c ERROR "$LOG/grid_schema.err")"
reh_from_live pg_dump -d lab_database -a --disable-triggers --extra-float-digits=3 \
  -t canonical.substation_voronoi -t public_data.admin_boundaries -t public_data.pv_mesh_1km -t public_data.pv_com_mesh_1km \
  -t canonical.mesh_substation_allocation -t canonical.substation_pv -t validation.station_key_map -t lab_data.substation_master \
  | reh_psql "$N" -q -v ON_ERROR_STOP=0 >/dev/null 2>"$LOG/grid_data.err"
reh_dump_ok "the data dump" "${PIPESTATUS[0]}"
echo "data $(( $(date +%s)-t0 ))s, errors $(grep -c ERROR "$LOG/grid_data.err")"
reh_psql "$N" -Atc "CREATE EXTENSION IF NOT EXISTS h3; CREATE EXTENSION IF NOT EXISTS h3_postgis CASCADE;" >/dev/null 2>&1
for f in migrate_026_grid_registry migrate_027_grid_crosswalks; do
  reh_cp "$ROOT/db/$f.sql" "$N:/tmp/$f.sql"
  s=$(date +%s); reh_psql "$N" -v ON_ERROR_STOP=1 -f "/tmp/$f.sql" >"$LOG/$f.out" 2>&1
  echo "$f: exit $?, $(( $(date +%s)-s ))s"
done
echo GRIDREADY
