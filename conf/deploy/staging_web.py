#!/usr/bin/env python3
"""Staging deploys itself (rule A of 2026-11-22): the web application of the merged commit replaces the one https://localhost:18443 serves, with no GO, and the build it replaced is kept.

    python conf/deploy/staging_web.py deploy --sha <commit>   # build this checkout, swap it in, check it is served, roll back by itself if it is not
    python conf/deploy/staging_web.py rollback               # put the kept build back (and keep the one it replaced, so a second rollback returns)
    python conf/deploy/staging_web.py status                 # what is served and what is kept

RETIRING (decision 0051, slice 3). Nothing runs this any more: staging runs the recorded release images (conf/deploy/staging_deploy.py, the `deploy` job of
.github/workflows/build_images.yml), and .github/workflows/staging.yml, which ran `deploy` here, is gone. It stays only so that `status` and `rollback` still work on the old
stack `pgdt_gateway_dryrun` until the Operator has retired it. Retire condition: when RUNBOOK "Retire the dryrun staging stack" is done (pgdt_gateway_dryrun and the task
PGDT_Svc_ApiDemo stopped, their files archived), the next change removes this file, tests/unit/test_staging_web.py and that RUNBOOK step. Never call its folder swap on the
new path.

Where it writes. Nothing here names a path on the host. The stack is the Caddy container `pgdt_gateway_dryrun-caddy-1` (PGDT_STAGING_CADDY overrides the name): the folder it mounts at
/srv/web is the served build, and the one folder beside it, `<served>.previous`, is the kept one. The record of the last deploy is `<served>.deploy.json`. A folder that does not
look like a built web application (no index.html and assets/) is refused, so a wrong mount cannot be emptied by this script.

How it swaps. The files of the new build are put beside the old ones first (the assets have content-hashed names, so they do not collide), index.html is replaced last in one rename, and
only then are the files the new build does not have removed. A browser that fetched the old page still finds the old assets until the swap is done.

What it builds. The same values as the release image (conf/gateway/Dockerfile.web: a relative API, the realm and the place-name tile file), the basemap file the served build already asks for (a
second basemap file sits beside it on the host, so the name is read from the served build, not guessed), and the glyph files from the served build (PGDT_GLYPHS=offline: the build never fetches).
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import shutil
import ssl
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
CADDY = "pgdt_gateway_dryrun-caddy-1"
BASEMAP_IN_BUILD = re.compile(r"/basemap/([A-Za-z0-9_.-]+\.pmtiles)")
ENTRY_SCRIPT = re.compile(r'<script[^>]+src="([^"]+\.js)"')


def stop(message):
    sys.exit(f"[staging] {message}")


def run(argv, **kw):
    return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def docker_inspect(caddy, run_fn=run):
    r = run_fn(["docker", "inspect", caddy])
    if r.returncode != 0:
        stop(f"docker could not inspect {caddy}: {(r.stderr or r.stdout).strip()[:200]}")
    return json.loads(r.stdout)[0]


def served_folder(info):
    """The host folder mounted at /srv/web in the Caddy container."""
    for m in info.get("Mounts") or []:
        if m.get("Destination") == "/srv/web":
            return pathlib.Path(m["Source"])
    stop("the container mounts nothing at /srv/web")


def published_port(info):
    """The host port the container's 8443 is published on (127.0.0.1:18443 for the staging stack)."""
    for b in ((info.get("NetworkSettings") or {}).get("Ports") or {}).get("8443/tcp") or []:
        return int(b["HostPort"])
    stop("the container publishes no port for 8443")


def looks_like_a_build(folder):
    return (folder / "index.html").is_file() and (folder / "assets").is_dir()


def basemap_in(folder):
    """The basemap file name the build in `folder` asks for, or None. Exactly one name, or a refusal: two would be a guess."""
    names = set()
    for js in (folder / "assets").glob("*.js"):
        names.update(BASEMAP_IN_BUILD.findall(js.read_text(encoding="utf-8", errors="replace")))
    if len(names) > 1:
        stop(f"the served build asks for more than one basemap file: {sorted(names)}")
    return names.pop() if names else None


def build_values(dockerfile_text, basemap):
    """The VITE_ values of the release image's builder stage, with the basemap file name the served build uses."""
    env = dict(re.findall(r"^\s*(VITE_[A-Z_]+)=(\S+?)\s*\\?$", dockerfile_text, flags=re.M))
    for need in ("VITE_API_URL", "VITE_OIDC_AUTHORITY"):
        if need not in env:
            stop(f"{need} is not in conf/gateway/Dockerfile.web")
    if basemap:
        env["VITE_BASEMAP_PMTILES_URL"] = "/basemap/" + basemap
    else:
        env.pop("VITE_BASEMAP_PMTILES_URL", None)
    return env


