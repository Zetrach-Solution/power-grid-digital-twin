"""Docker hygiene of a user-space host account: the retention of the account's rootless Docker stores, run daily by the user unit
pgdt-docker-hygiene.service of conf/deploy/host_tasks.yaml (user_host_timers, "Docker hygiene") on every role of the ESI server.

    python3 -m orchestration.docker_hygiene --docker ~/bin/docker [--dry-run]

One run, in order:
  1. dangling images (no tag and no digest name) older than GRACE_S: `docker image prune --force --filter until=24h`, never `--all`;
  2. named images that nothing keeps, each older than GRACE_S: `docker image rm` of its names, never `--force`, so Docker itself also refuses an
     image a container still uses;
  3. the build cache down to BUILD_CACHE_CAP: `docker buildx prune --force --max-used-space`;
  4. a report, and only a report, of the dangling anonymous volumes older than GRACE_S (stale_volumes): `docker volume ls --quiet --filter
     dangling=true` and `docker volume inspect`, both read-only. Anonymous is Docker's 64-hex name; a named volume is never listed. When it lists
     any, it prints each and one line with their count and total size (when the host can read their folders) and the run exits 1, so the unit
     fails and shows in `systemctl --user --failed`. A person reads the report and deletes them (RUNBOOK, "Runner pool on ESI"); the leak itself
     is fixed where the throwaway is made (`docker run --rm`, `docker rm -v`).
It never removes a volume and never names a container or `system prune`: the development database's data is a volume of this account, and no step
here may reach it. The only calls that name `volume` are the two read-only ones of VOLUME_READS.

The keep list (keep_list) is derived on every run, never typed here, and an image is kept when any of these names it:
  - a container of this account, running or stopped, uses it;
  - the runner pool's image, orchestration/runners/scaler.py IMAGE, with the tag `latest` (what the scaler runs) or `prev` (the one before the last
    rebuild, its rollback; RUNBOOK, "Runner pool on ESI");
  - a configuration file of CONFIG_FILES names it: every `image:` reference of the compose files (the development database's
    pgdt-postgis-h3 image among them) and every sha256 digest in those files, which pins the Dockerfiles' base images, the compose files' and the units'
    images by digest;
  - an image record of decision 0051 names its digest (conf/deploy/image_digests.py `keep`): read when PGDT_IMAGE_RECORDS names a folder on this
    account (the host that builds the images); RUNBOOK, "Images are built once per merge", says no prune may remove one;
  - a deploy log of conf/deploy/staging_deploy.py (DEPLOY_LOGS, staging's and production's) names its digest: every release a rollback may go back to.
When any source cannot be read, the run removes no named image (fail closed), still runs steps 1 and 3, and exits 1, so the unit shows as failed.

Each image removed or kept is one line, with its name, its size and why; `--dry-run` prints the same lines and removes nothing. Standard library only:
the unit runs the host's own Python 3, as the runner pool's scaler does.
"""
from __future__ import annotations

import argparse
import calendar
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


scaler = _load("pgdt_runner_scaler", ROOT / "orchestration" / "runners" / "scaler.py")

