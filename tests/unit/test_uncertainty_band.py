"""The frozen uncertainty band: the check passes on the pin and bites on any change (IWA-93)."""
import pathlib
import re

from dt.validate import uncertainty_band as U


def _live():
    return [list(r) for r in U.ROWS], U.MD5, [list(s) for s in U.SCHEMA]


def test_the_pin_passes():
    assert U.compare(*_live()) == []


def test_a_changed_value_fails():
    rows, md5, schema = _live()
    rows[0][3] = "0.4212"
    got = U.compare(rows, md5, schema)
    assert any("missing or changed" in p for p in got) and any("not in the pin" in p for p in got)


def test_a_duplicated_row_fails():
    rows, md5, schema = _live()
    assert any("not in the pin" in p for p in U.compare(rows + [rows[0]], md5, schema))


def test_a_changed_md5_fails():
    rows, _, schema = _live()
    assert any("md5" in p for p in U.compare(rows, "0" * 32, schema))


def test_a_changed_schema_fails():
    rows, md5, schema = _live()
    schema[3] = ["q10", "double precision"]
    assert any("columns" in p for p in U.compare(rows, md5, schema))


def test_an_empty_table_fails():
    got = U.compare([], "", [list(s) for s in U.SCHEMA])
    assert any("empty" in p for p in got) and any("md5" in p for p in got)


def test_the_module_has_no_write_path():
    src = pathlib.Path(U.__file__).read_text(encoding="utf-8")
    code = src.split('"""', 2)[2]          # the docstring may describe writes; the code may not
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|TRUNCATE|DROP|ALTER|CREATE)\b", code)
