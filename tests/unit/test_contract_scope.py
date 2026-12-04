"""governance/contract_scope.py: the contracts fast tier cuts only database contracts, only for a change that cannot affect them, and never leaves a name undefined."""
import ast
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "governance"))
import contract_scope as cs  # noqa: E402

SRC = (REPO / "governance" / "check_contracts.py").read_text(encoding="utf-8").replace("\r\n", "\n")


def test_every_database_contract_is_a_section_of_the_runner():
    ids = [cid for cid, _, _ in cs.sections(SRC)]
    assert cs.DB_CONTRACTS <= set(ids) and len(ids) == len(set(ids))


def test_only_a_change_confined_to_the_safe_places_skips_the_database_contracts():
    assert not cs.db_contracts_needed(["web/src/App.tsx", "docs/product/x.md", "tests/unit/test_x.py", "orchestration/a.py", "governance/main_audit.py", ".github/workflows/gates.yml"])
    for path in ("dt/api/app.py", "db/migrate_042.sql", "data/MANIFEST.yaml", "docs/key_numbers.json", "governance/check_contracts.py", "governance/policies/roles.yaml",
                 "pipelines/sync_canonical.py", "README.md", "CLAUDE.md", "dbt/models/x.sql"):
        assert cs.db_contracts_needed(["web/src/App.tsx", path]), path
    assert cs.db_contracts_needed([]) and cs.db_contracts_needed(None)                       # nothing listed: run everything


def test_a_documentary_change_cuts_database_contracts_and_nothing_else_and_keeps_the_line_numbers():
    skip, why = cs.plan(SRC, ["web/src/App.tsx"])
    assert skip and set(skip) <= cs.DB_CONTRACTS
    out = cs.cut(SRC, skip)
    ast.parse(out)
    assert out.count("\n") == SRC.count("\n")
    for cid in skip:
        assert f'check("{cid} (database contract, skipped by the fast tier' in out
    assert cs.plan(SRC, ["dt/api/app.py"])[0] == []


def test_a_section_that_a_kept_section_reads_from_is_kept_too_so_no_name_is_undefined():
    secs = cs.sections(SRC)
    deps = cs.dependencies(SRC, secs)
    skip, _ = cs.plan(SRC, ["web/src/App.tsx"])
    kept = [cid for cid, _, _ in secs if cid not in skip]
    assert all(not (deps.get(c, set()) & set(skip)) for c in kept)
    # the property itself: planting a dependency of a kept section on a database one keeps that one
    src = "x = 1\n# C8 a\nv = q('a')\ncheck('C8', v)\n# C16 b\ncheck('C16', v)\n"
    assert cs.plan(src, ["web/a.ts"])[0] == [] and cs.dependencies(src, cs.sections(src))["C16"] == {"C8"}
    src2 = "x = 1\n# C8 a\nv = q('a')\ncheck('C8', v)\n# C16 b\ncheck('C16', x)\n"
    assert cs.plan(src2, ["web/a.ts"])[0] == ["C8"]


def test_the_launcher_is_in_front_of_the_lock_and_runs_the_cut_source_once():
    head = SRC.split("# Contracts lock, two slots", 1)[0]
    assert '("--changed-from" in sys.argv or _STATE_OFF or _NO_DB or _DB_ONLY) and "_FAST_TIER" not in globals()' in head and "_cs.cut(_src, _skip, state_ids=" in head and "sys.exit(0)" in head


STATE = {"C1", "C2", "C30", "C33", "C34"}


def test_the_state_contracts_are_exactly_the_five_and_database_contracts():
    assert cs.STATE_CONTRACTS == STATE and STATE <= cs.DB_CONTRACTS


def test_on_a_pull_request_the_state_contracts_and_nothing_else_are_cut_whatever_the_change_is():
    skip, why = cs.plan(SRC, ["dt/api/app.py"], state=True, fast=False)
    assert set(skip) == STATE and "pull request" in why
    assert set(cs.plan(SRC, ["dt/engine/estimate/v6_5.py", "db/migrate_043.sql"], state=True, fast=False)[0]) == STATE
    assert not {"C15", "C17", "C17a", "C17b", "C17c", "C19", "C16"} & set(skip)               # the code-side firewall, the key numbers and the unit tests still run


def test_without_a_pull_request_nothing_is_cut_for_state():
    assert cs.plan(SRC, None)[0] == [] and cs.plan(SRC, ["dt/x.py"])[0] == []                 # main, the daily run and a manual run


