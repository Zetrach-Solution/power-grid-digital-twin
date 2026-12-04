#!/usr/bin/env python3
"""Staging runs the release images (decision 0051, slice 3): the digests the build workflow recorded for the merged commit, started as the committed `staging` identity on
the members' site's own compose file, then probed and recorded.

    python conf/deploy/staging_deploy.py deploy --sha SHA [--record] [--summary FILE]
    python conf/deploy/staging_deploy.py bundle --dir RELEASE_BUNDLE      # staging on a user-space host (ESI): switch to a release bundle's digests
    python conf/deploy/staging_deploy.py rollback                         # ... back to the release served before, read from the deploy log
    python conf/deploy/staging_deploy.py show                             # ... what is served, what a rollback would serve, the volumes (read-only)

Run by the `deploy` job of .github/workflows/build_images.yml after its `build` job, on every push to main, with `--record`. Run by hand from a clean checkout of an
earlier recorded commit to put that commit's images back on staging (the rollback: a redeploy of a recorded digest, never a build).

What it does, in order; any check that fails stops it before anything is started:
  1. the checkout is the commit (the compose file and the identity file come from the same commit as the images);
  2. the record of that commit (conf/deploy/image_digests.py, the folder PGDT_IMAGE_RECORDS names) exists, and its pgdt-api and pgdt-web pins resolve in the local store;
  3. conf/gateway/env/staging.env names the compose file env/lan.env names, binds 127.0.0.1 and port 18443;
  4. no container of another compose project publishes 18443 (until the Operator has retired it, the old stack `pgdt_gateway_dryrun` does), and the staging Keycloak
     volume exists (the Operator makes it once: RUNBOOK, "Retire the dryrun staging stack"), so a first run never starts Keycloak on an empty store by accident;
  5. with --record: a GitHub Deployment in the environment `staging`, task `deploy:images`, ref the commit, both digests in its payload, status in_progress;
  6. `conf/gateway/release_up.sh staging up` with PGDT_API_IMAGE and PGDT_WEB_IMAGE set to the pins and PGDT_IMAGE_TAG to the commit (the record's tag `<name>:<commit>`
     names the same two images). Compose takes these from the environment before any env file, and env_check.py refuses them in the staging secrets file;
  7. the availability probe of RUNBOOK "Service levels" against https://localhost:18443, retried while the proxy starts; then the status success, or failure.

A failed deploy is not rolled back by itself: the stack is left as compose left it, the record says failure, and the run fails. The way back is this command for the
previous recorded commit (RUNBOOK, "Staging deploys itself"). It never calls the folder swap of conf/deploy/staging_web.py, and it holds no secret: the secrets file is
the operator's, named by PGDT_ENV_DIR in the runner's environment, and release_up.sh reads it.

Staging on a user-space host (RUNBOOK, "Staging on ESI"): `bundle`, `rollback` and `show`, run by the Lead as the staging account of the ESI server. There staging is three
user units of conf/deploy/host_tasks.yaml (user_host_services, `staging`): the publication database, the API and the proxy, each a container of one release pinned by
digest, on rootless Docker, with only the proxy published, on 127.0.0.1:18443, which the Lead reaches with `ssh -L`. The units read what they run from the served file
(~/pgdt/staging/current.env: the tag, the three pins, the database volume and the basemap volume) and nothing else; this script is the only writer of that file.
  bundle    takes a release bundle (conf/deploy/build_bundle.py, copied to the host), refused while group or other may read any part of it: every file against
            MANIFEST.sha256; the tag, the commit, the run and the three digests
            from RELEASE.txt; `docker load` of pgdt-api, pgdt-web and pgdt-pubdb, and each pin must then resolve to its digest in the local store (Docker's containerd
            image store). Then the bundle's snapshot is restored into volumes of the release's own, pgdt-stg-pub-<tag> (the database) and
            pgdt-stg-basemap-<tag> (the basemap files), by the snapshot's own pub-restore.sh on a throwaway database container on an internal network: only the
            publication surface (the schemas pub, pub_internal, metadata and tenancy of one sealed run; nothing of the warehouse, nothing proprietary), proved
            against the source's own counts and checksums ("restored and verified"); a volume this run made and could not fill is removed again. Then the served
            file is written, the three units are restarted, and the availability probe asks https://localhost:18443 for the public copy (the API and the database)
            and the web shell. A deploy whose probe fails puts the previous release back; a failed first deploy, with none to put back, stops the three units.
  rollback  serves the release that was served before the current one, read from the deploy log (~/pgdt/staging/deploys.jsonl), never typed: its pins and its
            two volumes, which a deploy never removes. A second rollback goes one release further back. It builds, loads and restores nothing.
  show      prints the served release (or that none is, and why), the rollback target and the staging volumes that neither of them uses; it changes nothing.
Each `bundle` and `rollback` appends one line to the deploy log: the time, the action, the outcome, the release's tag, commit, run, pins and volumes, and the
line it would roll back to. The passwords never reach this script: the database steps run under `sops exec-env` (the encrypted ~/.config/pgdt/staging.sops.env,
the age key ~/.config/sops/age/keys.txt), and `docker run --env NAME` passes each by name. Docker itself keeps a running container's environment in clear
(`docker inspect`, its config.v2.json), which only this account and root may read. It refuses a secrets file that holds a value in clear, and a key or a
secrets file that another account may read. Every `docker run` of a pinned image has `--pull never`: an image that is not in the local store is an error, never a
download.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GW = ROOT / "conf" / "gateway"
NL = chr(10)

ENVIRONMENT = "staging"
TASK = "deploy:images"                 # GitHub's `deploy:<what>` form; Actions' own deployment of a job's environment is task `deploy`
PORT = "18443"
BIND = "127.0.0.1"
ORIGIN = f"https://localhost:{PORT}"
SERVED = ("pgdt-api", "pgdt-web")      # what compose.lan.yaml runs of ours; it has no publication database, so no pgdt-pubdb
GIT_BASH_RELATIVE = (("Git", "bin", "bash.exe"), ("Git", "usr", "bin", "bash.exe"))
WSL_LAUNCHER_PARTS = ("system32", "sysnative", "windowsapps")


class Stop(Exception):
    """A check said no, or a step failed. The message names no secret."""


def log(msg):
    print(f"[staging] {msg}", flush=True)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise Stop(f"{path.name} cannot be loaded")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


digests = load("image_digests", HERE / "image_digests.py")
promote = load("promote", HERE / "promote.py")
env_check = load("env_check", GW / "env_check.py")
probes = promote.load_probes()                 # orchestration/availability_ping.py, the one probe module
PROBE = tuple(ORIGIN + p for p in promote.PROBE_PATHS)   # the deploy-time probe's paths, on staging


# ---- the rules (pure; the tests call these) --------------------------------------------------------------------------------------------------------------------------------

def identity(name) -> dict:
    return env_check.parse((GW / "env" / f"{name}.env").read_text(encoding="utf-8"))


def identity_problems(staging, lan) -> list[str]:
    """Staging is the members' site's stack definition with its own identity: the same compose file, the loopback, port 18443."""
    out = []
    if not lan.get("GATEWAY_COMPOSE_FILE") or staging.get("GATEWAY_COMPOSE_FILE") != lan.get("GATEWAY_COMPOSE_FILE"):
        out.append("env/staging.env does not name the compose file env/lan.env names: staging runs prod's stack definition")
    if staging.get("GATEWAY_BIND") != BIND:
        out.append(f"env/staging.env does not bind {BIND}")
    if staging.get("GATEWAY_PORT") != PORT:
        out.append(f"env/staging.env does not publish port {PORT}")
    if staging.get("GATEWAY_PROJECT") == lan.get("GATEWAY_PROJECT") or staging.get("KEYCLOAK_VOLUME") == lan.get("KEYCLOAK_VOLUME"):
        out.append("env/staging.env shares a project or a volume with env/lan.env")
    return out


def release_env(rec) -> dict:
    """The values the deploy hands compose: the two pins, and the commit as the tag (the record keeps `<name>:<commit>` on the same images)."""
    out = {digests.PIN_VARS[n]: digests.pin(n, rec["images"][n]["digest"]) for n in SERVED}
    out["PGDT_IMAGE_TAG"] = rec["commit"]
    return out


def foreign_holders(projects, own) -> list[str]:
    """The compose projects (or `(no project)`) of the containers that publish the port, other than this stack's own."""
    return sorted({p or "(no project)" for p in projects} - {own})


