"""Every tool install_user_env.sh downloads is pinned: no *_VERSION or *_SHA256 assignment is left empty (2026-12-11: an empty
restic pin made the installer exit 1 on every release move, and nothing failed in CI)."""

import pathlib
import re

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "orchestration" / "host" / "install_user_env.sh"


def test_no_pinned_tool_is_left_empty():
    text = SCRIPT.read_text(encoding="utf-8")
    pins = re.findall(r"^([A-Z0-9_]+_(?:VERSION|SHA256))=(\S*)", text, flags=re.M)
    assert pins, "no pins found"
    empty = [name for name, value in pins if not value or value.startswith("#")]
    assert not empty, f"empty pins: {empty}"


def test_every_sha256_pin_is_64_hex():
    text = SCRIPT.read_text(encoding="utf-8")
    for name, value in re.findall(r"^([A-Z0-9_]+_SHA256)=(\S+)", text, flags=re.M):
        assert re.fullmatch(r"[0-9a-f]{64}", value), name


def test_every_download_has_its_own_checksum_pin():
    text = SCRIPT.read_text(encoding="utf-8")
    urls = re.findall(r"^([A-Z0-9_]+)_URL=https://", text, flags=re.M)
    assert "PSQL" in urls and "LIBPQ" in urls, urls
    unpinned = [stem for stem in urls if not re.search(rf"^{stem}_SHA(?:256|512)=\S", text, flags=re.M)]
    assert not unpinned, f"downloads without a checksum pin: {unpinned}"
