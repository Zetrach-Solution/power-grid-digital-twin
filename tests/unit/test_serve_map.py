"""Tests for the Tailscale-only map server (dt/publish/serve_map.py, IWA-73).

The bind check, the allowlist and the scan are what make it safe to leave running,
so each is tested for what it refuses, not only for what it allows. The live tests
bind loopback through make_server(), which skips the bind check; main() never does.
"""
import importlib.util
import os
import pathlib
import threading
import time
import urllib.error
import urllib.request

import pytest

_P = pathlib.Path(__file__).resolve().parents[2] / "dt" / "publish" / "serve_map.py"
_spec = importlib.util.spec_from_file_location("serve_map", _P)
serve_map = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(serve_map)


@pytest.mark.parametrize("addr", ["100.100.1.2", "100.64.0.1", "100.127.255.254"])
def test_a_tailscale_address_is_accepted(addr):
    assert serve_map.check_bind(addr) == addr


@pytest.mark.parametrize("addr", ["0.0.0.0", "::", "127.0.0.1", "198.51.100.53", "172.16.0.1",
                                  "192.168.1.10", "100.128.0.1", "100.63.255.255",
                                  "fd7a:115c:a1e0::1", "", "localhost"])
def test_every_other_address_is_refused(addr):
    with pytest.raises(SystemExit):
        serve_map.check_bind(addr)


@pytest.mark.parametrize("path,want", [
    ("/", ""), ("", ""), ("/lead_view.html", "lead_view.html"),
    ("/register.html?x=1", "register.html"),
    ("/validation/val_daily_fy2024.json", None), ("/validation/", None),
    ("/../pyproject.toml", None), ("/lead_view.html/../x", None),
    ("/%2e%2e/pyproject.toml", None), ("/NATIONAL_EXPLORER.HTML", None),
    ("/tepco_goldstd/", None), ("//lead_view.html", None),
])
def test_only_the_allowlist_resolves(path, want):
    assert serve_map.resolve(path) == want


def test_the_scan_refuses_smart_meter_identifiers_and_passes_prose():
    assert serve_map.scan(b"<html>flows from utility_flow (public)</html>")[0] is True
    ok, reason = serve_map.scan(b"<script>SELECT * FROM proprietary.sm_pref_30min</script>")
    assert ok is False and "proprietary." in reason


def test_a_rebuilt_page_is_scanned_again_before_it_is_served(tmp_path):
    page = tmp_path / "lead_view.html"
    page.write_bytes(b"<html>clean</html>")
    gate = serve_map.Gate(tmp_path, log=lambda m: None)
    assert gate.get("lead_view.html")[0] == 200
    page.write_bytes(b"<html>proprietary.sm_mesh_month</html>")
    os.utime(page, ns=(time.time_ns(), time.time_ns() + 10**9))   # a rebuild moves the mtime
    status, body, _ = gate.get("lead_view.html")
    assert status == 503 and body == b""


@pytest.fixture
def live(tmp_path):
    (tmp_path / "lead_view.html").write_bytes(b"<html>dummy map</html>")
    (tmp_path / "register.html").write_bytes(b"<html>proprietary.sm_catalog</html>")
    (tmp_path / "validation").mkdir()
    (tmp_path / "validation" / "val_daily_fy2024.json").write_bytes(b"{}")
    srv, _ = serve_map.make_server("127.0.0.1", 0, tmp_path, log=lambda m: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def _get(url, method="GET"):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method=method)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_live_the_map_is_served_and_nothing_beside_it(live):
    assert _get(live + "/lead_view.html") == (200, b"<html>dummy map</html>")
    assert _get(live + "/validation/val_daily_fy2024.json")[0] == 404
    assert _get(live + "/validation/")[0] == 404
    assert _get(live + "/")[0] == 404                       # the root goes to the shell, which is not in this fixture directory; the redirect itself is tested above


def test_live_a_failing_page_is_503_without_its_content(live):
    status, body = _get(live + "/register.html")
    assert status == 503 and b"sm_catalog" in body and b"<html>" not in body