def deployment_body(rec, run_url) -> dict:
    images = {n: rec["images"][n]["digest"] for n in SERVED}
    return {"ref": rec["commit"], "task": TASK, "environment": ENVIRONMENT, "production_environment": False, "transient_environment": False,
            "auto_merge": False, "required_contexts": [],
            "payload": {"commit": rec["commit"], "images": images, "pins": {digests.PIN_VARS[n]: digests.pin(n, d) for n, d in images.items()},
                        "record_run": rec.get("run", ""), "run_url": run_url},
            "description": " ".join(f"{n} {d[:19]}" for n, d in images.items())}


def summary(rec, state, detail) -> str:
    lines = [f"### Staging (https://localhost:{PORT}) at {rec['commit'][:10]}: {state}", "", "| image | digest |", "|---|---|"]
    lines += [f"| {n} | `{rec['images'][n]['digest']}` |" for n in SERVED]
    lines += ["", detail, ""]
    return NL.join(lines)


def is_wsl_launcher(path) -> bool:
    return bool({p.lower() for p in pathlib.PureWindowsPath(str(path)).parts} & set(WSL_LAUNCHER_PARTS))


def git_bash(which=shutil.which, environ=None, windows=None, exists=os.path.isfile):
    """Git Bash on Windows (never the WSL launcher, which cannot open Windows paths), else `bash`. None when there is none."""
    environ = os.environ if environ is None else environ
    windows = (os.name == "nt") if windows is None else windows
    if not windows:
        return which("bash")
    for root in dict.fromkeys(r for r in (environ.get(k) for k in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")) if r):
        for rel in GIT_BASH_RELATIVE:
            exe = str(pathlib.PureWindowsPath(root, *rel))
            if exists(exe):
                return exe
    found = which("bash")
    return None if found is None or is_wsl_launcher(found) else found


# ---- the host (injected in tests) -----------------------------------------------------------------------------------------------------------------------------------------

class Host:
    """docker, git and release_up.sh. `run` returns an object with returncode, stdout and stderr, as subprocess.run does."""

    def __init__(self, run=None):
        self.run = run or digests._run

    def head(self) -> str:
        r = self.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"])
        return r.stdout.strip() if r.returncode == 0 else ""

    def image_id(self, ref):
        return digests.Docker(self.run).image_id(ref)

    def port_projects(self, port) -> list[str]:
        r = self.run(["docker", "ps", "--filter", f"publish={port}", "--format", '{{.Label "com.docker.compose.project"}}'])
        if r.returncode != 0:
            raise Stop(f"docker could not list the containers that publish {port}: {(r.stderr or r.stdout).strip()[:200]}")
        return [line.strip() for line in r.stdout.splitlines()]

    def volume_exists(self, name) -> bool:
        return self.run(["docker", "volume", "inspect", name]).returncode == 0

    def release_up(self, env) -> int:
        bash = git_bash()
        if not bash:
            raise Stop("no usable bash (Git Bash on Windows) to run release_up.sh")
        venv = ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin")
        full = {**os.environ, **env, "PATH": str(venv) + os.pathsep + os.environ.get("PATH", ""), "MSYS_NO_PATHCONV": "1"}
        return subprocess.run([bash, str(GW / "release_up.sh"), ENVIRONMENT, "up"], env=full).returncode


def probe(urls=PROBE, attempts=12, wait=10, check=None, sleep=time.sleep):
    """RUNBOOK's availability probe through the probe module's probe_urls, with the members' site's timeout and User-Agent, retried while the proxy
    makes its certificate: (ok, detail)."""
    check = check or (lambda: probes.probe_urls(urls, promote.PROBE_TIMEOUT, promote.PROBE_AGENT))
    ok, detail = False, "not run"
    for i in range(attempts):
        ok, detail = check()
        if ok:
            return True, detail
        if i + 1 < attempts:
            sleep(wait)
    return False, detail


# ---- the command -----------------------------------------------------------------------------------------------------------------------------------------------------------

def deploy(sha, folder, host, gh=None, run_url="", prober=probe) -> dict:
    """Start staging at the recorded digests of `sha` and probe it. Returns the record. Raises Stop on any refusal or failure (with gh, the deployment says failure)."""
    if not digests.COMMIT.fullmatch(sha or ""):
        raise Stop(f"{sha!r} is not a full 40-character commit")
    head = host.head()
    if head != sha:
        raise Stop(f"this checkout is {head[:10] or 'unreadable'}, not {sha[:10]}: the compose and identity files come from the commit that is deployed")
    try:
        rec = digests.read(folder, sha)
    except digests.RecordError as e:
        raise Stop(str(e)) from None
    if rec is None:
        raise Stop(f"there is no image record of {sha[:10]}: the build job did not build this commit")
    staging = identity("staging")
    bad = identity_problems(staging, identity("lan"))
    if bad:
        raise Stop("; ".join(bad))
    for name in SERVED:
        digest = rec["images"][name]["digest"]
        if host.image_id(digests.pin(name, digest)) != digest:
            raise Stop(f"{digests.pin(name, digest)} is not in the local image store: a recorded image is gone (no prune may remove it: `image_digests.py keep`)")
    others = foreign_holders(host.port_projects(PORT), staging["GATEWAY_PROJECT"])
    if others:
        raise Stop(f"port {PORT} is published by another stack ({', '.join(others)}): the Operator retires it first (RUNBOOK, \"Retire the dryrun staging stack\")")
    if not host.volume_exists(staging["KEYCLOAK_VOLUME"]):
        raise Stop(f"the staging Keycloak volume {staging['KEYCLOAK_VOLUME']} does not exist: the Operator makes it once (RUNBOOK, \"Retire the dryrun staging stack\"), "
                   "so that Keycloak never starts on an empty store by accident")
    deployment_id = None
    if gh is not None:
        made = gh.call("POST", "/deployments", deployment_body(rec, run_url))
        if "id" not in made:
            raise Stop(f"the staging deployment was not recorded: {json.dumps(made)[:200]}")
        deployment_id = made["id"]
        set_status(gh, deployment_id, "in_progress", f"starting {sha[:10]} on {PORT}", run_url)

    def fail(msg):
        if deployment_id is not None:
            set_status(gh, deployment_id, "failure", msg, run_url)
        raise Stop(msg)

    log(f"release_up.sh staging up at {sha[:10]}: " + ", ".join(f"{n} {rec['images'][n]['digest'][:19]}" for n in SERVED))
    code = host.release_up(release_env(rec))
    if code != 0:
        fail(f"release_up.sh staging up exited {code}")
    ok, detail = prober()
    if not ok:
        fail(f"the availability probe on {PORT} did not answer 200 on both URLs: {detail}")
    if deployment_id is not None:
        set_status(gh, deployment_id, "success", f"{sha[:10]} serves on {PORT}; probe {detail}", run_url)
    log(f"{sha[:10]} is served on {ORIGIN}; probe {detail}")
    return rec


def set_status(gh, deployment_id, state, description, run_url):
    gh.call("POST", f"/deployments/{deployment_id}/statuses",
            {"state": state, "description": description[:140], "log_url": run_url, "environment": ENVIRONMENT, "environment_url": ORIGIN, "auto_inactive": True})


# ---- staging on a user-space host (RUNBOOK, "Staging on ESI"): a release bundle, rootless Docker, the account's systemd, sops ----------------------------------------

OWN = ("pgdt-api", "pgdt-web", "pgdt-pubdb")                       # the three images of a release bundle; staging on the host runs all three
STAGE_DIR = "~/pgdt/staging"                                       # the served file and the deploy log; the bundles are copied to <it>/releases/<tag>
SERVED_FILE = "current.env"                                        # what the units read (EnvironmentFile=), written only here
DEPLOY_LOG = "deploys.jsonl"                                       # one line per bundle and rollback
SECRETS_FILE = "~/.config/pgdt/staging.sops.env"                   # the four passwords, encrypted to the account's age key (dotenv, made by the Lead)
AGE_KEY = "~/.config/sops/age/keys.txt"                            # the account's age key, mode 0600, made by the Lead on the host; never in the repository
SOPS = "~/.local/bin/sops"                                         # installed by orchestration/host/install_user_env.sh, checksum pinned
DOCKER = "~/bin/docker"                                            # rootless Docker's client
USER_UNITS = ("pgdt-stg-pubdb.service", "pgdt-stg-api.service", "pgdt-stg-web.service")   # host_tasks.yaml user_host_services `staging`
SECRET_NAMES = ("PUB_DB_PASSWORD", "PUB_API_RO_PASSWORD", "PUB_API_INTERNAL_PASSWORD", "PUB_LOG_W_PASSWORD")   # pub-restore.sh's and the units' names
SERVED_VARS = ("PGDT_STG_TAG", "PGDT_API_IMAGE", "PGDT_WEB_IMAGE", "PGDT_PUBDB_IMAGE", "PGDT_STG_PUB_VOLUME", "PGDT_STG_BASEMAP_VOLUME")
PUB_VOLUME_PREFIX = "pgdt-stg-pub-"                                # + the tag: one database volume per release, kept for the rollback
BASEMAP_VOLUME_PREFIX = "pgdt-stg-basemap-"                       # + the tag: the basemap files pub-restore puts in place; the proxy mounts it read-only
LOAD_NETWORK = "pgdt-stg-load"                                     # internal: the throwaway database of a restore reaches nothing outside it
LOAD_DB = "pgdt-stg-load-db"
USER_PROBE = (ORIGIN + promote.API_PROBE_PATH, ORIGIN + "/")       # the public copy (the API, its roles and the database) and the web shell; no Keycloak here
RESTORED = "restored and verified"                                 # pub-restore.sh's last line when the proof held
TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")               # conf/deploy/build_bundle.py check_tag: also a valid volume name after the prefix
ENCRYPTED = re.compile(r"ENC\[AES256_GCM,")
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def expand(path) -> pathlib.Path:
    return pathlib.Path(os.path.expanduser(str(path)))


def manifest_problems(folder) -> list[str]:
    """What MANIFEST.sha256 of a bundle does not hold: a listed file missing or with another sha256, a file of the folder it does not list."""
    folder = pathlib.Path(folder)
    man = folder / "MANIFEST.sha256"
    if not man.is_file():
        return [f"{folder} has no MANIFEST.sha256: it is not a release bundle"]
    out, listed = [], set()
    for line in man.read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"([0-9a-f]{64})  (\S.*)", line)
        if not m or ".." in pathlib.PurePosixPath(m.group(2)).parts or m.group(2).startswith("/"):
            out.append(f"MANIFEST.sha256: a line that is not `<sha256>  <relative path>`: {line[:80]!r}")
            continue
        rel = m.group(2)
        listed.add(rel)
        f = folder / rel
        if not f.is_file():
            out.append(f"{rel} is listed in MANIFEST.sha256 and missing")
            continue
        h = hashlib.sha256()
        with open(f, "rb") as fh:
            for block in iter(lambda fh=fh: fh.read(8 * 1024 * 1024), b""):
                h.update(block)
        if h.hexdigest() != m.group(1):
            out.append(f"{rel} does not have the sha256 MANIFEST.sha256 records")
    present = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and p.name != "MANIFEST.sha256"}
    out += [f"{rel} is in the bundle and not in MANIFEST.sha256" for rel in sorted(present - listed)]
    return out


