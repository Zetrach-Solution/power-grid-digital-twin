"""dbt/models/substation_pv.sql: the sums must not depend on the order Postgres reads the rows.

The weight column is double precision, so `numeric * weight` was a float sum, and a float sum changes in its last bits with the order of its addends.
A value that sat on a rounding boundary flipped between two builds (TOHOKU 745.2 / 745.1 kW, found in the D49 rebuild, 2026-10-15).
The fix is that every sum adds exact numerics. The model is the one writer of canonical.substation_pv, the engine's PV input, since migrate_070 retired
the hand-run builder that carried the same statement. Two tests:

* always: the model's sums are over numerics, by reading its SQL text;
* opt in (PGDT_DETERMINISM_CONTAINER=<a THROWAWAY container>): builds the same data twice in two physical row orders and compares, with the old float sum
  as a control that must be order dependent, so the test cannot pass by examining something that never varies.
"""
import os
import pathlib
import re
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SRC = (REPO / "dbt" / "models" / "substation_pv.sql").read_text(encoding="utf-8")
# each source() or ref() call of the model, and the relation the throwaway below holds its rows in (the names the builder read)
RELATIONS = {"{{ source('canonical', 'mesh_substation_allocation') }}": "canonical.mesh_substation_allocation",
             "{{ ref('pv_mesh_1km') }}": "public_data.pv_mesh_1km",
             "{{ source('public_data', 'pv_com_mesh_1km') }}": "public_data.pv_com_mesh_1km"}


def build_statement():
    """The model's statement, its comments out and each source() or ref() call written as the relation it names."""
    body = re.sub(r"--[^\n]*", "", SRC).strip()
    for call, rel in RELATIONS.items():
        assert body.count(call) == 1, call
        body = body.replace(call, rel)
    assert "{{" not in body and "{%" not in body, "the model holds a Jinja block this test does not know"
    m = re.fullmatch(r"(select\s.*?group by a\.utility, a\.station_id)", body, re.S)
    assert m, "the model's statement is not the one this test expects"
    return m.group(1)


def sum_arguments(sql):
    return re.findall(r"\bsum\(([^()]*)\)", sql, re.I)


def test_every_sum_in_the_statement_adds_numerics():
    args = sum_arguments(build_statement())
    assert len(args) == 4, args          # pv_res twice, pv_com twice (pv_total repeats both)
    for a in args:
        assert "::numeric" in a, f"a sum over a float: sum({a})"


def test_the_weight_is_cast_before_it_is_multiplied():
    for a in sum_arguments(build_statement()):
        assert re.search(r"a\.weight::numeric", a), a


def test_no_sum_in_the_statement_is_over_a_bare_double():
    sql = build_statement()
    assert not re.search(r"sum\(\s*[a-z]\.pv_(res|com)_kw\s*\*\s*a\.weight\s*\)", sql)


# ---- opt in: a throwaway Postgres ----
CONTAINER = os.environ.get("PGDT_DETERMINISM_CONTAINER", "")


def psql(sql):
    p = subprocess.run(["docker", "exec", "-i", CONTAINER, "psql", "-U", "postgres", "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-tA", "-F", "|"],
                       input=sql.encode("utf-8"), capture_output=True, timeout=300)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[:400]
    return p.stdout.decode("utf-8").strip()


@pytest.mark.skipif(not CONTAINER, reason="opt in: PGDT_DETERMINISM_CONTAINER names a throwaway Postgres container")
def test_two_builds_in_two_row_orders_give_identical_output():
    label = subprocess.run(["docker", "inspect", "-f", '{{ index .Config.Labels "pgdt.throwaway" }}', CONTAINER], capture_output=True, text=True).stdout.strip()
    assert label == "true", f"{CONTAINER} is not labelled pgdt.throwaway=true; this test creates and drops tables and refuses to run anywhere else"
    stmt = build_statement()
    # The control is the previous shape (float sums, not rounded, so a last-bit difference is visible) fed in an EXPLICIT order: a subquery with ORDER BY is not
    # flattened, so the aggregate adds in that order whatever plan the optimiser likes. It proves that a float sum depends on the order of its addends on this data.
    def control(key):
        return ("SELECT utility, station_id, coalesce(sum(pv_res_kw * weight), 0) AS pv_res_kw, coalesce(sum(pv_com_kw * weight), 0) AS pv_com_kw FROM "
                "(SELECT a.utility, a.station_id, r.pv_res_kw, c.pv_com_kw, a.weight FROM canonical.mesh_substation_allocation a "
                "LEFT JOIN public_data.pv_mesh_1km r ON r.mesh_1km = a.mesh_code LEFT JOIN public_data.pv_com_mesh_1km c ON c.mesh_1km = a.mesh_code "
                f"ORDER BY {key}) j GROUP BY utility, station_id")
    setup = """
DROP SCHEMA IF EXISTS canonical CASCADE; DROP SCHEMA IF EXISTS public_data CASCADE;
CREATE SCHEMA canonical; CREATE SCHEMA public_data;
SELECT setseed(0.42);
CREATE TABLE src_res AS
  SELECT 'm' || g AS mesh_1km, round((random() * 900 + 0.05)::numeric, 1) AS pv_res_kw FROM generate_series(1, 6000) g;
CREATE TABLE src_com AS
  SELECT 'm' || g AS mesh_1km, round((random() * 90 + 0.05)::numeric, 1) AS pv_com_kw FROM generate_series(1, 6000) g;
CREATE TABLE src_alloc AS
  SELECT 'U' || (g % 3) AS utility, 'S' || (g % 40) AS station_id, 'm' || g AS mesh_code,
         CASE WHEN g % 5 = 0 THEN 1.0 ELSE round((random() * 0.9 + 0.05)::numeric, 3)::float8 END AS weight
  FROM generate_series(1, 6000) g;
"""
    psql(setup)
    results = {}
    for name, key in (("forward", "a.mesh_code"), ("reverse", "a.mesh_code DESC"), ("shuffled", "md5(a.mesh_code)")):
        order, o_res, o_com = ("ORDER BY " + key.replace("a.", "")), ("ORDER BY " + key.replace("a.mesh_code", "mesh_1km")), ("ORDER BY " + key.replace("a.mesh_code", "mesh_1km"))
        psql(f"DROP TABLE IF EXISTS canonical.mesh_substation_allocation; CREATE TABLE canonical.mesh_substation_allocation AS SELECT * FROM src_alloc {order};"
             f"DROP TABLE IF EXISTS public_data.pv_mesh_1km; CREATE TABLE public_data.pv_mesh_1km AS SELECT * FROM src_res {o_res};"
             f"DROP TABLE IF EXISTS public_data.pv_com_mesh_1km; CREATE TABLE public_data.pv_com_mesh_1km AS SELECT * FROM src_com {o_com};"
             f"DROP TABLE IF EXISTS out_new; CREATE TABLE out_new AS {stmt};"
             f"DROP TABLE IF EXISTS out_old; CREATE TABLE out_old AS {control(key)};")
        results[name] = (psql("SELECT utility, station_id, pv_res_kw, pv_com_kw, pv_total_kw, n_com_mesh FROM out_new ORDER BY 1, 2"),
                         psql("SELECT utility, station_id, pv_res_kw, pv_com_kw FROM out_old ORDER BY 1, 2"))
    new = {k: v[0] for k, v in results.items()}
    assert len(set(new.values())) == 1 and new["forward"], "the numeric build differs between row orders"
    floats = {k: v[1] for k, v in results.items()}
    assert len(set(floats.values())) > 1, "the control did not vary: the float sum was order independent on this data, so this test proves nothing; enlarge the data"