def test_a_documentary_change_on_a_pull_request_cuts_both_sets_and_keeps_what_a_kept_section_reads():
    skip, _ = cs.plan(SRC, ["web/src/App.tsx"], state=True)
    assert STATE <= set(skip)
    deps = cs.dependencies(SRC, cs.sections(SRC))
    kept = [c for c, _, _ in cs.sections(SRC) if c not in skip]
    assert all(not (deps.get(c, set()) & set(skip)) for c in kept)


def test_a_cut_state_contract_says_it_is_state_and_where_it_runs_and_the_count_does_not_move():
    skip, _ = cs.plan(SRC, ["dt/api/app.py"], state=True, fast=False)
    out = cs.cut(SRC, skip, state_ids=cs.STATE_CONTRACTS)
    ast.parse(out)
    assert out.count(chr(10)) == SRC.count(chr(10))
    for cid in STATE:
        assert f'check("{cid} (database state, not run on a pull request: it runs when the database is written and daily on main)"' in out


def test_the_values_the_cut_sections_hand_on_are_defined_outside_them():
    header = SRC[:SRC.index("# C1 ")]
    assert "_m028 = False if _NO_DB else q(" in header and "_PENDING = " in header and "_fy" not in header.split("print(", 1)[1]
    assert "import flow_year as _fy" in SRC[SRC.index("# C1 "):SRC.index("# C2 ")]


def test_the_runner_turns_the_state_cut_on_for_a_pull_request_in_ci_and_on_request():
    head = SRC.split("# Contracts lock, two slots", 1)[0]
    assert "_cs0.state_off(sys.argv, _ev)" in head and "state=_STATE_OFF" in head


def test_an_edit_to_a_state_contract_itself_makes_it_run_on_the_pull_request():
    # C1's section, C30's section and their self-tests live in the runner; the judgement modules are what they call
    for planted in ("governance/check_contracts.py", "governance/contract_scope.py", "governance/flow_year.py", "governance/hold_rows.py", "dt/db/client.py"):
        skip, why = cs.plan(SRC, ["dt/api/app.py", planted], state=True, fast=False)
        assert STATE.isdisjoint(skip), (planted, skip)
        assert "they run" in why


def test_the_modules_a_state_contract_calls_are_found_in_its_source_and_the_ones_they_import_too():
    inputs = cs.state_inputs(SRC)
    assert {"governance/flow_year.py", "governance/hold_rows.py"} <= inputs
    assert "governance/check_contracts.py" not in inputs                        # that one is in STATE_ALWAYS_INPUTS
    assert not inputs & {"web/", "dt/api/app.py"}


def test_a_new_import_in_a_state_section_widens_the_inputs_without_anyone_editing_a_list(tmp_path):
    (tmp_path / "governance").mkdir()
    (tmp_path / "governance" / "m1.py").write_text("import m2" + chr(10), encoding="utf-8")
    (tmp_path / "governance" / "m2.py").write_text("x = 1" + chr(10), encoding="utf-8")
    src = chr(10).join(["# C1 a", "import m1 as _m", "check('C1', True)", "# C16 b", "import other", "check('C16', True)", ""])
    assert cs.state_inputs(src, tmp_path) == {"governance/m1.py", "governance/m2.py"}


def test_a_change_that_cannot_be_listed_cuts_no_state_contract():
    assert cs.plan(SRC, None, state=True)[0] == [] and cs.plan(SRC, None, state=True, fast=False)[0] == []


