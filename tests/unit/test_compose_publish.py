"""No tracked compose file publishes a port on every address of the host (2026-11-22).

`5432:5432` in a compose file is a door on every address, IPv4 and IPv6 (Zetrach-Solution/power-grid-dt-history#1136 closed it for the development database). A published port must name its host
address: a literal other than 0.0.0.0 and ::, or an interpolation with a default that is one (`${GATEWAY_BIND:-127.0.0.1}`; an interpolation without a default
can come out empty, which Docker reads as every address). The running containers are checked by governance/check_exposure.py.
"""
import pathlib
import re
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
FILES = [f for f in subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
         if re.fullmatch(r"(.*/)?(docker-)?compose[^/]*\.ya?ml", f)]
ALL = {"0.0.0.0", "::", "[::]", ""}


def host_address(spec):
    """The host address a ports entry names, or '' when it names none."""
    if isinstance(spec, dict):
        return str(spec.get("host_ip") or "")
    s = str(spec)
    m = re.match(r"^(\$\{[^}]*\}|\[[0-9a-fA-F:]+\]|\d+\.\d+\.\d+\.\d+):", s)
    if not m:
        return ""
    return m.group(1)


def named(addr):
    m = re.fullmatch(r"\$\{[A-Za-z_][A-Za-z0-9_]*:-([^}]*)\}", addr)
    if m:
        addr = m.group(1)
    return addr not in ALL and not addr.startswith("${")


@pytest.mark.parametrize("addr, ok", [
    ("127.0.0.1", True), ("100.100.1.2", True), ("0.0.0.0", False), ("", False), ("[::]", False),
    ("${GATEWAY_BIND:-127.0.0.1}", True), ("${GATEWAY_BIND:-0.0.0.0}", False), ("${GATEWAY_BIND}", False), ("${GATEWAY_BIND:-}", False),
])
def test_what_counts_as_a_named_address(addr, ok):
    assert named(addr) is ok


@pytest.mark.parametrize("spec, addr", [
    ("127.0.0.1:5432:5432", "127.0.0.1"), ("5432:5432", ""), ("5432", ""), ("0.0.0.0:80:80", "0.0.0.0"),
    ("${B:-127.0.0.1}:${P:-8443}:8443", "${B:-127.0.0.1}"), ({"target": 80, "published": 80}, ""), ({"host_ip": "127.0.0.1"}, "127.0.0.1"),
])
def test_the_host_address_of_a_ports_entry(spec, addr):
    assert host_address(spec) == addr


def test_there_are_compose_files_to_check():
    assert len(FILES) >= 3, FILES


@pytest.mark.parametrize("path", FILES)
def test_every_published_port_names_its_host_address(path):
    doc = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    bad = [f"{svc}: {spec}" for svc, body in (doc.get("services") or {}).items() for spec in (body.get("ports") or [])
           if not named(host_address(spec))]
    assert not bad, f"{path} publishes on every address: {bad}"
