"""p0's check mode, the helper behind it, and p0's sort order (IWA-110, IWA-132). No database.

The check itself needs the database, so it is proved by running it. These tests pin what
can be checked without one:
- the helper compares against HEAD, fails an empty rebuild, and refuses a rebuild
  written over the committed file;
- check mode writes only into a scratch directory under the temp directory, and never
  records a constant;
- p0 names each output by its full path and is wired to all of that;
- every sort feeding p0's de-duplication is by byte, not by the server's locale."""
import pathlib
import re
import subprocess
import tempfile

from dt.calib import regen_check as rc

ROOT = pathlib.Path(__file__).resolve().parents[2]
P0 = ROOT / "dt" / "calib" / "p0_phantom_lf.py"


def _files(d, **content):
    d.mkdir(parents=True, exist_ok=True)
    for name, text in content.items():
        (d / name).write_bytes(text.encode("utf-8"))
    return d


def _on_disk(path):
    path = pathlib.Path(path)
    return path.read_bytes() if path.exists() else None


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "core.autocrlf=false", *args], check=True, capture_output=True)


def test_identical_files_pass(tmp_path):
    new = _files(tmp_path / "new", **{"a.csv": "x,1\n"})
    old = _files(tmp_path / "old", **{"a.csv": "x,1\n"})
    assert rc.compare_files({old / "a.csv": new / "a.csv"}, _on_disk) == []
    assert rc.report([], "test") == 0


def test_a_changed_byte_a_missing_file_or_a_write_over_the_committed_file_is_reported(tmp_path):
    new = _files(tmp_path / "new", **{"a.csv": "x,1\n", "c.csv": "z\n"})
    old = _files(tmp_path / "old", **{"a.csv": "x,1\r\n", "b.csv": "y\n", "d.csv": "w\n"})
    outputs = {old / "a.csv": new / "a.csv", old / "b.csv": new / "b.csv",
               old / "c.csv": new / "c.csv", old / "d.csv": old / "d.csv"}
    problems = dict(rc.compare_files(outputs, _on_disk))
    assert "bytes differ" in problems["a.csv"]
    assert problems["b.csv"] == "not rebuilt"
    assert problems["c.csv"] == "no committed file to compare with"
    assert problems["d.csv"] == "written over the committed file, not into scratch"
    assert rc.report(list(problems.items()), "test") == 1


def test_derived_compares_every_expected_name_and_nothing_else():
    committed = {"_meta": {"updated": "2026-08-01"},
                 "LF_REAL": {"value": 0.4, "how": "h", "inputs": {"n": 1}},
                 "OTHER": {"value": 9, "how": "written by another generator", "inputs": {}}}
    same = {"LF_REAL": {"value": 0.4, "how": "h", "inputs": {"n": 1}}}
    assert rc.compare_derived(same, committed, expected=["LF_REAL"]) == []
    moved = {"LF_REAL": {"value": 0.41, "how": "h", "inputs": {"n": 2}},
             "NEW": {"value": 1, "how": "h", "inputs": {}}}
    where = [w for w, _ in rc.compare_derived(moved, committed, expected=["LF_REAL"])]
    assert where == ["LF_REAL.value", "LF_REAL.inputs", "NEW"]


def test_an_empty_rebuild_fails():
    """Review of Zetrach-Solution/power-grid-dt-history#58: compare_derived({}, ...) used to return nothing, so a run that
    rebuilt no constant passed."""
    committed = {"LF_REAL": {"value": 0.4, "how": "h", "inputs": {}},
                 "PLOAD_SCALE": {"value": 1.0, "how": "h", "inputs": {}}}
    assert rc.compare_derived({}, committed, expected=["LF_REAL", "PLOAD_SCALE"]) == [
        ("LF_REAL", "not rebuilt"), ("PLOAD_SCALE", "not rebuilt")]


def test_check_mode_keeps_constants_in_memory_and_never_records():
    calls = []
    def record(*a, **k):
        calls.append((a, k))
    check = rc.Recorder(True, "v6_5", record)
    assert check("LF_REAL", 0.4, how="h", inputs={"n": 1}) == 0.4
    assert calls == [] and check.rebuilt == {"LF_REAL": {"value": 0.4, "how": "h", "inputs": {"n": 1}}}
    normal = rc.Recorder(False, "v6_5", record)
    normal("LF_REAL", 0.4, how="h", inputs={"n": 1})
    assert calls == [(("v6_5", "LF_REAL", 0.4), {"how": "h", "inputs": {"n": 1}})] and normal.rebuilt == {}


def test_check_mode_writes_only_into_a_scratch_directory(tmp_path):
    real = tmp_path / "artifacts" / "out"
    committed = [real / "a.csv", real / "b.csv"]
    out = rc.output_paths(True, "test_check_", committed)
    assert list(out) == committed
    scratch = {p.parent for p in out.values()}
    assert len(scratch) == 1
    d = scratch.pop()
    assert d.is_dir() and not real.exists()
    assert d.resolve().is_relative_to(pathlib.Path(tempfile.gettempdir()).resolve())
    assert not d.resolve().is_relative_to(ROOT.resolve())
    assert [p.name for p in out.values()] == ["a.csv", "b.csv"]
    assert rc.output_paths(False, "test_check_", committed) == {p: p for p in committed}
    assert not real.exists()