GRACE_S = 24 * 3600                       # an image younger than a day stays: one being built, pulled, tagged or tried right now
GRACE_FILTER = "until=24h"                # the same grace, as `docker image prune --filter` takes it (a test holds the two equal)
# The build cache's budget. A rebuild of the runner image reuses the layers of the last build (the locked environment's among them), which
# buildx prune keeps first, as the most recently used; 20 GB holds one full build of that image. On 2026-12-04 the account held 34.5 GB of
# build cache, 14.9 GB of it reclaimable, under the earlier budget of 50 GB.
BUILD_CACHE_CAP = "20gb"
RUNNER_TAGS = ("latest", "prev")          # the tag the scaler runs and the one kept for a rollback of a rebuild (RUNBOOK, "Runner pool on ESI")
# The repository's files that name images: every compose file and Dockerfile git tracks outside an archive folder (a test holds this equal to
# `git ls-files`), db/Dockerfile's table of base images and the units of host_tasks.yaml.
CONFIG_FILES = (
    "docker-compose.yml",
    "conf/gateway/compose.yaml",
    "conf/gateway/compose.lan.yaml",
    "orchestration/lineage/docker-compose.yml",
    "orchestration/devlake/docker-compose.yml",
    "conf/lake/compose.yaml",
    ".devcontainer/Dockerfile",
    "conf/deploy/api.Dockerfile",
    "conf/gateway/Dockerfile.web",
    "db/Dockerfile",
    "db/base_images.json",
    "db/pgbackrest/Dockerfile",
    "conf/deploy/host_tasks.yaml",
)
# conf/deploy/staging_deploy.py's deploy logs, <profile stage_dir>/deploys.jsonl of staging and production (a test holds them equal), under the home.
DEPLOY_LOGS = (("pgdt", "staging", "deploys.jsonl"), ("pgdt", "production", "deploys.jsonl"))
RECORDS_ENV = "PGDT_IMAGE_RECORDS"        # conf/deploy/image_digests.py ENV_NAME
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
IMAGE_LINE = re.compile(r"^\s*image:\s*([^\s#]+)", re.M)
TIME = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)?$")
NEVER = ("volume", "--volumes", "system")  # no docker call of this module names one of these words but VOLUME_READS (a test holds it)
VOLUME_READS = (("volume", "ls"), ("volume", "inspect"))  # the report's read-only calls; no `volume rm` or `volume prune` is ever run
ANONYMOUS = re.compile(r"[0-9a-f]{64}")   # the name Docker gives an anonymous volume


class HygieneError(Exception):
    """A step that failed or a keep-list source that cannot be read. The message names no secret."""


def log(msg):
    print(f"[docker-hygiene] {msg}", flush=True)


# ---- the keep list (pure but for reading files) --------------------------------------------------------------------------------------------------------------------------------

def familiar(ref) -> str:
    """A reference in Docker's short form: `docker.io/library/postgres:16` and `postgres:16` are one name."""
    for prefix in ("docker.io/library/", "docker.io/", "index.docker.io/library/"):
        if ref.startswith(prefix):
            return ref[len(prefix):]
    return ref


def config_keep(root=ROOT) -> tuple[set[str], set[str]]:
    """({image references}, {digests}) that the configuration names: the runner image's tags, each literal `image:` of CONFIG_FILES (one with a
    variable in it is the deploy's to resolve, and its digests come from the deploy logs) and every sha256 digest in them. A missing file raises."""
    refs = {f"{scaler.IMAGE}:{tag}" for tag in RUNNER_TAGS}
    digests = set()
    for rel in CONFIG_FILES:
        path = pathlib.Path(root) / rel
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            raise HygieneError(f"{rel} cannot be read ({e.__class__.__name__}): the keep list is incomplete") from e
        digests |= set(DIGEST.findall(text))
        for ref in IMAGE_LINE.findall(text):
            if "$" not in ref:
                refs.add(familiar(ref.split("@", 1)[0]) if "@" in ref else familiar(ref))
    return {r for r in refs if ":" in r}, digests


def recorded_digests(environ) -> tuple[set[str], str]:
    """The digests of the image records when RECORDS_ENV names a folder (conf/deploy/image_digests.py kept_digests, its own reader), and what was read.
    Unset: none, as this account builds no image. Set but unreadable raises: then no named image may go."""
    if not environ.get(RECORDS_ENV):
        return set(), f"{RECORDS_ENV} is unset: this account keeps no image records"
    try:
        digests_mod = _load("image_digests", ROOT / "conf" / "deploy" / "image_digests.py")
        found = digests_mod.kept_digests(digests_mod.records_dir(environ))
    except Exception as e:                       # the record module's own errors, a missing package (PyYAML) or an unreadable folder: all stop removal
        raise HygieneError(f"the image records of {RECORDS_ENV} cannot be read ({e.__class__.__name__}: {str(e)[:160]})") from e
    return set(found), f"{len(found)} recorded digests"


