"""db/pub/hash_fill1.py: the proof that reopening a sealed run changed only what it was meant to. No database: the reader is faked, and each way of failing the proof is planted."""
import copy
import hashlib
import json
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "db" / "pub"))
import hash_fill1 as hf  # noqa: E402

from dt.core import seal  # noqa: E402

RUN = "r1"
TAB = chr(9)


def row(text, label):
    return hashlib.md5(text.encode()).hexdigest() + TAB + label


class Fake:
    """A database of tables, each a list of (text, label): answers the two statements the module sends."""

    def __init__(self, tables=None):
        self.tables = tables or {t: [(f"{t} row {i}", f"n{i}") for i in range(3)] for t in seal.FILL_1_TABLES}
        self.sql = []
        self.sha = "s" * 64
        self.build_sha = "s" * 64

    def __call__(self, sql):
        self.sql.append(sql)
        if sql.startswith("SELECT DISTINCT t.file_sha256"):
            return self.sha
        if sql.startswith("SELECT t.key_numbers_sha256"):
            return self.build_sha
        table = sql.split(" FROM ")[1].split(" ")[0]
        rows = self.tables[table]
        if sql.startswith("SELECT count(*)"):
            digests = sorted(hashlib.md5(t.encode()).hexdigest() for t, _ in rows)
            return f"{len(rows)}{TAB}{hashlib.md5(''.join(digests).encode()).hexdigest()}" if rows else f"0{TAB}"
        return "\n".join(sorted(hashlib.md5(t.encode()).hexdigest() + TAB + l for t, l in rows))


def snap(db=None):
    return hf.snapshot("pgdt_pub", RUN, read=db or Fake())


def test_the_snapshot_covers_every_fill_1_table_and_names_the_rows_of_the_two_row_level_tables():
    s = snap()
    assert set(s["tables"]) == set(seal.FILL_1_TABLES) and set(s["rows"]) == set(hf.ROW_LEVEL)
    assert all(v["rows"] == 3 for v in s["tables"].values()) and all(TAB in r for rows in s["rows"].values() for r in rows)


def test_an_identical_database_compares_clean_and_the_statements_only_read_the_run():
    db = Fake()
    assert hf.compare(snap(db), snap(Fake())) == []
    assert all(sql.startswith("SELECT") and f"t.run_id = '{RUN}'" in sql for sql in db.sql)


def test_the_two_row_level_tables_may_gain_rows_and_the_gain_is_named():
    db = Fake()
    before = snap(db)
    db.tables["pub.key_number"] = db.tables["pub.key_number"] + [("headroom.share_of_hours 90", "headroom.share_of_hours")]
    db.tables["metadata.build_definition"] = db.tables["metadata.build_definition"] + [("legend_scale_mw 12", "legend_scale_mw"), ("seal_history_1 x", "seal_history_1")]
    after = snap(db)
    assert hf.compare(before, after) == []
    assert hf.added(before, after) == {"pub.key_number": ["headroom.share_of_hours"], "metadata.build_definition": ["legend_scale_mw", "seal_history_1"]}


@pytest.mark.parametrize("table", [t for t in seal.FILL_1_TABLES if t not in hf.ROW_LEVEL])
def test_one_changed_byte_in_any_other_table_is_caught(table):
    db = Fake()
    before = snap(db)
    db.tables[table][1] = (db.tables[table][1][0] + "x", db.tables[table][1][1])
    problems = hf.compare(before, snap(db))
    assert len(problems) == 1 and problems[0].startswith(f"{table}: changed")


def test_a_row_added_to_any_other_table_is_caught_as_is_a_removed_or_changed_row_of_the_two():
    db = Fake()
    before = snap(db)
    db.tables["pub.station"].append(("a new station", "z"))
    assert any(p.startswith("pub.station: changed") for p in hf.compare(before, snap(db)))
    db = Fake()
    removed = snap(db)
    db.tables["metadata.build_definition"] = db.tables["metadata.build_definition"][1:]
    assert any("build_definition: 1 row(s)" in p for p in hf.compare(removed, snap(db)))
    db = Fake()
    changed = snap(db)
    db.tables["pub.key_number"][0] = ("pub.key_number row 0 edited", "n0")
    assert any("key_number: 1 row(s)" in p for p in hf.compare(changed, snap(db)))


def test_snapshots_of_different_runs_or_with_a_table_missing_do_not_compare():
    a = snap()
    b = copy.deepcopy(a)
    b["run_id"] = "r2"
    assert any("different runs" in p for p in hf.compare(a, b))
    c = copy.deepcopy(a)
    del c["tables"]["pub.station"]
    assert any("pub.station: missing" in p for p in hf.compare(a, c))


def test_the_command_line_writes_a_snapshot_and_exits_one_on_a_violation(tmp_path, monkeypatch, capsys):
    db = Fake()
    real = hf.snapshot
    monkeypatch.setattr(hf, "snapshot", lambda name, run: real(name, run, read=db))
    monkeypatch.setattr(hf.apply_pub, "container", lambda: "pgdt_pub")
    before = tmp_path / "before.json"
    assert hf.main(["snapshot", "--run-id", RUN, "--out", str(before)]) == 0 and json.loads(before.read_text(encoding="utf-8"))["run_id"] == RUN
    after = tmp_path / "after.json"
    db.tables["pub.key_number"].append(("headroom.n_no_value 1922", "headroom.n_no_value"))
    db.sha = db.build_sha = hf.key_file_sha(REPO / "docs" / "key_numbers.json")
    assert hf.main(["snapshot", "--run-id", RUN, "--out", str(after)]) == 0
    key_args = ["--added-keys", "headroom.n_no_value", "--key-file", str(REPO / "docs" / "key_numbers.json")]
    with pytest.raises(SystemExit, match="compare needs"):
        hf.main(["compare", str(before), str(after)])
    assert hf.main(["compare", str(before), str(after)] + key_args) == 0 and "OK: 17 tables identical" in capsys.readouterr().out
    db.tables["pub.finding"][0] = ("tampered", "n0")
    tampered = tmp_path / "tampered.json"
    hf.main(["snapshot", "--run-id", RUN, "--out", str(tampered)])
    assert hf.main(["compare", str(before), str(tampered)] + key_args) == 1 and "NOT THE ADDITIVE CHANGE" in capsys.readouterr().out