def tree(folder):
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def sync(src, dst):
    """Make `dst` hold exactly the files of `src`, in an order a reader never sees half of: new files first, index.html in one rename, then the files that are no longer wanted."""
    dst.mkdir(parents=True, exist_ok=True)
    want, have = tree(src), tree(dst)
    for rel in sorted(want - {"index.html"}):
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file() or target.read_bytes() != (src / rel).read_bytes():
            shutil.copy2(src / rel, target)
    if "index.html" in want:
        tmp = dst / "index.html.new"
        shutil.copy2(src / "index.html", tmp)
        os.replace(tmp, dst / "index.html")
    for rel in sorted(have - want, reverse=True):
        (dst / rel).unlink()
    for d in sorted((p for p in dst.rglob("*") if p.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()


def keep_previous(served, previous):
    if previous.exists():
        shutil.rmtree(previous)
    shutil.copytree(served, previous)


def record_path(served):
    return served.with_name(served.name + ".deploy.json")


def previous_path(served):
    return served.with_name(served.name + ".previous")


def write_record(served, sha, previous_sha):
    record_path(served).write_text(json.dumps({"sha": sha, "previous": previous_sha, "at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds")}, indent=1) + "\n", encoding="utf-8")


def read_record(served):
    try:
        return json.loads(record_path(served).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def served_ok(port, new_index, get=None):
    """(ok, detail): the page the container serves is the new index.html byte for byte, and the entry script it names is served too."""
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE      # the stack's own certificate authority

    def fetch(path):
        with urllib.request.urlopen(f"https://localhost:{port}{path}", timeout=15, context=ctx) as r:
            return r.status, r.read()
    get = get or fetch
    try:
        status, body = get("/")
        if status != 200 or body != new_index:
            return False, f"/ answered {status} and {'is' if body == new_index else 'is not'} the new index.html"
        m = ENTRY_SCRIPT.search(new_index.decode("utf-8", "replace"))
        if not m:
            return False, "the new index.html names no entry script"
        status, _ = get(m.group(1))
        return status == 200, f"the entry script {m.group(1)} answered {status}"
    except OSError as e:
        return False, f"the stack did not answer: {e}"


def build(repo, values, glyphs_from):
    """npm ci and npm run build in repo/web, with the glyph files copied from the served build (offline) and the venv the product copy is read through."""
    web = repo / "web"
    py = repo / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.is_file():
        stop(f"no Python environment at {repo / '.venv'}: the build reads the product copy through it (uv venv .venv; uv pip install -r requirements_lock.txt)")
    glyph_src = glyphs_from / "glyphs"
    glyph_dst = web / "public" / "glyphs"
    if not glyph_src.is_dir():
        stop(f"the served build has no glyphs folder at {glyph_src}")
    if glyph_dst.exists():
        shutil.rmtree(glyph_dst)
    shutil.copytree(glyph_src, glyph_dst)
    env = {**os.environ, **values, "PGDT_GLYPHS": "offline", "PGDT_PYTHON": str(py), "CI": "true"}
    npm = shutil.which("npm") or "npm"
    for argv in ([npm, "ci", "--no-audit", "--no-fund"], [npm, "run", "build"]):
        r = run(argv, cwd=web, env=env)
        if r.returncode != 0:
            stop(f"{' '.join(argv[1:])} failed (exit {r.returncode}): " + " | ".join((r.stdout + r.stderr).strip().splitlines()[-4:])[:400])
    dist = web / "dist"
    if not looks_like_a_build(dist):
        stop("the build produced no dist/index.html and dist/assets")
    return dist


def current_sha(repo):
    r = run(["git", "rev-parse", "HEAD"], cwd=repo)
    return r.stdout.strip() if r.returncode == 0 else ""


def cmd_deploy(args, caddy):
    info = docker_inspect(caddy)
    served, port = served_folder(info), published_port(info)
    if not looks_like_a_build(served):
        stop(f"{served} does not look like a built web application (no index.html and assets/): refusing to write into it")
    if args.sha and current_sha(ROOT) != args.sha:
        stop(f"this checkout is at {current_sha(ROOT)[:10]}, not {args.sha[:10]}")
    sha = args.sha or current_sha(ROOT)
    values = build_values((ROOT / "conf" / "gateway" / "Dockerfile.web").read_text(encoding="utf-8"), os.environ.get("PGDT_STAGING_BASEMAP") or basemap_in(served))
    dist = build(ROOT, values, served)
    previous_sha = read_record(served).get("sha")
    keep_previous(served, previous_path(served))
    sync(dist, served)
    ok, detail = served_ok(port, (dist / "index.html").read_bytes())
    if not ok:
        print(f"[staging] the new build is not served ({detail}); putting the previous one back", file=sys.stderr)
        sync(previous_path(served), served)
        stop("rolled back: the previous build is served again")
    write_record(served, sha, previous_sha)
    print(f"[staging] {sha[:10]} is served on https://localhost:{port} ({detail}); the previous build ({(previous_sha or 'unknown')[:10]}) is kept: `python conf/deploy/staging_web.py rollback`")


def cmd_rollback(caddy):
    info = docker_inspect(caddy)
    served, port = served_folder(info), published_port(info)
    previous = previous_path(served)
    if not looks_like_a_build(served) or not looks_like_a_build(previous):
        stop(f"there is no kept build beside {served} to put back")
    rec = read_record(served)
    scratch = served.with_name(served.name + ".swap")
    if scratch.exists():
        shutil.rmtree(scratch)
    shutil.copytree(served, scratch)
    sync(previous, served)
    shutil.rmtree(previous)
    scratch.rename(previous)
    ok, detail = served_ok(port, (served / "index.html").read_bytes())
    write_record(served, rec.get("previous"), rec.get("sha"))
    back = (rec.get("previous") or "the kept build")[:10]
    print(f"[staging] rolled back to {back}; {detail}" + ("" if ok else " (CHECK THE SITE)"))
    if not ok:
        sys.exit(1)


def cmd_status(caddy):
    info = docker_inspect(caddy)
    served = served_folder(info)
    rec = read_record(served)
    print(json.dumps({"served": str(served), "port": published_port(info), "record": rec, "previous_kept": looks_like_a_build(previous_path(served))}, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("deploy")
    d.add_argument("--sha", default="")
    sub.add_parser("rollback")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    caddy = os.environ.get("PGDT_STAGING_CADDY", CADDY)
    if args.cmd == "deploy":
        cmd_deploy(args, caddy)
    elif args.cmd == "rollback":
        cmd_rollback(caddy)
    else:
        cmd_status(caddy)


if __name__ == "__main__":
    main()