def deployed_digests(home) -> tuple[set[str], str]:
    """Every digest a deploy log of this account names (a log that does not exist names none). An unreadable log raises."""
    found, read = set(), []
    for parts in DEPLOY_LOGS:
        path = pathlib.Path(home).joinpath(*parts)
        if not path.is_file():
            continue
        try:
            found |= set(DIGEST.findall(path.read_text(encoding="utf-8")))
        except OSError as e:
            raise HygieneError(f"~/{'/'.join(parts)} cannot be read ({e.__class__.__name__}): the keep list is incomplete") from e
        read.append(f"~/{'/'.join(parts)}")
    return found, f"{len(found)} deployed digests from " + (", ".join(read) if read else "no deploy log")


def keep_list(environ, home, root=ROOT) -> tuple[set[str], set[str], list[str]]:
    """({references}, {digests}, [what each source gave]) that no step may remove. Raises HygieneError when a source cannot be read."""
    refs, digests = config_keep(root)
    said = [f"{len(refs)} references and {len(digests)} digests from the configuration"]
    for extra, what in (recorded_digests(environ), deployed_digests(home)):
        digests |= extra
        said.append(what)
    return refs, digests, said


# ---- what goes (pure) ----------------------------------------------------------------------------------------------------------------------------------------------------------------

def seconds(stamp) -> float | None:
    """Docker's RFC 3339 time as Unix seconds; None when it is missing, the zero time or not readable (then the image counts as new)."""
    m = TIME.match(str(stamp or "").strip())
    if not m or m.group(1).startswith("0001-"):
        return None
    t = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S"))
    zone = m.group(2) or "Z"
    if zone != "Z":
        sign = 1 if zone[0] == "+" else -1
        t -= sign * (int(zone[1:3]) * 3600 + int(zone[4:6]) * 60)
    return float(t)


def age_from(image) -> float | None:
    """The newer of the image's creation and its last tagging: a base image pulled today was created long ago, but is new here."""
    times = [t for t in (seconds(image.get("Created")), seconds((image.get("Metadata") or {}).get("LastTagTime"))) if t is not None]
    return max(times) if times else None


def name_of(image) -> str:
    tags, digests = image.get("RepoTags") or [], image.get("RepoDigests") or []
    return tags[0] if tags else digests[0] if digests else image["Id"][:19]


def size_of(image) -> str:
    return f"{int(image.get('Size') or 0) / 1e9:.2f} GB"


def decide(images, in_use, refs, digests, now, grace=GRACE_S) -> list[tuple[str, dict, str]]:
    """[(verdict, image, why)] for every image: `keep`, `remove` (a named image) or `dangling` (left to `docker image prune`). Pure."""
    out = []
    for image in images:
        tags = [familiar(t) for t in image.get("RepoTags") or []]
        names = image.get("RepoDigests") or []
        own = {image["Id"], *(d for n in names for d in DIGEST.findall(n))}
        born = age_from(image)
        young = born is None or now - born < grace
        if image["Id"] in in_use:
            out.append(("keep", image, "a container uses it"))
        elif young:
            out.append(("keep", image, f"younger than {grace // 3600} h"))
        elif not tags and not names:                    # nothing can name it, so nothing can pin it: `docker image prune` takes it
            out.append(("dangling", image, f"no name, older than {grace // 3600} h"))
        elif set(tags) & refs:
            out.append(("keep", image, "the configuration names " + ", ".join(sorted(set(tags) & refs))))
        elif own & digests:
            out.append(("keep", image, "its digest is recorded, deployed or pinned in the configuration"))
        else:
            out.append(("remove", image, f"no container uses it, nothing keeps it, older than {grace // 3600} h"))
    return out


def stale_volumes(volumes, now, grace=GRACE_S) -> list[dict]:
    """The volumes the report lists, of the dangling ones `docker volume inspect` gave: an anonymous (64-hex) name and older than the grace. A named
    volume is never listed; a time that cannot be read counts as new. Pure."""
    out = []
    for v in volumes:
        born = seconds(v.get("CreatedAt"))
        if ANONYMOUS.fullmatch(str(v.get("Name") or "")) and born is not None and now - born >= grace:
            out.append(v)
    return out


