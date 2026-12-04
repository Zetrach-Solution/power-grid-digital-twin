#!/usr/bin/env python3
"""Serve the current map to the project lead's own devices, over Tailscale only (IWA-73).

A stopgap until the web product exists. Retired: PGDT does not use the tailnet (2026-11-25), so no task runs it;
the members reach the product on the members' site. Three rules made it safe to leave running.

1. It binds one address inside Tailscale's range, 100.64.0.0/10, and nothing else.
   Asked for 0.0.0.0, ::, a LAN or a public address, it refuses to start. On
   2026-09-11 a preview started with `python -m http.server` bound every interface
   of this host, its public UTokyo address included, and listed a directory that
   held measured truth. The bind is the first control; a firewall rule scoped to
   Tailscale (docs/runbook/archive/serve_map.md) is the second.
2. It serves an allowlist: the four grid pages (the lead view is the root). Everything else
   under output/, validation/ included, is 404, and nothing is ever listed.
3. It serves exactly the bytes it has scanned. A page is scanned the first time it
   is asked for and again whenever it changes on disk, so a rebuilt map is checked
   before anyone sees it. A page that fails is answered 503 with the reason, never
   with its content.

4. It also serves the per-station hourly files of the grid export, and nothing else beside the pages: exactly
   /hourly_fy2024/<area>/<hex>.f16, with the area one of the ten lower-case area codes and the name lower-case hex, and only a
   name that the export's own manifest.json lists (its `files`). manifest.json itself and the page build's typical_net.bin are
   never served. These are binary float16 blocks, so they are not text-scanned; each file must be exactly the manifest's
   `bytes` and `block_bytes` long and, the first time it is read (and again when it changes), match the manifest's sha256,
   else 503. They are read from disk for each request (a Range is a seek and a read of that span) and never held in memory.
   The folder is derived and internal (disclosure grain station_hourly, audience internal), reached only at the same
   tailnet-only binding. The manifest is re-read when it changes, so a rebuilt export is served without a restart.
5. The same code serves a second folder of large frame files for the hourly lead view: /frames_fy2024/<name>, the name flat,
   lower-case letters, digits and underscore plus .f16, and only a name that folder's manifest.json lists. A file there may be
   large (hundreds of MB): the sha256 is computed in chunks, a Range is a seek, and a whole-file request is streamed in chunks.
   Here the size must equal that file's own `bytes` (there is no per-station block size).

Read-only: GET and HEAD. Standard library only, so any Python on this host runs it.

Usage, from the main checkout:
    python dt/publish/serve_map.py [--port 8765] [--bind 100.x.y.z] [--root DIR]
"""

import argparse
import hashlib
import http.server
import ipaddress
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time

TAILNET = ipaddress.ip_network("100.64.0.0/10")
# The pages this gateway serves, and only these. The three legacy national pages (national_explorer, national_studio, national_flagship) are off the list:
# they carry per-station validation tiers, an accuracy column and a measured-mean export that the grid release's scope (D54) says no served page has. The
# files stay on disk, so putting one back is one line here, and a test checks that the gateway answers 404 for them and that the root reaches the lead view.
# grid-0.4.0: the root is the product shell. The shell's two lazily fetched views are flat files beside it (the gateway serves only plain files that sit directly in its
# directory). The four single pages stay on the list until the shell's walk has passed.
PAGES = (
    "product.html",
    "register.view.json",
    "card.view.json",
    "borders.json",
    "grid_platform.html",
    "station_card.html",
    "register.html",
    "lead_view.html",
)
DEFAULT_PAGE = "product.html"


def page_type(name):
    return (
        "application/json; charset=utf-8" if name.endswith(".json") else "text/html; charset=utf-8"
    )


# Identifiers of the paid NDA smart-meter tables (schema `proprietary`). None may
# appear in a served page. `utility_flow` is left out on purpose: the map uses the
# phrase for public transformer flows in its method catalogue, so it would only
# ever fire on prose.
FORBIDDEN = (
    "proprietary.",
    "sm_pref_30min",
    "sm_mesh_month",
    "sm_mesh_meter_attr",
    "sm_mesh_registry",
    "sm_catalog",
    "sm_readme",
    "large_customer",
)


