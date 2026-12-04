"""conf/deploy/staging_web.py (rule A of 2026-11-22): the staging site deploys itself and keeps the build it replaced. No docker, no network: the container's description and the page fetch are injected."""
import importlib.util
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("staging_web", ROOT / "conf" / "deploy" / "staging_web.py")
sw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sw)


def make_build(folder, tag, assets=("app-%s.js",), basemap=None, index_extra=""):
    (folder / "assets").mkdir(parents=True, exist_ok=True)
    names = [a % tag for a in assets]
    for n in names:
        body = f"// {tag}\n" + (f'const u="/basemap/{basemap}";' if basemap else "")
        (folder / "assets" / n).write_text(body, encoding="utf-8")
    (folder / "glyphs" / "Font").mkdir(parents=True, exist_ok=True)
    (folder / "glyphs" / "Font" / "0-255.pbf").write_bytes(b"g")
    (folder / "index.html").write_text(f'<html><script type="module" src="/assets/{names[0]}"></script>{index_extra}</html>', encoding="utf-8")
    return folder


def info(served, port=18443):
    return {"Mounts": [{"Destination": "/certs", "Source": "x"}, {"Destination": "/srv/web", "Source": str(served)}],
            "NetworkSettings": {"Ports": {"8443/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(port)}]}}}


def test_the_served_folder_and_port_are_read_from_the_container_not_from_a_path_in_the_repository():
    assert sw.served_folder(info("/srv/x")) == pathlib.Path("/srv/x") and sw.published_port(info("/x", 18443)) == 18443
    with pytest.raises(SystemExit):
        sw.served_folder({"Mounts": [{"Destination": "/certs", "Source": "x"}]})
    with pytest.raises(SystemExit):
        sw.published_port({"NetworkSettings": {"Ports": {"8443/tcp": None}}})
    text = (ROOT / "conf" / "deploy" / "staging_web.py").read_text(encoding="utf-8")
    assert not any(s in text for s in ("C:\\", "C:/", "D:/", "/c/Users", "wt_demo", "pgdt_scratch")), "no path on a host in the script"


def test_only_something_that_looks_like_a_built_web_application_is_written_into(tmp_path):
    assert not sw.looks_like_a_build(tmp_path)
    (tmp_path / "index.html").write_text("x", encoding="utf-8")
    assert not sw.looks_like_a_build(tmp_path)                       # index.html alone is not enough
    (tmp_path / "assets").mkdir()
    assert sw.looks_like_a_build(tmp_path)


def test_the_basemap_name_is_the_one_the_served_build_asks_for(tmp_path):
    assert sw.basemap_in(make_build(tmp_path / "a", "1", basemap="japan_z13_world.pmtiles")) == "japan_z13_world.pmtiles"
    assert sw.basemap_in(make_build(tmp_path / "b", "1")) is None
    two = make_build(tmp_path / "c", "1", assets=("a-%s.js", "b-%s.js"), basemap="one.pmtiles")
    (two / "assets" / "b-1.js").write_text('"/basemap/two.pmtiles"', encoding="utf-8")
    with pytest.raises(SystemExit):
        sw.basemap_in(two)                                           # two names would be a guess


def test_the_build_values_are_the_release_images_with_the_served_basemap():
    text = (ROOT / "conf" / "gateway" / "Dockerfile.web").read_text(encoding="utf-8")
    v = sw.build_values(text, "japan_z13_world.pmtiles")
    assert v["VITE_API_URL"] == "/api" and v["VITE_OIDC_AUTHORITY"] == "/auth/realms/pgdt" and v["VITE_BASEMAP_PMTILES_URL"] == "/basemap/japan_z13_world.pmtiles"
    assert v["VITE_PLACE_NAMES_URL"].startswith("https://cyberjapandata.gsi.go.jp/")
    assert "VITE_BASEMAP_PMTILES_URL" not in sw.build_values(text, None)
    with pytest.raises(SystemExit):
        sw.build_values("ENV X=1\n", None)


def test_the_swap_puts_the_new_files_in_removes_the_old_and_replaces_the_index_last(tmp_path, monkeypatch):
    old, new, served = make_build(tmp_path / "old", "OLD"), make_build(tmp_path / "new", "NEW", assets=("app-%s.js", "extra-%s.css")), tmp_path / "served"
    sw.sync(old, served)
    assert sw.tree(served) == sw.tree(old)
    order = []
    real_replace, real_unlink = sw.os.replace, pathlib.Path.unlink
    monkeypatch.setattr(sw.os, "replace", lambda a, b: (order.append("index"), real_replace(a, b))[1])
    monkeypatch.setattr(pathlib.Path, "unlink", lambda self, *a, **k: (order.append("unlink:" + self.name), real_unlink(self, *a, **k))[1])
    sw.sync(new, served)
    assert sw.tree(served) == sw.tree(new) and (served / "index.html").read_text(encoding="utf-8") == (new / "index.html").read_text(encoding="utf-8")
    assert order[0] == "index" and "unlink:app-OLD.js" in order[1:]                 # the old assets go only after the index points at the new ones
    assert not (served / "index.html.new").exists()


def test_the_page_check_wants_the_new_index_byte_for_byte_and_the_entry_script(tmp_path):
    new = b'<script type="module" src="/assets/app-N.js"></script>'
    fake = lambda body, status=200, script=200: (lambda p: (status, body) if p == "/" else (script, b"x"))
    assert sw.served_ok(1, new, get=fake(new))[0]
    assert not sw.served_ok(1, new, get=fake(b"the old page"))[0]
    assert not sw.served_ok(1, new, get=fake(new, status=502))[0]
    assert not sw.served_ok(1, new, get=fake(new, script=404))[0]
    assert not sw.served_ok(1, b"<html></html>", get=fake(b"<html></html>"))[0]      # no entry script named

    def down(p):
        raise OSError("refused")
    assert not sw.served_ok(1, new, get=down)[0]


def test_a_deploy_that_is_not_served_puts_the_previous_build_back_and_fails(tmp_path, monkeypatch):
    served = make_build(tmp_path / "dist", "OLD")
    dist = make_build(tmp_path / "built", "NEW")
    monkeypatch.setattr(sw, "docker_inspect", lambda caddy: info(served))
    monkeypatch.setattr(sw, "build", lambda *a, **k: dist)
    monkeypatch.setattr(sw, "current_sha", lambda repo: "a" * 40)
    monkeypatch.setattr(sw, "served_ok", lambda port, idx: (False, "502"))
    with pytest.raises(SystemExit) as e:
        sw.cmd_deploy(type("A", (), {"sha": "a" * 40})(), "c")
    assert "rolled back" in str(e.value)
    assert (served / "assets" / "app-OLD.js").is_file() and not (served / "assets" / "app-NEW.js").exists()
    assert not sw.record_path(served).exists()                      # a failed deploy leaves no record of success


def test_a_good_deploy_keeps_the_previous_build_and_one_command_puts_it_back_and_again(tmp_path, monkeypatch, capsys):
    served = make_build(tmp_path / "dist", "OLD")
    sw.write_record(served, "o" * 40, None)
    dist = make_build(tmp_path / "built", "NEW")
    monkeypatch.setattr(sw, "docker_inspect", lambda caddy: info(served))
    monkeypatch.setattr(sw, "build", lambda *a, **k: dist)
    monkeypatch.setattr(sw, "current_sha", lambda repo: "n" * 40)
    monkeypatch.setattr(sw, "served_ok", lambda port, idx: (True, "ok"))
    sw.cmd_deploy(type("A", (), {"sha": "n" * 40})(), "c")
    prev = sw.previous_path(served)
    assert (served / "assets" / "app-NEW.js").is_file() and (prev / "assets" / "app-OLD.js").is_file()
    assert json.loads(sw.record_path(served).read_text(encoding="utf-8"))["sha"] == "n" * 40 and sw.read_record(served)["previous"] == "o" * 40
    sw.cmd_rollback("c")
    assert (served / "assets" / "app-OLD.js").is_file() and not (served / "assets" / "app-NEW.js").exists() and (prev / "assets" / "app-NEW.js").is_file()
    assert sw.read_record(served)["sha"] == "o" * 40
    sw.cmd_rollback("c")                                             # a second rollback returns to the new one
    assert (served / "assets" / "app-NEW.js").is_file() and sw.read_record(served)["sha"] == "n" * 40


def test_deploy_refuses_a_folder_that_is_not_a_build_and_a_checkout_at_another_commit(tmp_path, monkeypatch):
    empty = tmp_path / "dist"
    empty.mkdir()
    (empty / "keep.txt").write_text("precious", encoding="utf-8")
    monkeypatch.setattr(sw, "docker_inspect", lambda caddy: info(empty))
    with pytest.raises(SystemExit) as e:
        sw.cmd_deploy(type("A", (), {"sha": ""})(), "c")
    assert "does not look like a built web application" in str(e.value) and (empty / "keep.txt").read_text(encoding="utf-8") == "precious"
    good = make_build(tmp_path / "ok", "OLD")
    monkeypatch.setattr(sw, "docker_inspect", lambda caddy: info(good))
    monkeypatch.setattr(sw, "current_sha", lambda repo: "b" * 40)
    with pytest.raises(SystemExit) as e:
        sw.cmd_deploy(type("A", (), {"sha": "a" * 40})(), "c")
    assert "not" in str(e.value) and (good / "assets" / "app-OLD.js").is_file()


def test_rollback_without_a_kept_build_changes_nothing(tmp_path, monkeypatch):
    served = make_build(tmp_path / "dist", "OLD")
    monkeypatch.setattr(sw, "docker_inspect", lambda caddy: info(served))
    with pytest.raises(SystemExit):
        sw.cmd_rollback("c")
    assert (served / "assets" / "app-OLD.js").is_file()


def test_nothing_runs_the_folder_swap_any_more_and_the_file_says_when_it_retires():
    """Decision 0051, slice 3: staging runs the recorded release images; the swap is kept only for the old stack's status and rollback until the Operator retires it."""
    callers = [p.name for p in (ROOT / ".github" / "workflows").glob("*.yml") if "staging_web.py" in p.read_text(encoding="utf-8")]
    assert callers == [] and not (ROOT / ".github" / "workflows" / "staging.yml").exists()
    assert "staging_web" not in (ROOT / "conf" / "deploy" / "staging_deploy.py").read_text(encoding="utf-8").replace("conf/deploy/staging_web.py", "")
    assert "Retire condition" in sw.__doc__ and "Retire the dryrun staging stack" in sw.__doc__