def folder_bytes(path) -> int | None:
    """The bytes of the files under a volume's folder (its Mountpoint), or None when any part cannot be read: in rootless Docker a database's files
    belong to a user of the user namespace, which this account cannot read from outside it. Reads only."""
    if not path or not os.path.isdir(path):
        return None
    total = 0

    def fail(e):
        raise e

    try:
        for top, _, names in os.walk(path, onerror=fail):
            for name in names:
                total += os.lstat(os.path.join(top, name)).st_size
    except OSError:
        return None
    return total


# ---- docker --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

class Docker:
    """The docker CLI of the account's rootless Docker (DOCKER_HOST from the environment). Every call is one of the methods below."""

    def __init__(self, exe, run=subprocess.run, environ=None):
        self.exe, self._run_fn = exe, run
        self._environ = dict(os.environ if environ is None else environ)

    def _run(self, args, timeout=600):
        words = args[2:] if tuple(args[:2]) in VOLUME_READS else args
        if any(word in NEVER for word in words):
            raise HygieneError(f"refused: docker {' '.join(args)} names a volume or the system prune")
        return self._run_fn([self.exe, *args], capture_output=True, text=True, env=self._environ, timeout=timeout)

    def _ok(self, args, what, timeout=600):
        p = self._run(args, timeout)
        if p.returncode:
            raise HygieneError(f"{what} failed (exit {p.returncode}): {(p.stderr or '').strip()[:200]}")
        return p.stdout or ""

    def images(self) -> list[dict]:
        ids = sorted(set(self._ok(["image", "ls", "--quiet", "--no-trunc"], "docker image ls").split()))
        return json.loads(self._ok(["image", "inspect", *ids], "docker image inspect")) if ids else []

    def in_use(self) -> set[str]:
        ids = self._ok(["ps", "--all", "--quiet", "--no-trunc"], "docker ps --all").split()
        if not ids:
            return set()
        return set(self._ok(["container", "inspect", "--format", "{{.Image}}", *ids], "docker container inspect").split())

    def build_cache(self) -> str:
        """`docker buildx du`'s closing lines, as `total X, reclaimable Y`."""
        found = {}
        for line in self._ok(["buildx", "du"], "docker buildx du").splitlines():
            key, sep, value = line.partition(":")
            if sep and key.strip().lower() in ("total", "reclaimable"):
                found[key.strip().lower()] = value.strip()
        return f"total {found.get('total', 'unknown')}, reclaimable {found.get('reclaimable', 'unknown')}"

    def prune_dangling(self) -> str:
        out = self._ok(["image", "prune", "--force", "--filter", GRACE_FILTER], "docker image prune")
        return (out.strip().splitlines() or ["nothing"])[-1]

    def remove(self, image):
        names = image.get("RepoTags") or image.get("RepoDigests") or []
        self._ok(["image", "rm", *names], f"docker image rm {name_of(image)}")

    def prune_build_cache(self) -> str:
        out = self._ok(["buildx", "prune", "--force", "--max-used-space", BUILD_CACHE_CAP], "docker buildx prune", timeout=3600)
        return (out.strip().splitlines() or ["nothing"])[-1]

    def dangling_volumes(self) -> list[dict]:
        """`docker volume inspect` of every volume no container, running or stopped, is on. Reads only."""
        names = sorted(set(self._ok(["volume", "ls", "--quiet", "--filter", "dangling=true"], "docker volume ls").split()))
        return json.loads(self._ok(["volume", "inspect", *names], "docker volume inspect")) if names else []


