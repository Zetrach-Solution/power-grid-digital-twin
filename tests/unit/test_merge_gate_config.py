"""governance/policies/merge_gate.yaml: the accounts and the label id that other code trusts, pinned by format where the file lives."""
import pathlib
import re

import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
CFG = yaml.safe_load((REPO / "governance" / "policies" / "merge_gate.yaml").read_text(encoding="utf-8"))


def test_the_real_config_names_both_accounts():
    assert CFG["bot_login"] == "pgdt-agents[bot]" and CFG["project_lead_login"] == "Zhihua-Zhong" and CFG["live_since"]


def test_the_real_config_pins_the_label_go_by_its_graphql_node_id():
    """pgdt-ops' governance/go_check.py reads go_label_id from this file, so the pin's test lives beside the file."""
    assert re.fullmatch(r"LA_[A-Za-z0-9_-]{10,}", CFG["go_label_id"])
