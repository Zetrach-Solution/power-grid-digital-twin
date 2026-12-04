"""The shared role list (governance/role_probes.py) states decision 0003 and nothing else.

Both checkers read this list, the superuser side and the agent's own session,
so a mistake here would be asserted twice. These tests pin it to the decision.
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "governance"))
from role_probes import APPENDS, EST, GRID_PROBES, PLAT, PROBES, needs_grid, stray_writes_sql  # noqa: E402

_WRITE = re.compile(r"^\s*(INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE)\s+([a-z_]+)\.([a-z_]+)", re.I)
REGISTRY = ("lab_data.run_registration", "lab_data.run_input", "lab_data.champion")


def _probes(role, expect):
    return [sql for _, e, sql in PROBES[role] if e == expect]


def test_estimation_reads_validation_truth():
    assert any("validation." in sql for sql in _probes(EST, "ok") if sql.lstrip().startswith("SELECT"))


def test_no_estimation_probe_expects_a_validation_read_refused():
    assert not [sql for sql in _probes(EST, "denied")
                if sql.lstrip().startswith("SELECT") and "validation." in sql]


def test_both_roles_are_refused_proprietary():
    for role in (EST, PLAT):
        assert any("proprietary." in sql for sql in _probes(role, "denied"))
        assert not any("proprietary." in sql for sql in _probes(role, "ok"))


def test_every_estimation_write_allowed_is_inside_exp_estimation_or_an_append():
    # The one exception is appending run registrations (migrate_019, option A):
    # INSERT into the tables in APPENDS, and nothing else.
    for sql in _probes(EST, "ok"):
        m = _WRITE.match(sql)
        if m and m.group(2) != "exp_estimation":
            assert m.group(1).upper().startswith("INSERT"), sql
            assert f"{m.group(2)}.{m.group(3)}" in APPENDS[EST], sql


def test_estimation_appends_to_the_two_run_logs_and_nothing_else():
    assert set(APPENDS) == {EST}
    assert set(APPENDS[EST]) == {"lab_data.run_registration", "lab_data.run_input"}
    ok = _probes(EST, "ok")
    for t in APPENDS[EST]:
        assert any(sql.startswith(f"INSERT INTO {t} ") for sql in ok), t


def test_estimation_cannot_rewrite_the_logs_or_promote():
    denied = _probes(EST, "denied")
    for t in APPENDS[EST]:
        assert any(sql.startswith(f"UPDATE {t} ") for sql in denied), t
        assert f"DELETE FROM {t} WHERE false;" in denied
    assert any(sql.startswith("INSERT INTO lab_data.champion ") for sql in denied)
    assert any(sql.startswith("UPDATE lab_data.champion ") for sql in denied)


def test_platform_reads_the_run_registry_and_cannot_promote():
    ok = " ".join(_probes(PLAT, "ok"))
    for t in REGISTRY:
        assert f"FROM {t} " in ok, t
    assert any(sql.startswith("INSERT INTO lab_data.champion ") for sql in _probes(PLAT, "denied"))


def test_the_stray_write_query_exempts_only_insert_on_the_appends():
    sql = stray_writes_sql(EST)
    allowed = ", ".join(f"'{t}'" for t in APPENDS[EST])
    assert sql.count(allowed) == 1
    assert sql.index("'INSERT')") < sql.index(allowed) < sql.index("'UPDATE')")
    assert "has_any_column_privilege" in sql
    assert "'lab_data.champion'" not in sql


def test_the_stray_write_query_for_a_role_without_appends_exempts_nothing():
    assert "NOT IN ('')" in stray_writes_sql(PLAT)


def test_estimation_is_refused_writes_to_the_estimate_and_outside_its_schema():
    schemas = {_WRITE.match(sql).group(2) for sql in _probes(EST, "denied") if _WRITE.match(sql)}
    assert {"lab_data", "validation", "public_data", "staging"} <= schemas
    assert "DELETE FROM lab_data.estimated_demand WHERE false;" in _probes(EST, "denied")


def test_both_roles_read_the_grid_and_neither_writes_it():
    for role in (EST, PLAT):
        ok = [sql for _, e, sql in PROBES[role] if e == "ok" and needs_grid(sql)]
        denied = [sql for _, e, sql in PROBES[role] if e == "denied" and needs_grid(sql)]
        assert any("grid.cell_500m" in sql for sql in ok), role
        assert any("grid.crosswalk_substation" in sql for sql in ok), role
        assert any(sql.startswith("DELETE FROM grid.cell_500m") for sql in denied), role
        assert any(sql.startswith("DELETE FROM grid.crosswalk_substation") for sql in denied), role


def test_a_grid_probe_never_selects_star():
    # after an h3-pg rollback SELECT * on grid.cell_500m fails outright (db/Dockerfile)
    assert GRID_PROBES and not [sql for _, _, sql in GRID_PROBES if "SELECT *" in sql.upper()]


def test_needs_grid_matches_the_schema_name_only():
    assert needs_grid("SELECT 1 FROM grid.cell_500m")
    assert not needs_grid("SELECT 1 FROM lab_data.run_registration")
    assert not needs_grid("SELECT 1 FROM subgrid.t")