def test_live_it_is_read_only(live):
    assert _get(live + "/lead_view.html", method="POST")[0] == 501
    assert _get(live + "/lead_view.html", method="PUT")[0] == 501


def test_the_grid_platform_page_is_on_the_allowlist_and_nothing_near_its_name_is():
    assert serve_map.resolve("/grid_platform.html") == "grid_platform.html"
    assert serve_map.resolve("/grid_platform_internal.html") is None        # the validation view is opened locally, never on the gateway
    assert "grid_platform_internal.html" not in serve_map.PAGES
    for bad in ("/grid_platform.html/", "/grid_platform_figures.json", "/grid_platform.html.bak", "/GRID_PLATFORM.HTML", "/grid_platform_v0.html",
                "/../grid_platform.html", "/grid_platform.template.html"):
        assert serve_map.resolve(bad) is None, bad


def test_the_station_card_and_the_register_page_are_on_the_allowlist_and_nothing_near_their_names_is():
    for page in ("station_card.html", "register.html", "lead_view.html"):
        assert serve_map.resolve("/" + page) == page
        stem = page[:-5]
        for bad in (f"/{stem}.html/", f"/{stem}.html.bak", f"/{stem.upper()}.HTML", f"/{stem}_internal.html", f"/{stem}.csv", f"/../{page}"):
            assert serve_map.resolve(bad) is None, bad
    assert not any(p.endswith(".csv") for p in serve_map.PAGES)             # the register's CSV is not served


def test_a_symlinked_page_is_refused_even_when_its_name_is_allowlisted(tmp_path):
    secret = tmp_path / "secret.json"
    secret.write_bytes(b'{"truth": 1}')
    served = tmp_path / "served"
    served.mkdir()
    link = served / "grid_platform.html"
    try:
        link.symlink_to(secret)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create symlinks")
    status, body, _ = serve_map.Gate(served, log=lambda m: None).get("grid_platform.html")
    assert status == 404 and body == b""
    link.unlink()
    (served / "grid_platform.html").write_bytes(b"<html>plain</html>")
    assert serve_map.Gate(served, log=lambda m: None).get("grid_platform.html")[0] == 200


# --- HTTP Range: one range of the scanned bytes, read-only, nothing new on the allowlist --------------------------------------

@pytest.mark.parametrize("header,size,want", [
    (None, 100, None), ("", 100, None), ("bytes=0-9", 100, (0, 9)), ("bytes=10-", 100, (10, 99)), ("bytes=-20", 100, (80, 99)),
    ("bytes=90-500", 100, (90, 99)),                                    # clipped to the end
    ("bytes=-500", 100, (0, 99)),                                       # a suffix longer than the body is the whole body
    ("bytes=100-", 100, "unsatisfiable"), ("bytes=100-120", 100, "unsatisfiable"), ("bytes=-0", 100, "unsatisfiable"),
    ("bytes=0-9,20-29", 100, None),                                     # several ranges: whole body
    ("items=0-9", 100, None), ("bytes=abc", 100, None), ("bytes=-", 100, None),
    ("bytes=20-10", 100, None),                                         # reversed: invalid, ignored
    ("bytes=0-9", 0, None),                                             # an empty body has no range
])
def test_parse_range(header, size, want):
    assert serve_map.parse_range(header, size) == want


