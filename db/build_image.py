"""Build db/Dockerfile for one PostgreSQL major, its base image and digest taken from db/base_images.json (#786).

    python db/build_image.py --pg-major 18                  -t pgdt-postgis-h3:18-3.7-h3.4.2.3
    python db/build_image.py --pg-major 18 --target upgrade -t pgdt-pg-upgrade:16-to-18
    python db/build_image.py --pg-major 18 --print          -t TAG     # the docker build command, not run

A plain `docker build -f db/Dockerfile db/` is the 16 image: the Dockerfile's defaults are the table's "16" entry. Every build here is
--no-cache, so a cached layer never stands in for a package source that has gone away."""
import argparse
import json
import pathlib
import re
import shlex
import subprocess
import sys

DB = pathlib.Path(__file__).resolve().parent
TABLE = DB / "base_images.json"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def base_image(major: str, table: pathlib.Path = TABLE) -> str:
    """`<image>@sha256:<64 hex>` of `major` in the table. A missing major, or a digest that is not 64 hex or is all zeros, is refused."""
    entries = json.loads(table.read_text(encoding="utf-8"))
    if major not in entries:
        raise SystemExit(f"{table.name} has no entry for PostgreSQL {major} (it has {', '.join(sorted(entries))})")
    image, digest = entries[major]["image"], entries[major]["digest"]
    if not DIGEST.fullmatch(digest) or set(digest.removeprefix("sha256:")) == {"0"}:
        raise SystemExit(f"{table.name}: the digest of PostgreSQL {major} is not a real sha256 digest: {digest}")
    if "@" in image or ":" not in image:
        raise SystemExit(f"{table.name}: the image of PostgreSQL {major} is not <name>:<tag> with no digest: {image}")
    return f"{image}@{digest}"


def build_args(major: str, table: pathlib.Path = TABLE) -> list[str]:
    """The --build-arg pairs of `major`: PG_MAJOR and BASE_IMAGE."""
    return ["--build-arg", f"PG_MAJOR={major}", "--build-arg", f"BASE_IMAGE={base_image(major, table)}"]


def command(major: str, tag: str, target: str | None = None) -> list[str]:
    """`docker build` of db/Dockerfile for `major`, tagged `tag`, at `target` (the last stage when None)."""
    return ["docker", "build", "--no-cache", *build_args(major), *(["--target", target] if target else []),
            "-t", tag, "-f", str(DB / "Dockerfile"), str(DB)]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pg-major", required=True, help="a key of db/base_images.json")
    p.add_argument("--target", choices=["server", "upgrade"], default=None, help="the stage (default: the server image)")
    p.add_argument("-t", "--tag", required=True)
    p.add_argument("--print", action="store_true", help="print the command, do not run it")
    a = p.parse_args(argv)
    cmd = command(a.pg_major, a.tag, a.target)
    if a.print:
        print(shlex.join(cmd))
        return 0
    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    sys.exit(main())
