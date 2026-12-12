"""The Healthchecks checks as infra/terraform/healthchecks/main.tf declares them in local.checks, read as text: no HCL parser is in the lock,
and the map is written one attribute per line in a fixed order, so a regular expression reads it whole. Used by the tests only."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
TF_DIR = ROOT / "infra" / "terraform" / "healthchecks"
MAIN_TF = TF_DIR / "main.tf"

KEY_LINE = re.compile(r'^    "([a-z0-9-]+)" = \{$', re.M)
ENTRY = re.compile(r'^    "(?P<key>[a-z0-9-]+)" = \{\n'
                   r'      name    = "(?P<name>[^"]+)"\n'
                   r'      timeout = (?P<timeout>\d+) *(?:#[^\n]*)?\n'
                   r'      grace   = (?P<grace>\d+) *(?:#[^\n]*)?\n'
                   r'      desc    = "(?P<desc>[^"]*)"\n'
                   r'    \}$', re.M)


def checks(path=MAIN_TF):
    """{file key: (check name, timeout, grace, description)}, in the file's order. Raises ValueError when an entry of the map is not in the
    expected shape, so a check written another way is never silently left out."""
    text = pathlib.Path(path).read_text(encoding="utf-8")
    block = text.split("\n  checks = {", 1)[1].split("\n  }\n", 1)[0]
    found = {m["key"]: (m["name"], int(m["timeout"]), int(m["grace"]), m["desc"]) for m in ENTRY.finditer(block)}
    keys = KEY_LINE.findall(block)
    if keys != list(found):
        raise ValueError(f"entries of local.checks not in the expected shape: {sorted(set(keys) - set(found))}")
    return found
