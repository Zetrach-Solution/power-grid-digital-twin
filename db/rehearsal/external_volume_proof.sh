#!/bin/bash
# Proof that `docker compose down -v` does not delete an EXTERNAL volume, on a labelled throwaway volume.
#
# Like every script in this directory it reaches docker ONLY through lib.sh (Zetrach-Solution/power-grid-dt-history#188's rule, tested by
# tests/unit/test_rehearsal_lib.py): the library's name guard (pgdt_ then lowercase, never a live container) applies to every
# project, volume and container this script names.
#
# What it can touch, and how that is held:
#   * Every name is pgdt_extvol_proof*. Every compose call goes through cmp(), which checks the project name against the two
#     allowed ones and then calls reh_compose, which passes --project-name, --project-directory . and -f explicitly (never a
#     project from the environment or a .env file); the script runs in its own empty temp directory and unsets
#     COMPOSE_PROJECT_NAME / COMPOSE_FILE / COMPOSE_PROFILES (paths are relative to that directory: docker.exe cannot open a
#     Git Bash /tmp path).
#   * It refuses to start if a volume or container named pgdt_extvol_proof* exists (reh_leftovers).
#   * It removes a volume only through reh_volume_rm, which refuses one that lacks the label pgdt.throwaway=true; the trap that
#     does so is armed only after the guards have passed.
#   * Containers have no network, run `sleep`, and carry the label. No host path is mounted.
#
# What it shows, in order:
#   1. a CONTROL volume that Compose manages (not external): `down -v` DELETES it. The proof can fail.
#   2. an EXTERNAL volume (created beforehand, as docker-compose.yml now declares the database volume): `down -v` leaves it, and
#      the marker file written into it before is still readable afterwards.
# Usage: bash db/rehearsal/external_volume_proof.sh   (needs one local image; REH_IMAGE overrides the default)
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PATH_SEPARATOR COMPOSE_ENV_FILES
IMG="${REH_IMAGE:-pgdt-postgis-h3:16-3.4-h3.4.2.2}"
[[ "$IMG" =~ ^[A-Za-z0-9][A-Za-z0-9._/:@-]*$ ]] || { echo "FAIL: REH_IMAGE is not an image reference"; exit 2; }
PEXT=pgdt_extvol_proof
PCTL=pgdt_extvol_proof_ctl
EXT=pgdt_extvol_proof_ext
CTL=pgdt_extvol_proof_ctl_data
LABEL="$REH_LABEL_KEY=true"
TMP=$(mktemp -d) || exit 2
trap 'cd / && rm -rf "$TMP"' EXIT      # until the guards pass, the only thing to undo is this directory
cd "$TMP" || exit 2
fail() { echo "FAIL: $*"; exit 1; }
# cmp PROJECT FILE ARGS...: the only way this script calls compose
cmp() {
  local proj="$1" file="$2"; shift 2
  case "$proj" in "$PEXT"|"$PCTL") ;; *) fail "refusing to run compose in project '$proj'" ;; esac
  case "$file" in ext.yml|ctl.yml) ;; *) fail "refusing an unexpected compose file '$file'" ;; esac
  reh_compose "$proj" "$file" "$@"
}
rmvol() {
  case "$1" in "$EXT"|"$CTL") ;; *) fail "refusing to remove volume '$1'" ;; esac
  reh_volume_rm "$1"
}
cleanup() {
  [ -f "$TMP/ext.yml" ] && cmp "$PEXT" ext.yml down >/dev/null 2>&1
  [ -f "$TMP/ctl.yml" ] && cmp "$PCTL" ctl.yml down >/dev/null 2>&1
  rmvol "$EXT"; rmvol "$CTL"
  cd / && rm -rf "$TMP"
}

reh_image_present "$IMG" || fail "image $IMG is not present locally (set REH_IMAGE)"
left=$(reh_leftovers pgdt_extvol_proof); [ "$left" = "0" ] || fail "$left volume(s) or container(s) named pgdt_extvol_proof* already exist: not touching them"
# Only now may cleanup remove anything: a refusal above must never delete a pre-existing volume that happens to carry these names.
trap cleanup EXIT

cat > ext.yml <<EOF
name: $PEXT
services:
  t:
    image: $IMG
    entrypoint: ["sleep", "600"]
    network_mode: none
    labels: ["$LABEL"]
    volumes: ["$EXT:/proof"]
volumes:
  $EXT:
    external: true
    name: $EXT
EOF
cat > ctl.yml <<EOF
name: $PCTL
services:
  t:
    image: $IMG
    entrypoint: ["sleep", "600"]
    network_mode: none
    labels: ["$LABEL"]
    volumes: ["$CTL:/proof"]
volumes:
  $CTL:
    name: $CTL
    labels: ["$LABEL"]
EOF

echo "== 1. control: a volume Compose manages"
cmp "$PCTL" ctl.yml up -d >/dev/null 2>&1 || fail "control up"
reh_volume_exists "$CTL" && reh_volume_labelled "$CTL" || fail "control volume missing or unlabelled after up"
cmp "$PCTL" ctl.yml exec -T t sh -c 'echo marker > /proof/marker' || fail "control write"
cmp "$PCTL" ctl.yml down -v >/dev/null 2>&1
reh_volume_exists "$CTL" && fail "the control volume SURVIVED down -v: the proof cannot tell the two cases apart"
echo "   down -v deleted the managed volume (as it must for the proof to mean anything)"

echo "== 2. an external volume, created beforehand"
reh_volume_create "$EXT" || fail "create external"
cmp "$PEXT" ext.yml up -d >/dev/null 2>&1 || fail "external up"
cmp "$PEXT" ext.yml exec -T t sh -c 'echo marker > /proof/marker' || fail "external write"
cmp "$PEXT" ext.yml down -v >/dev/null 2>&1
reh_volume_exists "$EXT" || fail "the EXTERNAL volume was deleted by down -v"
got=$(reh_volume_read "$EXT" "$IMG" marker)
[ "$got" = "marker" ] || fail "the external volume survived but its marker is gone (got '$got')"
echo "   down -v left the external volume, and its marker is still readable"
echo "PROOF OK"