BLOCK_DIR = "hourly_fy2024"
AREAS = (
    "hokkaido",
    "tohoku",
    "tepco",
    "chubu",
    "hokuriku",
    "kansai",
    "chugoku",
    "shikoku",
    "kyushu",
    "okinawa",
)
BLOCK_NAME = re.compile(r"^(" + "|".join(AREAS) + r")/[0-9a-f]+\.f16$")
BLOCK_TYPE = "application/octet-stream"
FRAMES_DIR = "frames_fy2024"
FRAME_NAME = re.compile(r"^[a-z0-9_]+\.f16$")
CHUNK = 1 << 20  # 1 MB: the unit of every hash and of every streamed response
RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def parse_range(header, size):
    """What a Range request header asks of a body of `size` bytes: None to serve the whole body (no header, a form this server
    does not answer such as several ranges or another unit, or an empty body), "unsatisfiable" for a 416, or (first, last) of the
    one satisfiable byte range, both inclusive. RFC 9110 section 14: `a-b`, `a-` (to the end) and `-n` (the last n bytes);
    `last` is clipped to the end, and a range that starts past the end is unsatisfiable."""
    if not header or size <= 0:
        return None
    m = RANGE.match(header.strip())
    if not m or (m.group(1) == "" and m.group(2) == ""):
        return None
    first, last = m.group(1), m.group(2)
    if first == "":  # the last n bytes
        n = int(last)
        return "unsatisfiable" if n == 0 else (max(size - n, 0), size - 1)
    first = int(first)
    last = size - 1 if last == "" else min(int(last), size - 1)
    if first >= size or (m.group(2) != "" and int(m.group(2)) < first):
        return (
            "unsatisfiable" if first >= size else None
        )  # a reversed range is invalid: ignored, the whole body is served
    return first, last


from dt.core.repo import repo_root


def check_bind(addr):
    """The address to bind, or stop. Only an IPv4 address inside Tailscale's range."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        sys.exit(f"[serve_map] not an address: {addr!r}")
    if ip.version != 4 or ip not in TAILNET:
        sys.exit(
            f"[serve_map] refusing to bind {addr}: only a Tailscale address "
            f"(inside {TAILNET}) is allowed. Never 0.0.0.0, a LAN or a public address."
        )
    return str(ip)


def tailscale_ip():
    exe = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
    try:
        out = subprocess.run(
            [exe, "ip", "-4"], capture_output=True, text=True, timeout=15
        ).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        out = []
    if not out:
        sys.exit(
            "[serve_map] no Tailscale IPv4 address: is Tailscale up? "
            "Not falling back to any other address."
        )
    return out[0]


def scan(data):
    """(ok, reason) for a page's bytes."""
    text = data.decode("utf-8", "replace")
    hits = [m for m in FORBIDDEN if m in text]
    return (False, "forbidden identifiers: " + ", ".join(hits)) if hits else (True, "clean")


def resolve(url_path):
    """The allowlisted page a request names, "" for the root, or None."""
    p = url_path.split("?", 1)[0].split("#", 1)[0]
    if p in ("", "/"):
        return ""
    name = p[1:] if p.startswith("/") else p
    return name if name in PAGES else None


class Gate:
    """Scan-then-serve. Holds each page's bytes as scanned, keyed on size and mtime."""

    def __init__(self, root, log=print):
        self.root, self.log = pathlib.Path(root), log
        self._cache, self._lock = {}, threading.Lock()

    def get(self, name):
        """(status, body, reason): 200 with the scanned bytes, 404, or 503."""
        f = self.root / name
        try:
            if f.is_symlink() or f.resolve().parent != self.root.resolve():
                return (
                    404,
                    b"",
                    "not a plain file in the served directory",
                )  # a symlink could point anywhere
            st = f.stat()
        except OSError:
            return 404, b"", "no such page"
        key = (st.st_size, st.st_mtime_ns)
        with self._lock:
            hit = self._cache.get(name)
            if hit is None or hit[0] != key:
                data = f.read_bytes()
                ok, reason = scan(data)
                hit = (key, data if ok else b"", ok, reason)
                self._cache[name] = hit
                self.log(
                    f"[scan] {name} ({len(data):,} bytes): {'PASS' if ok else 'FAIL'} - {reason}"
                )
        _, data, ok, reason = hit
        return (200, data, reason) if ok else (503, b"", reason)


def block_name(url_path):
    """The part after /hourly_fy2024/ of a request for a station file ("" if there is none), or None if the request is not for
    that folder. The query string is dropped; nothing else is decoded, so an encoded dot or slash never reaches a file name."""
    p = url_path.split("?", 1)[0].split("#", 1)[0]
    prefix = "/" + BLOCK_DIR + "/"
    return p[len(prefix) :] if p.startswith(prefix) else None


def folder_request(url_path):
    """(folder directory name, the part after it) when the request is for one of the manifest-listed folders, else None."""
    p = url_path.split("?", 1)[0].split("#", 1)[0]
    for d in (BLOCK_DIR, FRAMES_DIR):
        prefix = "/" + d + "/"
        if p.startswith(prefix):
            return d, p[len(prefix) :]
    return None


