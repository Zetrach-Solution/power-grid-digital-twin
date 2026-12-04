"""The database volume is external in docker-compose.yml: Compose never removes an external volume, so `docker compose down -v`
cannot delete the 76 GB database (the Reviewer's safety item, 2026-10-08). The proof that it holds on a real Docker is
db/rehearsal/external_volume_proof.sh (run on a labelled throwaway volume); this test keeps the file from regressing."""
import pathlib

import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
VOLUME = "pgdt-db-data"
# The volume's name on the host is not written in the repository: compose takes it from .env and refuses to start without it.
NAMED_BY_HOST = "${PGDT_DB_VOLUME_NAME:?set in .env to the warehouse volume's name on this host}"


def problems(compose):
    """What is wrong with how a compose mapping declares the database volume, as a list of sentences."""
    out = []
    vol = (compose.get("volumes") or {}).get(VOLUME)
    if vol is None:
        out.append(f"the volume {VOLUME} is not declared")
    else:
        if vol.get("external") is not True:
            out.append(f"{VOLUME} is not external: `docker compose down -v` would delete it")
        if vol.get("name") not in (VOLUME, NAMED_BY_HOST):
            out.append(f"{VOLUME} does not name its volume explicitly (name: {NAMED_BY_HOST}, the host's name from .env)")
    mounted = [m for svc in (compose.get("services") or {}).values() for m in (svc.get("volumes") or [])
               if isinstance(m, str) and m.startswith(VOLUME + ":")]
    if not mounted:
        out.append(f"no service mounts {VOLUME}")
    return out


def test_the_repository_compose_file_declares_the_database_volume_external():
    compose = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))
    assert problems(compose) == []


def test_the_check_bites_on_a_volume_that_compose_would_delete():
    base = {"services": {"db": {"volumes": [f"{VOLUME}:/var/lib/postgresql/data"]}}}
    assert problems({**base, "volumes": {VOLUME: {"name": VOLUME, "external": True}}}) == []
    assert problems({**base, "volumes": {VOLUME: {"name": NAMED_BY_HOST, "external": True}}}) == []
    assert any("name its volume" in p for p in problems({**base, "volumes": {VOLUME: {"name": "${PGDT_DB_VOLUME_NAME:-x}", "external": True}}}))
    assert any("not external" in p for p in problems({**base, "volumes": {VOLUME: {"name": VOLUME}}}))
    assert any("not external" in p for p in problems({**base, "volumes": {VOLUME: {"name": VOLUME, "external": False}}}))
    assert any("not declared" in p for p in problems(base))
    assert any("name its volume" in p for p in problems({**base, "volumes": {VOLUME: {"external": True}}}))
    assert any("no service mounts" in p for p in problems({"volumes": {VOLUME: {"name": VOLUME, "external": True}}, "services": {"db": {}}}))


def test_the_new_host_step_is_written_where_a_new_host_looks():
    for rel in ("db/BOOTSTRAP.md", "PORTABILITY.md"):
        assert f"docker volume create {VOLUME}" in (REPO / rel).read_text(encoding="utf-8"), rel


# ---- the proof script cannot reach the live database or its project (static: nothing here runs docker) -------------------------
PROOF = (REPO / "db" / "rehearsal" / "external_volume_proof.sh").read_text(encoding="utf-8")
LIB = (REPO / "db" / "rehearsal" / "lib.sh").read_text(encoding="utf-8")
CODE = [l for l in PROOF.splitlines() if not l.lstrip().startswith("#")]


def test_the_proof_script_never_names_the_live_database_or_its_project():
    named = [l for l in CODE if "pgdt-db" in l.lower() or "lab_database" in l.lower() or "202606" in l]
    assert named == [], named


def test_the_proof_script_reaches_docker_only_through_the_library():
    """Zetrach-Solution/power-grid-dt-history#188's rule, which test_rehearsal_lib.py checks for every script in this directory: it sources lib.sh and spells no docker verb."""
    assert '. "$HERE/lib.sh"' in PROOF
    spelled = [l for l in CODE if "docker" in l.lower().replace("docker.exe", "") and "docker-compose" not in l]
    assert spelled == [], spelled


def test_every_compose_call_goes_through_the_one_function_that_checks_the_project():
    calls = [l.strip() for l in CODE if l.strip().startswith("reh_compose ")]
    assert calls == ['reh_compose "$proj" "$file" "$@"'], calls                       # one call, inside cmp()
    assert 'case "$proj" in "$PEXT"|"$PCTL") ;;' in PROOF and "ext.yml|ctl.yml" in PROOF
    downs = [l.strip() for l in CODE if l.strip().startswith("cmp ") and "down -v" in l]
    assert len(downs) == 2, downs                                                    # the control and the external one, both through cmp
    # the library's reh_compose is what passes the project and the file explicitly and guards the name
    body = LIB[LIB.index("reh_compose() {"):LIB.index("# reh_volume_read")]
    assert 'reh_compose_file_ok "$proj" "$file"' in body and body.index("reh_compose_file_ok") < body.index('"$REH_DOCKER" compose')   # file read first
    assert "reh_name_ok \"$proj\"" in body and '--project-name "$proj" --project-directory . -f "$file"' in body


def test_the_proof_script_ignores_the_environment_and_refuses_to_start_on_leftovers():
    assert "unset COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_PROFILES" in PROOF
    assert 'cd "$TMP"' in PROOF and "mktemp -d" in PROOF
    assert "reh_leftovers pgdt_extvol_proof" in PROOF and "already exist: not touching them" in PROOF
    assert 'case "$1" in "$EXT"|"$CTL") ;;' in PROOF                                  # removes only its two, by exact name
    removals = [l for l in CODE if "reh_volume_rm" in l]
    assert len(removals) == 1, removals
    rm_body = LIB[LIB.index("reh_volume_rm() {"):LIB.index("# reh_compose PROJECT")]
    assert "reh_volume_labelled" in rm_body and "without the label" in rm_body        # and only when labelled


def test_git_bash_cannot_rewrite_container_paths_and_the_image_is_validated():
    assert "export MSYS_NO_PATHCONV=1" in LIB                                         # the script sources the library
    assert "/proof" in PROOF and "/d/marker" not in PROOF
    assert "REH_IMAGE is not an image reference" in PROOF


def test_cleanup_is_armed_only_after_the_guards_have_passed():
    guard = PROOF.index("already exist: not touching them")
    arm = PROOF.index("trap cleanup EXIT")
    assert arm > guard                                                                # a refusal cannot delete a pre-existing volume
    assert PROOF.count("trap cleanup EXIT") == 1


def test_no_path_given_to_the_library_is_a_git_bash_temp_path():
    """docker.exe cannot open /tmp/tmp.X (measured in review): the compose file and directory are relative to the cwd."""
    handed = [l for l in CODE if l.strip().startswith(("reh_compose", "reh_volume", "cmp "))]
    assert not [l for l in handed if "$TMP" in l], handed
    assert 'cd "$TMP"' in PROOF