def test_the_baseline_is_head_not_the_working_tree(tmp_path):
    """Review of Zetrach-Solution/power-grid-dt-history#58: comparing with the file on disk let an edited, uncommitted output pass."""
    repo = tmp_path / "repo"
    _files(repo / "out", **{"a.csv": "committed\n"})
    _git(repo, "init", "-q")
    _git(repo, "config", "core.autocrlf", "false")     # stored and checked-out bytes are then the same
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "c")
    (repo / "out" / "a.csv").write_bytes(b"edited, not committed\n")
    assert rc.head_bytes(repo, "out/a.csv") == b"committed\n"
    assert rc.head_bytes(repo, repo / "out" / "a.csv") == b"committed\n"
    assert rc.head_bytes(repo, "out/missing.csv") is None
    rebuilt = _files(tmp_path / "rebuilt", **{"a.csv": "edited, not committed\n"})
    problems = rc.compare_files({repo / "out" / "a.csv": rebuilt / "a.csv"}, rc.at_head(repo))
    assert [w for w, _ in problems] == ["a.csv"]
    assert rc.report(problems, "test") == 1                # the check bites: exit status 1
    same = _files(tmp_path / "same", **{"a.csv": "committed\n"})
    assert rc.compare_files({repo / "out" / "a.csv": same / "a.csv"}, rc.at_head(repo)) == []


def test_the_baseline_is_the_checked_out_form_on_every_host(tmp_path):
    """Review of Zetrach-Solution/power-grid-dt-history#60: with `*.csv text eol=crlf` a checkout writes CRLF whatever the host's
    core.autocrlf is, while the stored blob stays LF. The baseline must be the checked-out
    form, so reading the raw blob instead (plain `git show`) fails this test on every host."""
    repo = tmp_path / "repo"
    _files(repo / "out", **{"a.csv": "x,1\ny,2\n"})
    (repo / ".gitattributes").write_bytes(b"*.csv text eol=crlf\n")
    _git(repo, "init", "-q")
    _git(repo, "config", "core.autocrlf", "false")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "c")
    stored = subprocess.run(["git", "-C", str(repo), "show", "HEAD:out/a.csv"], capture_output=True).stdout
    assert stored == b"x,1\ny,2\n"                                      # the blob is LF
    assert rc.head_bytes(repo, "out/a.csv") == b"x,1\r\ny,2\r\n"        # the checked-out form is CRLF
    crlf = _files(tmp_path / "crlf", **{"a.csv": "x,1\r\ny,2\r\n"})
    lf = _files(tmp_path / "lf", **{"a.csv": "x,1\ny,2\n"})
    assert rc.compare_files({repo / "out" / "a.csv": crlf / "a.csv"}, rc.at_head(repo)) == []
    assert [w for w, _ in rc.compare_files({repo / "out" / "a.csv": lf / "a.csv"}, rc.at_head(repo))] == ["a.csv"]


def test_every_name_sort_in_p0_is_bytewise():
    """p0 keeps the first row of each norm2 key. The four sorts that decide which row
    that is must not depend on the server's collation: two roster reads and two
    covariate reads."""
    txt = P0.read_text(encoding="utf-8")
    by_name = [c for c in re.findall(r"ORDER BY ([^\n]+)", txt) if "name" in c]
    assert len(by_name) == 4, by_name
    for clause in by_name:
        assert 'COLLATE "C"' in clause, clause
    roster = [c for c in by_name if "cap DESC" in c]
    assert len(roster) == 2 and all('official_code COLLATE "C"' in c for c in roster), roster
    # The covariate reads used ORDER BY 1, which cannot take a collation; both now name the column.
    assert txt.count('GROUP BY 1 ORDER BY coalesce(m.station_name,m.station_id) COLLATE "C"') == 2


def test_p0_is_wired_to_the_check_and_names_every_output_in_full():
    txt = P0.read_text(encoding="utf-8")
    assert '"--check" in sys.argv' in txt
    assert "_check.output_paths(CHECK" in txt and "_check.Recorder(CHECK" in txt
    # The record function is handed to the Recorder, never called directly, so check
    # mode cannot write a constant.
    assert "_derived.record(" not in txt
    # Each output is a full path (Zetrach-Solution/power-grid-dt-history#53: C17 cannot resolve a directory plus a list of names).
    assert 'STATION_LEVELS = pathlib.Path(ROOT) / "artifacts" / "out" / "station_levels_v6.csv"' in txt
    assert 'NATIONAL_VERDICT = pathlib.Path(ROOT) / "artifacts" / "out" / "national_verdict_v6.csv"' in txt
    assert re.search(r"to_csv\(\s*OUT\[STATION_LEVELS\]", txt) and re.search(r"to_csv\(\s*OUT\[NATIONAL_VERDICT\]", txt)
    # Positive form: each output name appears exactly once, in its full path, so removing
    # a name fails this test as well as adding a bare directory does.
    for name in ("station_levels_v6.csv", "national_verdict_v6.csv"):
        assert txt.count(f'"{name}"') == 1, name
        assert txt.count(f'pathlib.Path(ROOT) / "artifacts" / "out" / "{name}"') == 1, name
    for m in re.finditer(r'"artifacts" / "out"', txt):
        assert txt[m.end():m.end() + 4] == ' / "', txt[m.start():m.end() + 30]
    assert not re.search(r"\.(glob|rglob|iterdir)\(|rmtree", txt)
    # The baseline is HEAD, and both constants p0 derives must be rebuilt.
    assert "_check.compare_files(OUT, _check.at_head(ROOT))" in txt and "head_json(ROOT" in txt
    assert 'expected=["LF_REAL", "PLOAD_SCALE"]' in txt