def sha256_of_handle(fh):
    """The sha256 of an open file from its start, read in chunks (a frame file may be hundreds of MB; it is never held whole).
    Leaves the position at the end; the caller seeks."""
    h = hashlib.sha256()
    fh.seek(0)
    while True:
        chunk = fh.read(CHUNK)
        if not chunk:
            return h.hexdigest()
        h.update(chunk)


def sha256_of(path):
    """The sha256 of the file at `path`."""
    with open(path, "rb") as fh:
        return sha256_of_handle(fh)


class Changed(Exception):
    """The file under an open handle changed while it was being sent; the response is abandoned, never completed."""


def stamp(fh):
    """What the gateway keys a verified file on: the size and modification time of the open file itself."""
    st = os.fstat(fh.fileno())
    return (st.st_size, st.st_mtime_ns)


class Folder:
    """The files under <root>/<subdir>: the folder's manifest.json is the allowlist, and bytes come from disk. `per_block` is True
    for the station files (every file must also be the manifest's block_bytes long)."""

    def __init__(self, root, subdir, name_re, per_block, log=print):
        self.dir, self.log = pathlib.Path(root) / subdir, log
        self.subdir, self.name_re, self.per_block = subdir, name_re, per_block
        self._manifest = (
            None,
            None,
        )  # (key of manifest.json on disk, (files, block_bytes or None) or None)
        self._verified = {}  # name -> (size, mtime_ns) of the content whose sha256 matched
        self._lock = threading.Lock()

    def _load(self):
        """(files, block_bytes) from manifest.json, or None if it is absent or not usable. Re-read when the file changes."""
        m = self.dir / "manifest.json"
        try:
            st = m.stat()
        except OSError:
            return None
        key = (st.st_size, st.st_mtime_ns)
        with self._lock:
            if self._manifest[0] != key:
                parsed = None
                try:
                    d = json.loads(m.read_text(encoding="utf-8"))
                    files = d["files"]
                    bb = d["block_bytes"] if self.per_block else None
                    if isinstance(files, dict) and (
                        not self.per_block or (isinstance(bb, int) and bb > 0)
                    ):
                        parsed = (
                            {
                                n: (int(v["bytes"]), v["sha256"])
                                for n, v in files.items()
                                if self.name_re.match(n)
                            },
                            bb,
                        )
                except (ValueError, KeyError, TypeError) as e:
                    self.log(f"[{self.subdir}] manifest.json is not usable: {type(e).__name__}")
                self._manifest = (key, parsed)
                self._verified = {}
                if parsed:
                    self.log(
                        f"[{self.subdir}] manifest.json: {len(parsed[0]):,} files"
                        + (f", {parsed[1]:,} bytes each" if self.per_block else "")
                    )
            return self._manifest[1]

    def open(self, name):
        """(status, handle, key, reason): 200 with the OPEN file and its key (size, mtime_ns), 404, or 503 (key None); the caller closes the handle. The
        bytes that are hashed and the bytes that are sent come from this one handle, so replacing the file by a rename after the
        check (a rebuilt export) cannot put other bytes into a response that began with the verified ones. Nothing is read into
        memory beyond the one hash check on first read."""
        if not self.name_re.match(name):
            return 404, None, None, "not on the allowlist"
        loaded = self._load()
        if loaded is None:
            return 404, None, None, "no export is published in this folder"
        files, block_bytes = loaded
        if name not in files:
            return 404, None, None, "not in the export's manifest"
        want_bytes, want_sha = files[name]
        f = self.dir / name
        try:
            if f.is_symlink() or f.parent.is_symlink() or f.resolve() != self.dir.resolve() / name:
                return 404, None, None, "not a plain file in the served directory"
            fh = open(f, "rb")
        except OSError:
            return 404, None, None, "no such file"
        try:
            if not os.path.samestat(os.fstat(fh.fileno()), os.stat(f)):
                fh.close()
                return 404, None, None, "the file was replaced while it was being opened"
            key = stamp(fh)
            if key[0] != want_bytes or (self.per_block and key[0] != block_bytes):
                fh.close()
                return (
                    503,
                    None,
                    None,
                    (
                        f"{name}: {key[0]} bytes on disk, the manifest says {want_bytes}"
                        + (f" and block_bytes {block_bytes}" if self.per_block else "")
                    ),
                )
            with self._lock:
                ok = self._verified.get(name) == key
            if not ok:
                if sha256_of_handle(fh) != want_sha:
                    fh.close()
                    self.log(f"[{self.subdir}] {name}: sha256 differs from the manifest")
                    return 503, None, None, f"{name}: content differs from the manifest's sha256"
                if (
                    stamp(fh) != key
                ):  # changed under the hash: nothing is known about what was hashed
                    fh.close()
                    return 503, None, None, f"{name}: changed while it was being checked"
                with self._lock:
                    self._verified[name] = key
            fh.seek(0)
            return 200, fh, key, "ok"
        except BaseException:
            fh.close()
            raise