# ---- the run ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def run(docker, environ, home, now, dry_run=False, root=ROOT) -> int:
    """One pass; 0 when every step and source worked, 1 otherwise. A failed step is logged and the next one still runs."""
    failures = 0
    would = "would remove" if dry_run else "remove"
    try:
        refs, digests, said = keep_list(environ, home, root)
        log("keep list: " + "; ".join(said))
    except HygieneError as e:
        refs = digests = None
        failures += 1
        log(f"error: {e}; no named image is removed this run")
    try:
        verdicts = decide(docker.images(), docker.in_use(), refs or set(), digests or set(), now)
    except HygieneError as e:
        log(f"error: {e}")
        return 1
    for verdict, image, why in verdicts:
        if verdict == "keep" or (verdict == "remove" and refs is None):
            log(f"keep {name_of(image)} {size_of(image)}: {why if verdict == 'keep' else 'the keep list is incomplete'}")
    for verdict, image, why in verdicts:
        if verdict == "dangling":
            log(f"{would} dangling {image['Id'][:19]} {size_of(image)}: {why}")
    if not dry_run:
        try:
            log(f"docker image prune: {docker.prune_dangling()}")
        except HygieneError as e:
            failures += 1
            log(f"error: {e}")
    if refs is not None:
        for verdict, image, why in verdicts:
            if verdict != "remove":
                continue
            log(f"{would} {name_of(image)} {size_of(image)}: {why}")
            if not dry_run:
                try:
                    docker.remove(image)
                except HygieneError as e:
                    failures += 1
                    log(f"error: {e}")
    try:
        before = docker.build_cache()
        if dry_run:
            log(f"build cache {before}: would trim it to {BUILD_CACHE_CAP} (buildx prune has no dry run)")
        else:
            log(f"build cache {before}: trimmed to {BUILD_CACHE_CAP}: {docker.prune_build_cache()}; now {docker.build_cache()}")
    except HygieneError as e:
        failures += 1
        log(f"error: {e}")
    try:
        failures += report_volumes(docker, now)
    except HygieneError as e:
        failures += 1
        log(f"error: {e}")
    return 1 if failures else 0


def report_volumes(docker, now) -> int:
    """Step 4: list the dangling anonymous volumes older than the grace, with one line of their count and total size; remove none. 1 when it
    listed any, so the run exits 1 and the unit fails; 0 otherwise."""
    stale = stale_volumes(docker.dangling_volumes(), now)
    if not stale:
        log(f"volumes: no dangling anonymous volume older than {GRACE_S // 3600} h")
        return 0
    sizes = []
    for v in stale:
        sizes.append(folder_bytes(v.get("Mountpoint")))
        log(f"stale volume {v['Name']} created {v.get('CreatedAt')}: " + (f"{sizes[-1] / 1e9:.2f} GB" if sizes[-1] is not None else "size unknown"))
    known = [s for s in sizes if s is not None]
    size = (f"{sum(known) / 1e9:.2f} GB" + (f" ({len(sizes) - len(known)} of unknown size)" if len(known) < len(sizes) else "")) if known else "size unknown"
    log(f"volumes: {len(stale)} dangling anonymous volumes older than {GRACE_S // 3600} h, {size}; none removed: a person deletes them after "
        "reading this report (RUNBOOK, \"Runner pool on ESI\")")
    return 1


def parse(argv):
    ap = argparse.ArgumentParser(prog="python3 -m orchestration.docker_hygiene", description=__doc__.split("\n")[0])
    ap.add_argument("--docker", default="docker", help="rootless Docker's client (the unit names ~/bin/docker)")
    ap.add_argument("--dry-run", action="store_true", help="print what would be removed and kept; remove nothing")
    return ap.parse_args(argv)


def main(argv=None, environ=None, run_fn=subprocess.run, clock=time.time, home=None) -> int:
    a = parse(sys.argv[1:] if argv is None else argv)
    environ = dict(os.environ if environ is None else environ)
    home = pathlib.Path(home or environ.get("HOME") or pathlib.Path.home())
    log(("dry run: " if a.dry_run else "") + f"grace {GRACE_S // 3600} h, build cache cap {BUILD_CACHE_CAP}")
    return run(Docker(a.docker, run=run_fn, environ=environ), environ, home, clock(), a.dry_run)
