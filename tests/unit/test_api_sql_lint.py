"""dt/api builds no SQL statement from a string without a reviewed reason (2026-11-24 re-review, P0; triage in PGDT_state/platform/triage_api_sql_20261124.md).

ruff's S608 flags a statement assembled by f-string, concatenation or %-formatting. Every value a request controls is a bound `%s` parameter in dt/api; what may still be
interpolated is a table or column name picked from a fixed table of the module (an identifier cannot be bound), and each of those lines carries `# noqa: S608 (...)` naming
the table. A new string-built statement in dt/api therefore fails here until its author either binds the value or writes down why it is safe. S608 is enforced for dt/api
only: the rest of dt carries 200 more, which the database-layer plan retires directory by directory (a second ruff call, because the project's ruff config has no per-path select).
"""
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]


def s608(target):
    p = subprocess.run([sys.executable, "-m", "ruff", "check", "--select", "S608", "--isolated", "--no-cache", "--output-format", "concise", str(target)],
                       capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout + p.stderr


def test_dt_api_has_no_unreviewed_string_built_statement():
    code, out = s608(REPO / "dt" / "api")
    assert code == 0, out


def test_a_string_built_query_planted_in_a_dt_api_file_fails_the_check(tmp_path):
    api = tmp_path / "dt" / "api"
    api.mkdir(parents=True)
    (api / "planted.py").write_text(
        "def station(query, key):\n"
        "    return query(f\"SELECT name FROM pub.station WHERE station_key = '{key}'\")\n", encoding="utf-8")
    code, out = s608(api)
    assert code != 0 and "S608" in out and "planted.py" in out, out


def test_the_same_query_with_a_bound_parameter_and_the_same_query_with_a_reason_both_pass(tmp_path):
    api = tmp_path / "dt" / "api"
    api.mkdir(parents=True)
    (api / "bound.py").write_text("def station(query, key):\n    return query('SELECT name FROM pub.station WHERE station_key = %s', (key,))\n", encoding="utf-8")
    (api / "reasoned.py").write_text(
        "def station(query, table):\n"
        "    return query(f'SELECT name FROM {table}')  # noqa: S608 (table from a fixed dict)\n", encoding="utf-8")
    code, out = s608(api)
    assert code == 0, out
