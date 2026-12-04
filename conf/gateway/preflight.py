"""The gateway's bind rule as a check (decision 0033 point 5: the tailnet only, as every listener here is).

    python preflight.py              # reads GATEWAY_BIND from the environment; exit 0 if it is allowed, 2 if not
    python preflight.py --admin      # KEYCLOAK_ADMIN_PORT: set, a port number, not the gateway's

Allowed: an address in the tailnet's range (100.64.0.0/10), the one admitted IIS-network address (iis_lan() below), or the loopback address 127.0.0.1 (a dry run).
Anything else is refused, including 0.0.0.0, any other campus or private address, an IPv6 wildcard, a host name and an empty value.
"""
import importlib.util
import ipaddress
import os
import pathlib
import sys

TAILNET = ipaddress.ip_network("100.64.0.0/10")
# The one address of this host on the IIS network, admitted by the project lead's decision of 2026-11-02 (Lead session; decision 0030 is the precedent for opening
# to the IIS network). Exactly this address: not its subnet, not the host's other interfaces, not a wildcard. The Windows firewall rule is the scope of who may reach it.
# The address is a fact of the host, never written in the repository: the host setting MEMBERS_SITE_SETTING gives it (conf/deploy/host.env.template, read by
# dt/paths.py, loaded by its file; in a release bundle's stack folder, which holds no dt/, the environment variable of that name only). Unset, or not one plain
# IPv4 unicast address outside the tailnet, no IIS address is admitted: the check fails closed.
MEMBERS_SITE_SETTING = "PGDT_MEMBERS_SITE_ADDRESS"
PATHS = pathlib.Path(__file__).resolve().parents[2] / "dt" / "paths.py"


def members_site_setting(environ=None):
    """The host setting's value, or None when it is unset."""
    if not PATHS.is_file():
        env = os.environ if environ is None else environ
        return (env.get(MEMBERS_SITE_SETTING) or "").strip() or None
    spec = importlib.util.spec_from_file_location("pgdt_host_paths", PATHS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.setting(MEMBERS_SITE_SETTING, required=False, environ=environ)


def members_site_problem(value):
    """Why `value` cannot be the admitted IIS address, or None when it can: exactly one IPv4 unicast address in its plain form, not a wildcard, a
    loopback, link-local, multicast or reserved address, and not in the tailnet (which is admitted on its own)."""
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        return f"{MEMBERS_SITE_SETTING}={value!r} is not one IPv4 address"
    if str(ip) != value or ip.is_unspecified or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip in TAILNET:
        return f"{MEMBERS_SITE_SETTING}={value!r} is not a plain unicast IPv4 address outside the tailnet"
    return None


def iis_lan(environ=None):
    """The admitted IIS-network address as a set of at most one: the host setting's value when it holds (members_site_problem), else the empty set."""
    value = members_site_setting(environ)
    return frozenset({value}) if value and members_site_problem(value) is None else frozenset()


def bind_ok(addr, environ=None):
    try:
        ip = ipaddress.IPv4Address(addr)
    except ValueError:
        return False
    return ip in TAILNET or str(ip) == "127.0.0.1" or str(ip) in iis_lan(environ)


def admin_problems(env):
    """What is wrong with the setting that places the administration console. compose.yaml publishes it on 127.0.0.1 and nothing else, so the only thing the
    environment decides is the port: it must be given (there is no default), be a port number, and differ from the gateway's, since two
    listeners on one loopback port would leave one of them unreachable and the other not the one the Operator meant."""
    out = []
    port = env.get("KEYCLOAK_ADMIN_PORT", "")
    if not (port.isdigit() and 1024 <= int(port) <= 65535):
        out.append("KEYCLOAK_ADMIN_PORT is not set to a port number from 1024 to 65535 (the console is published on 127.0.0.1 only, so it is the port that must be chosen)")
    elif port == env.get("GATEWAY_PORT", "8443"):
        out.append("KEYCLOAK_ADMIN_PORT is the same as GATEWAY_PORT")
    return out


if __name__ == "__main__":
    if "--admin" in sys.argv:
        bad = admin_problems(os.environ)
        for b in bad:
            print("REFUSED: " + b, file=sys.stderr)
        sys.exit(2 if bad else 0)
    addr = os.environ.get("GATEWAY_BIND", "")
    if not bind_ok(addr):
        print(f"REFUSED: GATEWAY_BIND={addr!r} is not a tailnet address (100.64.0.0/10), the admitted IIS address (the host setting {MEMBERS_SITE_SETTING}, "
              "which must be set) or 127.0.0.1", file=sys.stderr)
        sys.exit(2)
    print(f"bind ok: {addr}")