def Blocks(root, log=print):
    """The per-station files under <root>/hourly_fy2024."""
    return Folder(root, BLOCK_DIR, BLOCK_NAME, True, log)


def Frames(root, log=print):
    """The large frame files under <root>/frames_fy2024."""
    return Folder(root, FRAMES_DIR, FRAME_NAME, False, log)


def iter_handle(fh, first, last, key):
    """The bytes first..last (inclusive) of the verified open file, in chunks of at most CHUNK. Before every chunk the open file's
    own size and modification time must still be `key`, the ones the check saw: a file rewritten in place under a response raises
    Changed, so the response is cut short and never completes with a mixture of old and new bytes."""
    fh.seek(first)
    left = last - first + 1
    while left > 0:
        if stamp(fh) != key:
            raise Changed("the file changed while it was being sent")
        chunk = fh.read(min(CHUNK, left))
        if not chunk:
            raise Changed("the file ended before the bytes the check saw")
        left -= len(chunk)
        yield chunk


def make_server(addr, port, root, log=print):
    """The server itself, without the bind check. main() checks; tests bind loopback."""
    gate = Gate(root, log)
    folders = {BLOCK_DIR: Blocks(root, log), FRAMES_DIR: Frames(root, log)}

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version, sys_version = "pgdt-map", ""

        def _block(self, folder, rel, head_only):
            status, fh, key, reason = folders[folder].open(rel)
            try:
                self._block_open(status, fh, key, reason, head_only)
            finally:
                if fh is not None:
                    fh.close()

        def _block_open(self, status, fh, key, reason, head_only):
            span, stream = None, False
            size = key[0] if key else 0
            if status != 200:
                body = f"{status}: {reason}".encode() + bytes([10])
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
            else:
                span = (
                    None
                    if self.headers.get("If-Range")
                    else parse_range(self.headers.get("Range"), size)
                )
                if span == "unsatisfiable":
                    status, body = 416, b""
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                else:
                    first, last = span if span else (0, size - 1)
                    status = 206 if span else 200
                    body, stream = b"", not head_only
                    self.send_response(status)
                    if span:
                        self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                    self.send_header("Content-Type", BLOCK_TYPE)
                self.send_header("Accept-Ranges", "bytes")
            length = (last - first + 1) if status in (200, 206) else len(body)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if head_only:
                return
            if stream:
                try:
                    for chunk in iter_handle(fh, first, last, key):
                        self.wfile.write(chunk)
                except Changed as e:
                    log(f"[{self.path}] {e}: the response is cut short")
                    self.close_connection = True
            else:
                self.wfile.write(body)

        def _answer(self, head_only):
            hit = folder_request(self.path)
            if hit is not None:
                return self._block(hit[0], hit[1], head_only)
            name = resolve(self.path)
            if name == "":
                self.send_response(302)
                self.send_header("Location", "/" + DEFAULT_PAGE)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if name is None:
                status, body, reason = 404, b"", "not on the allowlist"
            else:
                status, body, reason = gate.get(name)
            span = None
            if status != 200:
                body = f"{status}: {reason}\n".encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
            else:
                # A byte range of the bytes the gate has scanned (never of the file on disk). If-Range is not honoured: a client
                # that sends it gets the whole body, which is always correct.
                span = (
                    None
                    if self.headers.get("If-Range")
                    else parse_range(self.headers.get("Range"), len(body))
                )
                total = len(body)
                if span == "unsatisfiable":
                    status, body = 416, b""
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                elif span:
                    status, body = 206, body[span[0] : span[1] + 1]
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {span[0]}-{span[1]}/{total}")
                    self.send_header("Content-Type", page_type(name))
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", page_type(name))
                self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def do_GET(self):
            self._answer(False)

        def do_HEAD(self):
            self._answer(True)

        def log_message(self, fmt, *args):
            log(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {self.client_address[0]} {fmt % args}")

    return http.server.ThreadingHTTPServer((addr, port), Handler), gate


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument(
        "--bind", help="a Tailscale address; default: this host's, from `tailscale ip -4`"
    )
    ap.add_argument("--root", help="directory holding the pages; default: <repository>/output")
    a = ap.parse_args(argv)
    addr = check_bind(a.bind or tailscale_ip())
    root = pathlib.Path(a.root) if a.root else repo_root() / "output"
    log = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
    srv, gate = make_server(addr, a.port, root, log)
    for p in PAGES:  # scan up front, so a failure shows at start
        status, _, reason = gate.get(p)
        log(f"[start] {p}: {status} ({reason})")
    log(f"[start] serving {root} on http://{addr}:{a.port}/ (Tailscale only; Ctrl+C stops)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