def read_release(folder) -> dict:
    """{tag, commit, run_id, images: {name: digest}} of a bundle, from RELEASE.txt and the snapshot's manifest. Raises Stop on anything missing or malformed."""
    folder = pathlib.Path(folder)
    try:
        rel = json.loads((folder / "RELEASE.txt").read_text(encoding="utf-8"))
        snap = json.loads((folder / "snapshot" / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Stop(f"{folder}: RELEASE.txt or snapshot/manifest.json cannot be read ({e.__class__.__name__}): it is not a release bundle") from None
    tag, commit, run_id = str(rel.get("tag", "")), str(rel.get("commit", "")), str(rel.get("run_id", ""))
    if not TAG.fullmatch(tag) or not digests.COMMIT.fullmatch(commit) or not run_id:
        raise Stop("RELEASE.txt does not name a valid tag, a full commit and a run")
    if snap.get("run_id") != run_id:
        raise Stop(f"the snapshot holds the run {snap.get('run_id')!r}, not the {run_id!r} RELEASE.txt names")
    images = rel.get("images") or {}
    bad = [n for n in OWN if not digests.DIGEST.fullmatch(str(images.get(n, "")))]
    if bad:
        raise Stop(f"RELEASE.txt names no sha256 digest for {', '.join(bad)}")
    for n in OWN:
        if not (folder / "images" / f"{n}.tar").is_file():
            raise Stop(f"the bundle has no images/{n}.tar")
    if not (folder / "snapshot" / "pub-restore.sh").is_file():
        raise Stop("the bundle's snapshot has no pub-restore.sh")
    return {"tag": tag, "commit": commit, "run_id": run_id, "images": {n: images[n] for n in OWN}}


def pub_volume(tag) -> str:
    if not TAG.fullmatch(tag or ""):
        raise Stop(f"{tag!r} is not a release tag")
    return PUB_VOLUME_PREFIX + tag


def basemap_volume(tag) -> str:
    return BASEMAP_VOLUME_PREFIX + pub_volume(tag)[len(PUB_VOLUME_PREFIX):]


def served_values(entry) -> dict:
    """The served file's values for a deploy log entry: the tag, the three pins, the database volume and the basemap volume."""
    pins = entry["images"]
    return {"PGDT_STG_TAG": entry["tag"], "PGDT_API_IMAGE": pins["pgdt-api"], "PGDT_WEB_IMAGE": pins["pgdt-web"], "PGDT_PUBDB_IMAGE": pins["pgdt-pubdb"],
            "PGDT_STG_PUB_VOLUME": entry["volume"], "PGDT_STG_BASEMAP_VOLUME": entry["basemap"]}


def served_text(entry) -> str:
    values = served_values(entry)
    for name, value in values.items():
        if not re.fullmatch(r"[A-Za-z0-9@:._-]+", value):
            raise Stop(f"{name}={value!r} is not a plain value")        # the units expand these in a shell: nothing but name characters
    head = ("# Written by conf/deploy/staging_deploy.py (bundle or rollback): the release the staging units run. No secret. Edited by nothing else;"
            " the deploy log beside it records each change.")
    return NL.join([head] + [f"{n}={values[n]}" for n in SERVED_VARS]) + NL


def read_log(path) -> list[dict]:
    path = pathlib.Path(path)
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def served_entry(entries) -> dict | None:
    """The entry staging serves: the newest one whose outcome is `served`."""
    return next((e for e in reversed(entries) if e.get("outcome") == "served"), None)


def rollback_target(entries) -> dict:
    """The entry a rollback serves: the one the served entry names as `previous`. Raises Stop when there is none."""
    now = served_entry(entries)
    if now is None:
        raise Stop("nothing has been served from the deploy log yet: there is nothing to roll back")
    if now.get("previous") is None:
        raise Stop(f"{now['tag']} is the first release served here: there is no earlier one to roll back to")
    found = [e for e in entries if e.get("id") == now["previous"]]
    if not found:
        raise Stop(f"the deploy log has no entry {now['previous']}, which the served entry names as its previous")
    return found[0]


def secrets_problems(secrets, key, posix=None) -> list[str]:
    """What is wrong with the encrypted secrets file and the age key, read without decrypting anything: each exists and only this account may read it,
    and the secrets file is sops's dotenv form with every one of SECRET_NAMES encrypted (sops leaves the names in clear, never a value)."""
    posix = (os.name == "posix") if posix is None else posix
    out = []
    for what, path in (("the age key", key), ("the secrets file", secrets)):
        path = pathlib.Path(path)
        if not path.is_file():
            out.append(f"{what} {path} is not there (RUNBOOK, \"Staging on ESI\", the secrets)")
        elif posix and stat.S_IMODE(path.stat().st_mode) & 0o077:
            out.append(f"{what} {path} may be read by another account: chmod 600 {path}")
    if out:
        return out
    lines = dict(line.split("=", 1) for line in pathlib.Path(secrets).read_text(encoding="utf-8").splitlines() if "=" in line and not line.startswith("#"))
    if "sops_mac" not in lines or not any(k.startswith("sops_age__") for k in lines):
        out.append(f"{secrets} is not a sops file encrypted to an age key: make it with the command of RUNBOOK, \"Staging on ESI\"")
    for name in SECRET_NAMES:
        if name not in lines:
            out.append(f"{secrets} names no {name}")
        elif not ENCRYPTED.match(lines[name]):
            out.append(f"{secrets} holds {name} in clear: encrypt the file again with sops; a value in clear is never used")
    return out


def bundle_problems(folder, posix=None) -> list[str]:
    """The parts of a release bundle that group or other may read, write or enter: a bundle holds the members' content, so it is this account's alone."""
    posix = (os.name == "posix") if posix is None else posix
    if not posix:
        return []
    folder = pathlib.Path(folder)
    out = [p for p in [folder, *folder.rglob("*")] if not p.is_symlink() and stat.S_IMODE(p.stat().st_mode) & 0o077]
    return [f"{len(out)} part(s) of {folder} may be read by another account, {out[0]} first: chmod -R go-rwx {folder.parent}"] if out else []


def load_db_command(docker, pin, volume) -> str:
    """The shell command sops exec-env runs to start the throwaway database of a restore: the password reaches docker by name only."""
    return ("export POSTGRES_PASSWORD=\"$PUB_DB_PASSWORD\"; exec " + " ".join(shlex.quote(str(a)) for a in [
        docker, "run", "--pull", "never", "--detach", "--rm", "--name", LOAD_DB, "--network", LOAD_NETWORK, "--network-alias", "pub-db", "--shm-size", "256m",
        "--env", "POSTGRES_PASSWORD", "--env", "POSTGRES_DB=pgdt_pub", "--volume", f"{volume}:/var/lib/postgresql/data", pin]))


def restore_command(docker, pin, snapshot, basemap) -> str:
    """The shell command sops exec-env runs for the bundle's own restore (pub-restore.sh), with the four passwords passed by name."""
    env = [a for n in SECRET_NAMES for a in ("--env", n)]
    return "exec " + " ".join(shlex.quote(str(a)) for a in [
        docker, "run", "--pull", "never", "--rm", "--network", LOAD_NETWORK, *env, "--volume", f"{snapshot}:/snapshot:ro", "--volume", f"{basemap}:/basemap",
        "--entrypoint", "/bin/sh", pin, "/snapshot/pub-restore.sh"])


class UserHost:
    """Rootless Docker, the account's systemd and sops on a user-space host. `run(argv, env=None)` returns returncode, stdout and stderr, as subprocess.run does."""

    def __init__(self, docker=DOCKER, sops=SOPS, secrets=SECRETS_FILE, key=AGE_KEY, run=None):
        self.docker_bin = str(expand(docker)) if expand(docker).is_file() else "docker"
        self.sops, self.secrets, self.key = str(expand(sops)), str(expand(secrets)), str(expand(key))
        self.run = run or digests._run
        runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid() if hasattr(os, 'getuid') else 0}"
        self.env = {"DOCKER_HOST": os.environ.get("DOCKER_HOST") or f"unix://{runtime}/docker.sock", "SOPS_AGE_KEY_FILE": self.key}

    def docker(self, *args):
        return self.run([self.docker_bin, *args], env=self.env)

    def image_id(self, ref):
        r = self.docker("image", "inspect", "--format", "{{.Id}}", ref)
        return r.stdout.strip() if r.returncode == 0 else None

    def load(self, archive) -> bool:
        return self.docker("load", "--input", str(archive)).returncode == 0

    def volume_exists(self, name) -> bool:
        return self.docker("volume", "inspect", name).returncode == 0

    def volumes(self, prefix) -> list[str]:
        r = self.docker("volume", "ls", "--quiet", "--filter", f"name={prefix}")
        return sorted(v for v in r.stdout.split() if v.startswith(prefix)) if r.returncode == 0 else []

    def with_secrets(self, command):
        """`sops exec-env --same-process <secrets file> <command>`: the shell that runs the command has the decrypted values in its environment and
        nowhere else; the command names them, never holds them."""
        return self.run([self.sops, "exec-env", "--same-process", self.secrets, command], env=self.env)

    def restart(self, units) -> int:
        return self.run(["systemctl", "--user", "restart", *units], env=self.env).returncode

    def stop(self, units) -> int:
        return self.run(["systemctl", "--user", "stop", *units], env=self.env).returncode


def _now():
    return datetime.datetime.now(datetime.UTC).strftime(STAMP)


def write_served(stage, entry):
    stage = pathlib.Path(stage)
    stage.mkdir(parents=True, exist_ok=True)
    tmp = stage / (SERVED_FILE + ".writing")
    tmp.write_bytes(served_text(entry).encode("utf-8"))
    os.replace(tmp, stage / SERVED_FILE)


def append_log(stage, entry):
    with open(pathlib.Path(stage) / DEPLOY_LOG, "a", encoding="utf-8", newline=NL) as f:
        f.write(json.dumps(entry, sort_keys=True) + NL)


def restore_pub(host, release, pin, volume, basemap, snapshot):
    """The bundle's snapshot into the release's own database and basemap volumes, through its pub-restore.sh on a throwaway database container. A
    volume that already holds this snapshot is only verified (pub-restore.sh's own rule). A volume this run made and could not fill is removed again."""
    made = [v for v in (volume, basemap) if not host.volume_exists(v)]
    for v in made:
        if host.docker("volume", "create", "--label", f"pgdt.staging.tag={release['tag']}", "--label", f"pgdt.staging.run={release['run_id']}",
                       v).returncode != 0:
            raise Stop(f"docker could not create the volume {v}")
    host.docker("rm", "--force", LOAD_DB)                                # a throwaway left by an interrupted run; never the served database
    if host.docker("network", "inspect", LOAD_NETWORK).returncode != 0:
        host.docker("network", "create", "--internal", LOAD_NETWORK)
    ok, detail = False, ""
    try:
        r = host.with_secrets(load_db_command(host.docker_bin, pin, volume))
        if r.returncode != 0:
            raise Stop(f"the throwaway database did not start: {(r.stderr or r.stdout).strip()[-300:]}")
        r = host.with_secrets(restore_command(host.docker_bin, pin, snapshot, basemap))
        print((r.stdout or "")[-1500:], flush=True)
        ok = r.returncode == 0 and RESTORED in (r.stdout or "")
        detail = (r.stderr or r.stdout or "").strip()[-500:]
    finally:
        host.docker("stop", "--time", "60", LOAD_DB)
        if not ok:
            for v in made:
                host.docker("volume", "rm", v)
    if not ok:
        raise Stop(f"the restore of {release['run_id']} into {volume} did not end in '{RESTORED}'"
                   + (f"; the volume(s) this run made were removed ({', '.join(made)})" if made else "") + f": {detail}")


def switch(stage, host, entry, before, prober) -> dict:
    """Serve `entry`: the served file, the three units restarted, the probe. On a failed probe the entry `before` (if any) is served again. The outcome is
    appended to the deploy log either way; a failure raises Stop."""
    write_served(stage, entry)
    code = host.restart(USER_UNITS)
    ok, detail = (False, f"systemctl --user restart exited {code}") if code != 0 else prober()
    entry = dict(entry, outcome="served" if ok else "failed", detail=detail)
    append_log(stage, entry)
    if ok:
        log(f"{entry['tag']} ({entry['commit'][:10]}) is served on {ORIGIN}; probe {detail}")
        return entry
    if before is not None:
        write_served(stage, before)
        back = f"; {before['tag']} is served again" if host.restart(USER_UNITS) == 0 else f"; putting {before['tag']} back failed too: systemctl --user status"
    else:
        back = ("; there was no release before it, so the staging units are stopped" if host.stop(USER_UNITS) == 0
                else "; there was no release before it, and stopping the staging units failed: systemctl --user status")
    raise Stop(f"{entry['action']} of {entry['tag']} failed: {detail}{back}")


def user_deploy(bundle, stage, host, prober=None, now=_now) -> dict:
    """`bundle`: staging on the user-space host switched to a release bundle's digests and its data (see the module's docstring)."""
    prober = prober or (lambda: probe(USER_PROBE, attempts=18))
    bundle, stage = pathlib.Path(bundle).resolve(), pathlib.Path(stage)
    bad = secrets_problems(host.secrets, host.key)
    if bad:
        raise Stop("; ".join(bad))
    if not pathlib.Path(host.sops).is_file():
        raise Stop(f"no sops at {host.sops}: run orchestration/host/install_user_env.sh")
    entries = read_log(stage / DEPLOY_LOG)
    now_served = served_entry(entries)
    bad = bundle_problems(bundle)
    if bad:
        raise Stop("; ".join(bad))
    release = read_release(bundle)
    if now_served is not None and now_served["tag"] == release["tag"]:
        raise Stop(f"{release['tag']} is already served: nothing to do (a rollback goes to the release before it)")
    log(f"checking every file of {bundle} against MANIFEST.sha256")
    bad = manifest_problems(bundle)
    if bad:
        raise Stop("the bundle does not hold its manifest: " + "; ".join(bad[:5]))
    pins = {n: digests.pin(n, release["images"][n]) for n in OWN}
    for n in OWN:
        if host.image_id(pins[n]) != release["images"][n]:
            if not host.load(bundle / "images" / f"{n}.tar"):
                raise Stop(f"docker load of images/{n}.tar failed")
            if host.image_id(pins[n]) != release["images"][n]:
                raise Stop(digests.NO_PIN.format(ref=pins[n]) + "; on Linux, \"features\": {\"containerd-snapshotter\": true} in ~/.config/docker/daemon.json")
    volume, basemap = pub_volume(release["tag"]), basemap_volume(release["tag"])
    log(f"restoring the run {release['run_id']} into {volume} and {basemap}")
    restore_pub(host, release, pins["pgdt-pubdb"], volume, basemap, bundle / "snapshot")
    entry = {"id": max([e.get("id", 0) for e in entries], default=0) + 1, "at": now(), "action": "deploy", "tag": release["tag"],
             "commit": release["commit"], "run_id": release["run_id"], "images": pins, "volume": volume, "basemap": basemap, "bundle": str(bundle),
             "previous": now_served["id"] if now_served else None}
    return switch(stage, host, entry, now_served, prober)


def user_rollback(stage, host, prober=None, now=_now) -> dict:
    """`rollback`: the release served before the current one, from the deploy log; nothing is loaded, restored or built."""
    prober = prober or (lambda: probe(USER_PROBE, attempts=18))
    stage = pathlib.Path(stage)
    entries = read_log(stage / DEPLOY_LOG)
    target = rollback_target(entries)
    current = served_entry(entries)
    for ref in target["images"].values():
        if host.image_id(ref) != ref.split("@", 1)[1]:
            raise Stop(f"{ref} of {target['tag']} is no longer in the local image store: deploy its bundle again instead")
    for v in (target["volume"], target["basemap"]):
        if not host.volume_exists(v):
            raise Stop(f"the volume {v} of {target['tag']} is gone: deploy its bundle again instead")
    entry = {"id": max(e.get("id", 0) for e in entries) + 1, "at": now(), "action": "rollback", "tag": target["tag"], "commit": target["commit"],
             "run_id": target["run_id"], "images": dict(target["images"]), "volume": target["volume"], "basemap": target["basemap"],
             "bundle": target.get("bundle", ""),
             "previous": target.get("previous"), "rolled_back_from": current["tag"]}
    return switch(stage, host, entry, current, prober)


def user_show(stage, host) -> list[str]:
    """What is served (or that nothing is, and why), what a rollback would serve, and the staging volumes neither uses (a deploy never removes
    one). Changes nothing."""
    entries = read_log(pathlib.Path(stage) / DEPLOY_LOG)
    now_served = served_entry(entries)
    last = entries[-1] if entries else None
    failed = [f"last {last['action']}: {last['tag']} failed at {last['at']}: {last.get('detail', '')}"] if last and last.get("outcome") == "failed" else []
    if now_served is None:
        if failed:
            return ["served: nothing; the staging units were stopped, as there was no release before the one that failed", *failed]
        return ["served: nothing yet"]
    lines = [f"served: {now_served['tag']} ({now_served['commit'][:10]}, run {now_served['run_id']}), {now_served['action']} at {now_served['at']}, "
             f"volumes {now_served['volume']} and {now_served['basemap']}", *failed]
    lines += [f"  {n}: {ref}" for n, ref in now_served["images"].items()]
    keep = {now_served["volume"], now_served["basemap"]}
    try:
        target = rollback_target(entries)
        lines.append(f"rollback would serve: {target['tag']} ({target['commit'][:10]}), volumes {target['volume']} and {target['basemap']}")
        keep |= {target["volume"], target["basemap"]}
    except Stop as e:
        lines.append(f"rollback: {e}")
    spare = [v for prefix in (PUB_VOLUME_PREFIX, BASEMAP_VOLUME_PREFIX) for v in host.volumes(prefix) if v not in keep]
    lines.append("other staging volumes (neither served nor the rollback target): " + (", ".join(spare) if spare else "none"))
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split(NL)[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("deploy")
    d.add_argument("--sha", required=True)
    d.add_argument("--record", action="store_true", help="record a GitHub Deployment in `staging` (needs GITHUB_TOKEN and GITHUB_REPOSITORY)")
    d.add_argument("--summary", default="", help="a file the result is appended to (the job summary)")
    b = sub.add_parser("bundle", help="staging on a user-space host: switch to a release bundle's digests and data (RUNBOOK, \"Staging on ESI\")")
    b.add_argument("--dir", required=True, help="the release bundle's folder on this host, e.g. ~/pgdt/staging/releases/<tag>")
    r = sub.add_parser("rollback", help="staging on a user-space host: serve the release served before the current one, from the deploy log")
    s = sub.add_parser("show", help="staging on a user-space host: what is served and what a rollback would serve; changes nothing")
    for p in (b, r, s):
        p.add_argument("--stage-dir", default=STAGE_DIR, help=f"the served file and the deploy log (default {STAGE_DIR})")
        p.add_argument("--docker", default=DOCKER, help=f"rootless Docker's client (default {DOCKER}, else docker on PATH)")
    a = ap.parse_args(argv)
    if a.cmd in ("bundle", "rollback", "show"):
        host = UserHost(docker=a.docker)
        try:
            if a.cmd == "bundle":
                user_deploy(expand(a.dir), expand(a.stage_dir), host)
            elif a.cmd == "rollback":
                user_rollback(expand(a.stage_dir), host)
            else:
                print(NL.join(user_show(expand(a.stage_dir), host)))
        except (Stop, digests.RecordError) as e:
            print(f"[staging] STOP: {e}", file=sys.stderr, flush=True)
            return 1
        return 0
    gh = None
    if a.record:
        repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
        if not repo or not token:
            print("[staging] STOP: --record needs GITHUB_REPOSITORY and GITHUB_TOKEN (the workflow sets both)", file=sys.stderr)
            return 1
        gh = promote.GitHub(repo, token)
    try:
        rec = deploy(a.sha.strip().lower(), digests.records_dir(), Host(), gh, os.environ.get("RUN_URL", ""))
        state, detail = "served", f"Recorded in the environment `{ENVIRONMENT}` (task `{TASK}`)." if gh else "Not recorded (no --record)."
    except (Stop, digests.RecordError) as e:
        print(f"[staging] STOP: {e}", file=sys.stderr, flush=True)
        if a.summary:
            with open(a.summary, "a", encoding="utf-8") as f:
                f.write(f"### Staging at {a.sha[:10]}: not served{NL}{NL}{e}{NL}")
        return 1
    if a.summary:
        with open(a.summary, "a", encoding="utf-8") as f:
            f.write(summary(rec, state, detail))
    return 0


if __name__ == "__main__":
    sys.exit(main())
