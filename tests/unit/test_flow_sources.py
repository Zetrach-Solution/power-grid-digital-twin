"""data/flow_sources.yaml, its checker and the verbatim fetch (no network, no database).

The declaration is the one record of which raw flow files each utility publishes; the disk
manifest and the database are checked against it. These tests pin that the checker bites on every
fault it exists for, that the real repository passes, and that the fetch keeps names verbatim and
refuses what is not the declared file.
"""
import csv
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
sys.path.insert(0, str(ROOT / "dt" / "ingest"))
import check_flow_sources as cfs  # noqa: E402
import fetch_flow_sources as ff  # noqa: E402


def test_the_checkers_self_test_bites():
    ok, lines = cfs.self_test()
    assert ok, "\n".join(lines)


def test_the_real_declaration_disk_manifest_and_log_agree():
    declared = cfs.load_declared()
    assert cfs.problems(declared, cfs.load_manifest_files(), cfs.load_ledger()) == []


def test_every_declared_hokuriku_fy2024_file_has_a_distinct_held_copy_and_a_verbatim_name():
    declared = cfs.load_declared()
    files = [f for s in declared["sources"] if (s["utility"], s["fiscal_year"]) == ("HOKURIKU", 2024) for f in s["files"]]
    assert len(files) == 10
    assert len({f["filename"] for f in files}) == 10 and len({f["held_as"] for f in files}) == 10
    assert all(f["filename"].startswith("jisseki_") and f["filename"].endswith("_2024_05.csv") for f in files)


def test_a_declaration_with_no_sources_fails_rather_than_passes():
    assert cfs.problems({"sources": []}, {}, [])


class _Resp:
    def __init__(self, body, status=200, headers=None):
        self._b, self.status, self.headers = body, status, headers or {}

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _patch(monkeypatch, resp):
    monkeypatch.setattr(ff.urllib.request, "urlopen", lambda req, timeout=None: resp)
    # a fresh client with no gap: the per-site wait is tested in test_polite_http.py, not here
    monkeypatch.setattr(ff, "CLIENT", ff.polite_http.PoliteClient(gap=0))


def test_a_refused_reply_is_a_failure_not_a_file(monkeypatch):
    for body in (b"", b"<!DOCTYPE html><html>404</html>", b"  <html><body>moved</body></html>"):
        _patch(monkeypatch, _Resp(body))
        with pytest.raises(RuntimeError):
            ff.http_get("http://example/x.csv")
    _patch(monkeypatch, _Resp(b"a,b\n1,2\n", status=503))
    with pytest.raises(RuntimeError):
        ff.http_get("http://example/x.csv")


def test_retrieve_keeps_the_publishers_name_and_records_the_bytes(tmp_path):
    declared = cfs.load_declared()
    s = declared["sources"][0]
    entry = s["files"][0]
    body = b"No,1\n1,2\n"
    rec = ff.retrieve(s, entry, tmp_path, get=lambda url: (body, {"last-modified": "Mon", "etag": "e1"}))
    assert (tmp_path / entry["filename"]).read_bytes() == body
    assert rec["filename"] == entry["filename"] and rec["url"].endswith("/" + entry["filename"])
    import hashlib
    assert rec["sha256"] == hashlib.sha256(body).hexdigest() and rec["size_bytes"] == len(body)
    assert rec["last_modified"] == "Mon" and rec["etag"] == "e1" and set(rec) == set(cfs.LEDGER_COLUMNS)


def test_a_file_served_from_another_directory_is_fetched_from_its_own_base(tmp_path):
    s = {"utility": "X", "fiscal_year": 2025, "download_base": "https://e/main/"}
    seen = []
    get = lambda url: (seen.append(url) or b"a,b", {})
    ff.retrieve(s, {"filename": "m.csv"}, tmp_path, get=get)
    ff.retrieve(s, {"filename": "l.csv", "download_base": "https://e/local"}, tmp_path, get=get)
    assert seen == ["https://e/main/m.csv", "https://e/local/l.csv"]


def test_the_tracked_declaration_and_log_equal_their_disk_manifest_pins():
    """data/MANIFEST.yaml pins both by hash. A pull request that edits either and leaves the manifest alone leaves a
    stale pin on main that only a full disk check would show (Zetrach-Solution/power-grid-dt-history#935 did)."""
    import hashlib
    manifest = cfs.load_manifest_files()
    for name in ("flow_sources.yaml", "flow_retrievals.csv"):
        b = (ROOT / "data" / name).read_bytes()
        assert manifest[name] == (len(b), hashlib.sha256(b).hexdigest()), name


def test_the_ledger_is_appended_with_one_header_and_a_second_hash_shows_as_a_revision(tmp_path):
    declared = cfs.load_declared()
    s = declared["sources"][0]
    entry = s["files"][0]
    ledger = tmp_path / "ret.csv"
    for body in (b"first\n", b"second\n"):
        rec = ff.retrieve(s, entry, tmp_path, get=lambda url, b=body: (b, {}))
        ff.append_ledger([rec], ledger)
    rows = list(csv.DictReader(open(ledger, encoding="utf-8", newline="")))
    assert len(rows) == 2 and open(ledger, encoding="utf-8").read().count("utility,fiscal_year") == 1
    assert len(cfs.revisions(rows)) == 1


def test_rest_loader_takes_hokuriku_page_from_the_declaration():
    src = (ROOT / "dt" / "ingest" / "ingest_flow_measured_rest.py").read_text(encoding="utf-8")
    seg = src[src.index("def declared_page"):src.index("def scope_of")]
    ns = {"ROOT": str(ROOT), "sys": sys}
    exec(compile(seg, "seg", "exec"), ns)
    page = [s["official_page"] for s in cfs.load_declared()["sources"] if s["utility"] == "HOKURIKU"][0]
    assert ns["REGIONS"]["HOKURIKU"][3] == page