def _range(url, header, method="GET"):
    req = urllib.request.Request(url, method=method, headers={"Range": header} if header else {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def test_live_a_range_gets_206_with_exactly_those_bytes_and_the_headers_say_so(live):
    page = b"<html>dummy map</html>"
    status, body, h = _range(live + "/lead_view.html", "bytes=6-10")
    assert (status, body) == (206, page[6:11])
    assert h["Content-Range"] == f"bytes 6-10/{len(page)}" and h["Content-Length"] == "5" and h["Accept-Ranges"] == "bytes"
    assert _range(live + "/lead_view.html", "bytes=-4")[1] == page[-4:]
    assert _range(live + "/lead_view.html", f"bytes={len(page) - 1}-")[1] == page[-1:]


def test_live_no_range_still_serves_the_whole_page_and_says_ranges_are_accepted(live):
    status, body, h = _range(live + "/lead_view.html", None)
    assert (status, body) == (200, b"<html>dummy map</html>") and h["Accept-Ranges"] == "bytes" and "Content-Range" not in h


def test_live_an_unsatisfiable_range_is_416_with_the_size_and_no_content(live):
    status, body, h = _range(live + "/lead_view.html", "bytes=500-")
    assert status == 416 and body == b"" and h["Content-Range"] == f"bytes */{len(b'<html>dummy map</html>')}"


def test_live_a_range_never_reaches_past_the_scan_and_the_allowlist(live):
    status, body, _ = _range(live + "/register.html", "bytes=0-5")           # a page that fails its scan stays 503
    assert status == 503 and b"sm_catalog" in body and b"<html>" not in body
    assert _range(live + "/validation/val_daily_fy2024.json", "bytes=0-0")[0] == 404  # off the allowlist stays 404
    assert _range(live + "/lead_view.html", "bytes=0-5", method="POST")[0] == 501


def test_live_a_range_with_if_range_or_several_ranges_gets_the_whole_page(live):
    page = b"<html>dummy map</html>"
    req = urllib.request.Request(live + "/lead_view.html", headers={"Range": "bytes=0-3", "If-Range": '"x"'})
    with urllib.request.urlopen(req) as r:
        assert (r.status, r.read()) == (200, page)
    assert _range(live + "/lead_view.html", "bytes=0-3,6-8")[:2] == (200, page)


def test_live_head_with_a_range_has_the_headers_and_no_body(live):
    status, body, h = _range(live + "/lead_view.html", "bytes=0-3", method="HEAD")
    assert (status, body) == (206, b"") and h["Content-Range"].startswith("bytes 0-3/")


# --- the per-station hourly files: exactly /hourly_fy2024/<area>/<hex>.f16, from the manifest, from disk ---------------------

BLOCK = 64                                                   # the tests' block_bytes; the real one is 52,560


def _export(root, names, block=BLOCK, mutate=None):
    import hashlib
    import json
    d = root / "hourly_fy2024"
    files, made = {}, {}
    for i, n in enumerate(names):
        data = bytes((i + j) % 251 for j in range(block))
        (d / n).parent.mkdir(parents=True, exist_ok=True)
        (d / n).write_bytes(data)
        files[n] = {"bytes": block, "sha256": hashlib.sha256(data).hexdigest()}
        made[n] = data
    files["typical_net.bin"] = {"bytes": 8, "sha256": "0" * 64}
    (d / "typical_net.bin").write_bytes(b"12345678")
    manifest = {"block_bytes": block, "files": files, "stations": ["name"], "disclosure": {"grain": "station_hourly", "audience": "internal"}}
    if mutate:
        mutate(manifest)
    (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return made


@pytest.fixture
def blocks_live(tmp_path):
    made = _export(tmp_path, ["chubu/e38182.f16", "tepco/abc123.f16", "okinawa/00.f16"])
    (tmp_path / "lead_view.html").write_bytes(b"<html>dummy map</html>")
    srv, _ = serve_map.make_server("127.0.0.1", 0, tmp_path, log=lambda m: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", made, tmp_path


def test_a_station_file_is_served_as_octet_stream_with_nosniff_and_ranges_come_from_disk(blocks_live):
    url, made, _ = blocks_live
    data = made["chubu/e38182.f16"]
    status, body, h = _range(url + "/hourly_fy2024/chubu/e38182.f16", None)
    assert (status, body) == (200, data) and h["Content-Type"] == "application/octet-stream" and h["X-Content-Type-Options"] == "nosniff"
    assert h["Accept-Ranges"] == "bytes" and h["Content-Length"] == str(BLOCK)
    status, body, h = _range(url + "/hourly_fy2024/chubu/e38182.f16", "bytes=10-19")
    assert (status, body) == (206, data[10:20]) and h["Content-Range"] == f"bytes 10-19/{BLOCK}" and h["Content-Length"] == "10"
    assert _range(url + "/hourly_fy2024/chubu/e38182.f16", "bytes=-4")[1] == data[-4:]
    assert _range(url + "/hourly_fy2024/chubu/e38182.f16", "bytes=500-")[0] == 416
    status, body, h = _range(url + "/hourly_fy2024/chubu/e38182.f16", "bytes=0-3", method="HEAD")
    assert (status, body) == (206, b"") and h["Content-Length"] == "4"


@pytest.mark.parametrize("path", [
    "/hourly_fy2024/manifest.json", "/hourly_fy2024/typical_net.bin",                  # the folder's other files are never served
    "/hourly_fy2024/chubu/ffff.f16",                                                  # not in the manifest
    "/hourly_fy2024/chubu/E38182.f16", "/hourly_fy2024/chubu/e38182.F16",             # upper case
    "/hourly_fy2024/nagoya/e38182.f16",                                               # not one of the ten area codes
    "/hourly_fy2024/chubu/../tepco/abc123.f16", "/hourly_fy2024/../lead_view.html",
    "/hourly_fy2024/chubu/%2e%2e/tepco/abc123.f16", "/hourly_fy2024/chubu%2fe38182.f16",
    "/hourly_fy2024/chubu/e38182.f16/", "/hourly_fy2024/chubu//e38182.f16", "/hourly_fy2024/", "/hourly_fy2024",
])
def test_nothing_but_a_listed_station_file_is_served_from_that_folder(blocks_live, path):
    url, _, _ = blocks_live
    assert _range(url + path, None)[0] == 404


def _stamp(f, k):
    """Give the file the modification time T0 + k seconds, exactly. The gateway keys what it has verified on (size, mtime_ns), so a
    test that rewrites a file of the SAME size must also give it a DIFFERENT mtime, or it depends on the clock's tick (a rewrite inside
    one tick looks unchanged). Setting the times by hand keeps the test deterministic: no sleep, no clock."""
    ns = 1_700_000_000_000_000_000 + k * 1_000_000_000
    os.utime(f, ns=(ns, ns))


def test_a_wrong_size_or_wrong_content_is_503_and_a_rebuilt_export_is_served_without_a_restart(blocks_live):
    url, made, root = blocks_live
    f = root / "hourly_fy2024" / "tepco" / "abc123.f16"
    _stamp(f, 0)
    assert _range(url + "/hourly_fy2024/tepco/abc123.f16", None)[0] == 200             # verified once, at (64 bytes, T0)
    f.write_bytes(made["tepco/abc123.f16"][:-1])                                       # one byte short
    _stamp(f, 1)
    status, body, _ = _range(url + "/hourly_fy2024/tepco/abc123.f16", None)
    assert status == 503 and b"manifest says" in body and b"\x00" not in body[:4]
    f.write_bytes(bytes(BLOCK))                                                       # right size, other content
    _stamp(f, 2)
    status, body, _ = _range(url + "/hourly_fy2024/tepco/abc123.f16", None)
    assert status == 503 and b"sha256" in body
    f.write_bytes(made["tepco/abc123.f16"])
    _stamp(f, 3)
    assert _range(url + "/hourly_fy2024/tepco/abc123.f16", None)[0] == 200             # restored: served again


def test_a_changed_file_is_checked_again_after_it_was_verified_once(blocks_live):
    url, made, root = blocks_live
    f = root / "hourly_fy2024" / "okinawa" / "00.f16"
    _stamp(f, 0)
    assert _range(url + "/hourly_fy2024/okinawa/00.f16", None)[0] == 200
    f.write_bytes(bytes(BLOCK))                                                       # same size, other content, a later mtime
    _stamp(f, 1)
    assert _range(url + "/hourly_fy2024/okinawa/00.f16", None)[0] == 503


def test_a_symlinked_station_file_is_not_served(blocks_live):
    url, made, root = blocks_live
    f = root / "hourly_fy2024" / "chubu" / "e38182.f16"
    target = root / "outside.f16"
    target.write_bytes(made["chubu/e38182.f16"])
    f.unlink()
    try:
        os.symlink(target, f)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks cannot be created here")
    assert _range(url + "/hourly_fy2024/chubu/e38182.f16", None)[0] == 404


def test_without_a_manifest_nothing_in_the_folder_is_served_and_the_pages_still_are(tmp_path):
    (tmp_path / "hourly_fy2024" / "chubu").mkdir(parents=True)
    (tmp_path / "hourly_fy2024" / "chubu" / "aa.f16").write_bytes(bytes(BLOCK))
    (tmp_path / "lead_view.html").write_bytes(b"<html>dummy map</html>")
    srv, _ = serve_map.make_server("127.0.0.1", 0, tmp_path, log=lambda m: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    assert _range(url + "/hourly_fy2024/chubu/aa.f16", None)[0] == 404
    assert _range(url + "/lead_view.html", None)[0] == 200


def test_a_manifest_that_does_not_parse_or_lacks_block_bytes_serves_nothing(tmp_path):
    for bad in ("{not json", '{"files": {}}'):
        _export(tmp_path, ["chubu/aa.f16"])
        (tmp_path / "hourly_fy2024" / "manifest.json").write_text(bad, encoding="utf-8")
        srv, _ = serve_map.make_server("127.0.0.1", 0, tmp_path, log=lambda m: None)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        assert _range(f"http://127.0.0.1:{srv.server_address[1]}/hourly_fy2024/chubu/aa.f16", None)[0] == 404


def test_the_folder_files_are_never_held_in_memory():
    src = _P.read_text(encoding="utf-8")
    folder_part = src[src.index("class Folder"):src.index("def Blocks")]
    assert "read_bytes()" not in folder_part and "self._cache" not in folder_part and "self._data" not in folder_part
    assert "sha256_of_handle(fh)" in folder_part                                                # the hash is computed in chunks
    stream_part = src[src.index("def iter_handle"):src.index("def make_server")]
    assert "fh.read(min(CHUNK, left))" in stream_part                                  # a response is streamed, never read whole




# --- the frame files: /frames_fy2024/<name>, flat names, large files, streamed ----------------------------------------------

def _mtime(f, k):
    """Give the file the modification time T0 + k seconds exactly (the gateway keys what it verified on size and mtime_ns)."""
    ns = 1_700_000_000_000_000_000 + k * 1_000_000_000
    os.utime(f, ns=(ns, ns))


FRAME = 2_600_000                                             # bigger than two CHUNKs, so streaming crosses chunk boundaries


def _frames_export(root, names, size=FRAME, per_block_key=False):
    import hashlib
    import json
    d = root / "frames_fy2024"
    d.mkdir(parents=True, exist_ok=True)
    files, made = {}, {}
    for i, n in enumerate(names):
        data = bytes((i * 7 + j) % 251 for j in range(251)) * (size // 251) + bytes(size % 251)
        (d / n).write_bytes(data)
        files[n] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        made[n] = data
    files["not_served.bin"] = {"bytes": 3, "sha256": "0" * 64}
    (d / "not_served.bin").write_bytes(b"abc")
    manifest = {"files": files, "disclosure": {"grain": "service_area_hourly", "audience": "internal"}}
    if per_block_key:
        manifest["block_bytes"] = 1
    (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return made


@pytest.fixture
def frames_live(tmp_path):
    made = _frames_export(tmp_path, ["service_area_net.f16", "municipality_net.f16"])
    (tmp_path / "lead_view.html").write_bytes(b"<html>dummy map</html>")
    srv, _ = serve_map.make_server("127.0.0.1", 0, tmp_path, log=lambda m: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", made, tmp_path


def test_a_frame_file_is_served_whole_streamed_and_by_range_with_no_block_bytes_in_its_manifest(frames_live, monkeypatch):
    url, made, _ = frames_live

    real, sizes = serve_map.iter_handle, []

    def counting(fh, first, last, key):
        for chunk in real(fh, first, last, key):
            sizes.append(len(chunk))
            yield chunk
    monkeypatch.setattr(serve_map, "iter_handle", counting)
    data = made["service_area_net.f16"]
    status, body, h = _range(url + "/frames_fy2024/service_area_net.f16", None)
    assert len(sizes) > 1 and max(sizes) <= serve_map.CHUNK and sum(sizes) == len(data)       # streamed in chunks, never read whole
    assert status == 200 and body == data and h["Content-Type"] == "application/octet-stream" and h["X-Content-Type-Options"] == "nosniff"
    assert h["Content-Length"] == str(len(data)) and h["Accept-Ranges"] == "bytes" and h["Cache-Control"] == "no-store"
    status, body, h = _range(url + "/frames_fy2024/service_area_net.f16", "bytes=11936-23871")        # one frame of 5,968 float16 values
    assert (status, body) == (206, data[11936:23872]) and h["Content-Range"] == f"bytes 11936-23871/{len(data)}"
    status, body, _ = _range(url + "/frames_fy2024/service_area_net.f16", f"bytes={serve_map.CHUNK - 5}-{serve_map.CHUNK + 20}")
    assert (status, body) == (206, data[serve_map.CHUNK - 5:serve_map.CHUNK + 21])                  # a span across a chunk boundary
    assert _range(url + "/frames_fy2024/service_area_net.f16", f"bytes={len(data)}-")[0] == 416
    status, body, h = _range(url + "/frames_fy2024/service_area_net.f16", "bytes=0-9", method="HEAD")
    assert (status, body) == (206, b"") and h["Content-Length"] == "10"


@pytest.mark.parametrize("path", [
    "/frames_fy2024/manifest.json", "/frames_fy2024/not_served.bin",                             # other files in the folder are never served
    "/frames_fy2024/unlisted_net.f16", "/frames_fy2024/Service_Area_Net.f16", "/frames_fy2024/service_area_net.F16",
    "/frames_fy2024/service-area-net.f16", "/frames_fy2024/sub/service_area_net.f16", "/frames_fy2024/../lead_view.html",
    "/frames_fy2024/service_area_net.f16/", "/frames_fy2024/%2e%2e/x.f16", "/frames_fy2024/", "/frames_fy2024",
    "/hourly_fy2024/service_area_net.f16",                                                       # a frame name is not a station file
])
def test_nothing_but_a_listed_flat_frame_name_is_served(frames_live, path):
    url, _, _ = frames_live
    assert _range(url + path, None)[0] == 404


def test_a_frame_file_with_a_wrong_size_or_content_is_503_and_the_two_folders_do_not_share_a_manifest(frames_live):
    url, made, root = frames_live
    f = root / "frames_fy2024" / "municipality_net.f16"
    _mtime(f, 0)
    assert _range(url + "/frames_fy2024/municipality_net.f16", "bytes=0-9")[0] == 206               # verified once, at (size, T0)
    f.write_bytes(made["municipality_net.f16"][:-1])
    _mtime(f, 1)
    status, body, _ = _range(url + "/frames_fy2024/municipality_net.f16", "bytes=0-9")
    assert status == 503 and b"manifest says" in body
    f.write_bytes(bytes(len(made["municipality_net.f16"])))                                         # right size, other content
    _mtime(f, 2)
    status, body, _ = _range(url + "/frames_fy2024/municipality_net.f16", "bytes=0-9")
    assert status == 503 and b"sha256" in body
    f.write_bytes(made["municipality_net.f16"])
    _mtime(f, 3)
    assert _range(url + "/frames_fy2024/municipality_net.f16", "bytes=0-9")[0] == 206               # restored: served again
    assert _range(url + "/frames_fy2024/service_area_net.f16", "bytes=0-9")[0] == 206               # the other file was never affected


def test_the_hash_is_computed_in_chunks_whatever_the_chunk_size(tmp_path, monkeypatch):
    monkeypatch.setattr(serve_map, "CHUNK", 1000)
    data = bytes(range(251)) * 14
    f = tmp_path / "x.f16"
    f.write_bytes(data)
    import hashlib
    assert serve_map.sha256_of(f) == hashlib.sha256(data).hexdigest()
    with open(f, "rb") as fh:
        key = serve_map.stamp(fh)
        assert b"".join(serve_map.iter_handle(fh, 990, 2011, key)) == data[990:2012]
        assert [len(c) for c in serve_map.iter_handle(fh, 0, 2499, key)] == [1000, 1000, 500]
        with pytest.raises(serve_map.Changed):                                     # a file shorter than the bytes asked for
            list(serve_map.iter_handle(fh, 3000, 3600, key))


def test_frames_without_a_manifest_or_with_an_unusable_one_serve_nothing(tmp_path):
    d = tmp_path / "frames_fy2024"
    d.mkdir()
    (d / "a.f16").write_bytes(bytes(10))
    srv, _ = serve_map.make_server("127.0.0.1", 0, tmp_path, log=lambda m: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    assert _range(url + "/frames_fy2024/a.f16", None)[0] == 404
    (d / "manifest.json").write_text("{not json", encoding="utf-8")
    assert _range(url + "/frames_fy2024/a.f16", None)[0] == 404


# --- the file that is sent is the file that was checked: a swap during a response -------------------------------------------

def _paused_after_first_chunk(monkeypatch, swapped):
    """Make the server wait, after the first chunk of a streamed response, until the test says the file was swapped."""
    real = serve_map.iter_handle

    def paused(fh, first, last, key):
        gen = real(fh, first, last, key)
        yield next(gen)
        assert swapped.wait(20), "the test never signalled the swap"
        yield from gen
    monkeypatch.setattr(serve_map, "iter_handle", paused)


def _start_swap_response(monkeypatch, tmp_path, size=300_000):
    import http.client
    import json
    monkeypatch.setattr(serve_map, "CHUNK", 64 * 1024)
    made = _frames_export(tmp_path, ["service_area_net.f16"], size=size)
    (tmp_path / "national_explorer.html").write_bytes(b"<html>dummy map</html>")
    swapped = threading.Event()
    _paused_after_first_chunk(monkeypatch, swapped)
    logged = []
    srv, _ = serve_map.make_server("127.0.0.1", 0, tmp_path, log=logged.append)
    srv.logged = logged
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
    conn.request("GET", "/frames_fy2024/service_area_net.f16")
    resp = conn.getresponse()
    assert resp.status == 200
    head = resp.read(1000)                                   # the server has sent its first chunk and is waiting
    manifest = json.loads((tmp_path / "frames_fy2024" / "manifest.json").read_text(encoding="utf-8"))
    return made["service_area_net.f16"], head, resp, swapped, srv, manifest["files"]["service_area_net.f16"]["sha256"]


def _read_rest(resp):
    import http.client
    try:
        return resp.read(), True
    except http.client.IncompleteRead as e:
        return e.partial, False


def test_a_file_rewritten_in_place_during_a_response_cuts_the_response_short_and_never_mixes_bytes(monkeypatch, tmp_path):
    import hashlib
    data, head, resp, swapped, srv, want_sha = _start_swap_response(monkeypatch, tmp_path)
    f = tmp_path / "frames_fy2024" / "service_area_net.f16"
    f.write_bytes(bytes(len(data)))                          # same size, other content, written under the open response
    _mtime(f, 5)
    swapped.set()
    rest, complete = _read_rest(resp)
    got = head + rest
    assert not complete and len(got) < len(data)             # the response did not finish
    assert any("cut short" in m for m in srv.logged)         # and the gateway says why
    assert got == data[:len(got)]                            # and what was sent is the checked file's bytes, nothing newer
    assert hashlib.sha256(got).hexdigest() != hashlib.sha256(bytes(len(data))).hexdigest()
    status, body, _ = _range(f"http://127.0.0.1:{srv.server_address[1]}/frames_fy2024/service_area_net.f16", "bytes=0-9")
    assert status == 503 and b"sha256" in body               # the next request sees the rewritten file and refuses it


def test_a_file_replaced_by_a_rename_during_a_response_still_sends_the_checked_bytes(monkeypatch, tmp_path):
    import hashlib
    data, head, resp, swapped, srv, want_sha = _start_swap_response(monkeypatch, tmp_path)
    f = tmp_path / "frames_fy2024" / "service_area_net.f16"
    other = tmp_path / "frames_fy2024" / "swap.tmp"
    other.write_bytes(bytes(len(data)))
    try:
        os.replace(other, f)
    except PermissionError:
        swapped.set()
        resp.read()
        pytest.skip("this OS refuses to replace a file that is open; the open handle already protects it")
    swapped.set()
    rest, complete = _read_rest(resp)
    assert complete and head + rest == data                  # the old inode, whole
    assert hashlib.sha256(head + rest).hexdigest() == want_sha


def test_the_response_is_cut_short_not_completed_when_the_size_changes_too(monkeypatch, tmp_path):
    data, head, resp, swapped, srv, _ = _start_swap_response(monkeypatch, tmp_path)
    f = tmp_path / "frames_fy2024" / "service_area_net.f16"
    f.write_bytes(data + b"x")
    _mtime(f, 7)
    swapped.set()
    rest, complete = _read_rest(resp)
    assert not complete and (head + rest) == data[:len(head + rest)]


def test_a_file_that_changes_while_it_is_being_hashed_is_refused(monkeypatch, tmp_path):
    """The stamp taken after the hash must equal the one before; a write during the check leaves nothing verified."""
    _frames_export(tmp_path, ["a_net.f16"], size=200_000)
    (tmp_path / "national_explorer.html").write_bytes(b"x")
    f = tmp_path / "frames_fy2024" / "a_net.f16"
    real, calls = serve_map.sha256_of_handle, []

    def hashing_while_written(fh):
        digest = real(fh)
        if not calls:
            calls.append(1)
            f.write_bytes(f.read_bytes())                   # same bytes, written again: the modification time moves
            _mtime(f, 9)
        return digest
    monkeypatch.setattr(serve_map, "sha256_of_handle", hashing_while_written)
    srv, _ = serve_map.make_server("127.0.0.1", 0, tmp_path, log=lambda m: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    status, body, _ = _range(f"http://127.0.0.1:{srv.server_address[1]}/frames_fy2024/a_net.f16", "bytes=0-9")
    assert status == 503 and b"changed while it was being checked" in body
    assert _range(f"http://127.0.0.1:{srv.server_address[1]}/frames_fy2024/a_net.f16", "bytes=0-9")[0] == 206   # the next request is checked afresh

LEGACY = ("national_explorer.html", "national_studio.html", "national_flagship.html")


def test_the_allowlist_is_exactly_the_shell_its_two_views_and_the_four_grid_pages_and_no_legacy_national_page_is_on_it():
    assert set(serve_map.PAGES) == {"product.html", "register.view.json", "card.view.json", "borders.json", "grid_platform.html", "station_card.html", "register.html", "lead_view.html"}
    assert not set(LEGACY) & set(serve_map.PAGES)
    assert serve_map.DEFAULT_PAGE == "product.html" and serve_map.DEFAULT_PAGE in serve_map.PAGES
    assert serve_map.page_type("register.view.json").startswith("application/json") and serve_map.page_type("product.html").startswith("text/html")
    assert serve_map.page_type("borders.json").startswith("application/json")
    assert all(serve_map.resolve("/" + name) is None for name in LEGACY)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def test_live_a_legacy_page_that_is_on_disk_is_not_served_and_the_root_goes_to_the_shell(tmp_path):
    for name in LEGACY + ("product.html",):
        (tmp_path / name).write_bytes(b"<html>" + name.encode() + b"</html>")
    srv, _ = serve_map.make_server("127.0.0.1", 0, tmp_path, log=lambda m: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        for name in LEGACY:
            assert _get(url + "/" + name)[0] == 404 and _get(url + "/" + name, method="HEAD")[0] == 404
            assert _range(url + "/" + name, "bytes=0-3")[0] == 404
        opener = urllib.request.build_opener(_NoRedirect)
        with pytest.raises(urllib.error.HTTPError) as e:
            opener.open(url + "/")
        assert e.value.code == 302 and e.value.headers["Location"] == "/product.html"
        assert _get(url + "/")[1] == b"<html>product.html</html>"                           # following the redirect lands on the shell, never a legacy page
    finally:
        srv.shutdown()
        srv.server_close()