def test_only_a_pull_request_inside_actions_or_the_flag_turns_the_state_cut_on():
    pr = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_ACTIONS": "true"}
    assert cs.state_off([], pr) and cs.state_off(["--skip-state"], {}) and not cs.state_off([], {})
    assert not cs.state_off([], {"GITHUB_EVENT_NAME": "pull_request"})                  # a shell that inherited the event name alone is not CI
    assert not cs.state_off([], {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_ACTIONS": "true"})


def test_a_full_run_is_never_cut_by_a_variable_it_inherited():
    leaked = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_ACTIONS": "true", "PGDT_CONTRACTS_FULL": "1"}
    assert not cs.state_off([], leaked) and not cs.state_off(["--skip-state"], leaked)
    skip, _ = cs.plan(SRC, ["dt/api/app.py"], state=cs.state_off([], leaked), fast=False)
    assert skip == []                                                                   # all five run


def test_the_change_is_listed_against_the_base_branch_for_a_pull_request_and_the_previous_head_for_a_push_in_actions(tmp_path):
    before = "3" * 40
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"before": before, "after": "4" * 40}), encoding="utf-8")
    push = {"GITHUB_EVENT_NAME": "push", "GITHUB_ACTIONS": "true", "GITHUB_EVENT_PATH": str(event)}
    assert cs.change_base({"GITHUB_EVENT_NAME": "pull_request", "GITHUB_BASE_REF": "main"}) == "origin/main"
    assert cs.change_base(push) == before
    assert cs.change_base({**push, "GITHUB_ACTIONS": ""}) == ""                          # a shell that inherited the event name is not CI
    assert cs.change_base({**push, "GITHUB_EVENT_NAME": "workflow_dispatch"}) == ""
    assert cs.change_base({**push, "GITHUB_EVENT_PATH": str(tmp_path / "missing.json")}) == ""
    assert cs.change_base({k: v for k, v in push.items() if k != "GITHUB_EVENT_PATH"}) == ""
    for text in ('{"before": "%s"}' % ("0" * 40), '{"before": "main"}', "[1]", "not json"):    # a new branch, not a commit, not an object, unreadable
        event.write_text(text, encoding="utf-8")
        assert cs.change_base(push) == "", text


def test_a_push_that_asks_for_the_state_cut_runs_the_state_contracts_when_its_merge_touches_their_inputs_and_in_doubt():
    skip, why = cs.plan(SRC, ["docs/decisions/0052.md", "dt/api/app.py"], state=cs.state_off(["--skip-state"], {"GITHUB_EVENT_NAME": "push"}), fast=False)
    assert STATE <= set(skip) and not (set(skip) & (cs.DB_CONTRACTS - STATE)) and "database state" in why      # only the five, never another database contract
    assert STATE.isdisjoint(cs.plan(SRC, ["dt/db/client.py"], state=True, fast=False)[0])
    assert cs.plan(SRC, None, state=True, fast=False)[0] == []                          # no base (change_base gave ''): nothing is cut
    assert not cs.state_off([], {"GITHUB_EVENT_NAME": "push", "GITHUB_ACTIONS": "true"})  # a push without the flag is never cut


def test_the_runner_lists_the_change_through_change_base_and_names_a_push_cut_as_such():
    head = SRC.split("# Contracts lock, two slots", 1)[0]
    assert "_cs.change_base(_ev)" in head and "not run for a merge to main that touches none of its inputs" in head


def test_verify_sets_the_flag_for_the_contracts_it_runs():
    verify = (REPO / "governance" / "verify.py").read_text(encoding="utf-8")
    assert '"PGDT_CONTRACTS_FULL": "1"' in verify


def test_the_marker_the_launcher_tests_split_the_runner_at_exists_so_the_split_cannot_silently_cover_the_whole_file():
    assert SRC.count("# Contracts lock, two slots") == 1


def test_conf_is_narrowed_to_the_gateway_and_the_tally_names_the_skipped():
    assert cs.db_contracts_needed(["conf/gateway/Caddyfile"]) is False
    assert cs.db_contracts_needed(["conf/run/fy2024.yaml"]) is True and cs.db_contracts_needed(["conf/model/v6_5.yaml"]) is True
    assert "skipped by the fast tier: not run" in SRC and "_skipped = sum(1 for n in PASSES" in SRC


def test_a_change_to_the_lock_or_pyproject_runs_the_database_job_and_every_database_contract():
    """Zetrach-Solution/power-grid-dt-history#1858 (91 library updates, the lock alone) had its database job skipped: the lock was listed as a safe place. A library is what every contract computes with."""
    for f in ("requirements_lock.txt", "pyproject.toml", "./requirements_lock.txt"):
        assert cs.db_job_needed([f]) and cs.db_contracts_needed([f]), f
        assert cs.db_job_needed(["docs/decisions/0048.md", "web/src/a.tsx", f]), f
        assert cs.plan(SRC, [f])[0] == [], f                                                   # the fast tier cuts nothing either
    assert {"requirements_lock.txt", "pyproject.toml"} <= cs.DEPENDENCY_FILES
    assert not cs.DEPENDENCY_FILES & cs.SKIP_DB_FILES