def test_a_bad_run_id_and_a_container_that_is_not_the_publication_database_are_refused(monkeypatch, tmp_path):
    with pytest.raises(SystemExit, match="refusing run id"):
        hf.main(["snapshot", "--run-id", "r1'; DROP", "--out", str(tmp_path / "x.json")])
    monkeypatch.setenv("DT_PUB_CONTAINER", "pgdt-db")
    with pytest.raises(SystemExit, match="refusing container"):
        hf.main(["snapshot", "--run-id", RUN, "--out", str(tmp_path / "x.json")])


NEW = ["headroom.share_of_hours", "headroom.reached_index"]


def with_new_keys(db, keys=NEW):
    for k in keys:
        db.tables["pub.key_number"].append((f"{k} 1", k))
    db.sha = db.build_sha = "n" * 64
    return db


def test_the_key_numbers_may_move_to_one_new_file_sha_when_only_the_named_keys_were_added():
    before = snap(Fake())
    after = snap(with_new_keys(Fake()))
    assert hf.compare(before, after, NEW, "n" * 64) == []


def test_a_split_or_wrong_file_sha_or_other_added_keys_fail_the_key_number_proof():
    before = snap(Fake())
    after = snap(with_new_keys(Fake()))
    assert any("file_sha256" in p for p in hf.compare(before, after, NEW, "o" * 64))                 # not the committed file's digest
    split = copy.deepcopy(after)
    split["key_shas"] = ["n" * 64, "s" * 64]
    assert any("file_sha256" in p for p in hf.compare(before, split, NEW, "n" * 64))                 # two values
    assert any("added keys" in p for p in hf.compare(before, after, NEW[:1], "n" * 64))              # one key too many
    assert any("added keys" in p for p in hf.compare(before, after, NEW + ["x.y"], "n" * 64))        # one key missing
    moved = with_new_keys(Fake())
    moved.tables["pub.key_number"][0] = ("pub.key_number row 0 edited", "n0")                        # an old value changed
    assert any("key_number: 1 row(s)" in p for p in hf.compare(before, snap(moved), NEW, "n" * 64))


def test_the_key_number_row_digest_leaves_the_file_sha_out_and_the_sha_has_its_own_query():
    assert "file_sha256" not in hf.rows_sql("pub.key_number", RUN) and "t.value" in hf.rows_sql("pub.key_number", RUN)
    assert "file_sha256" in hf.key_shas_sql(RUN) and hf.key_file_sha(REPO / "docs" / "key_numbers.json") == hf.key_file_sha(REPO / "docs" / "key_numbers.json")


def test_build_info_may_move_only_its_key_numbers_digest_and_only_to_the_committed_files():
    before = snap(Fake())
    ok = snap(with_new_keys(Fake()))
    assert hf.compare(before, ok, NEW, "n" * 64) == []
    assert "key_numbers_sha256" in hf.table_sql(hf.BUILD_INFO, RUN) and "key_numbers_sha256" not in hf.table_sql("pub.finding", RUN)
    moved = with_new_keys(Fake())
    moved.build_sha = "o" * 64                                                                      # a digest that is not the committed file's
    assert any("key_numbers_sha256" in p for p in hf.compare(before, snap(moved), NEW, "n" * 64))
    stale = with_new_keys(Fake())
    stale.build_sha = "s" * 64                                                                      # left at the old digest
    assert any("key_numbers_sha256" in p for p in hf.compare(before, snap(stale), NEW, "n" * 64))
    other = with_new_keys(Fake())
    other.tables[hf.BUILD_INFO][0] = ("another column of build_info changed", "n0")                 # any other difference in build_info
    assert any(p.startswith(hf.BUILD_INFO + ": changed") for p in hf.compare(before, snap(other), NEW, "n" * 64))
    empty = copy.deepcopy(before)
    empty["build_info_shas"] = []                                                                   # no recorded digest to move from
    assert any("the first snapshot holds" in p for p in hf.compare(empty, ok, NEW, "n" * 64))


def test_the_product_text_may_be_named_as_expected_to_change_and_nothing_else_may():
    before = snap(Fake())
    changed = Fake()
    changed.tables["pub.product_copy"][0] = ("a copy row reloaded from main", "n0")
    after = snap(changed)
    assert any(p.startswith("pub.product_copy: changed") for p in hf.compare(before, after))                       # unnamed: still a violation
    assert hf.compare(before, after, expect_changed=("pub.product_copy",)) == []
    assert hf.changed_tables(before, after, ("pub.product_copy",)) == ["pub.product_copy: 3 rows before, 3 after"]
    other = Fake()
    other.tables["pub.finding"][0] = ("tampered", "n0")
    assert any(p.startswith("pub.finding: changed") for p in hf.compare(before, snap(other), expect_changed=("pub.product_copy",)))      # naming the copy excuses only the copy
    with pytest.raises(ValueError, match="may be expected to change"):
        hf.compare(before, after, expect_changed=("pub.finding",))
