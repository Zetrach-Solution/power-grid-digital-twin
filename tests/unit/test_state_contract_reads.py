"""The state contracts' reads of the estimation input and of the measured years: their shape, held in the runner's source.

C1, C2, C33 and C34 judge the estimation input, a view whose fiscal_year is a CASE (Kyushu's spill rows), so no filter on it prunes a partition and every read of it scans all
of flow_measured. They used to read it four times, C2 with count(DISTINCT) under merge joins that spilled 100+ GB; they now share one read in C1's section, one hash aggregate
over the view itself. C1's measured years come from a skip scan of the primary key, not from every row. The equality of old and new results was proved on the warehouse
(the pull request that made the change); these tests keep the source from drifting back, and run the read's builder without a database.
"""
import ast
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "governance"))
import contract_scope as cs  # noqa: E402

SRC = (REPO / "governance" / "check_contracts.py").read_text(encoding="utf-8")
SECTIONS = {cid: "\n".join(SRC.split("\n")[a - 1:b]) for cid, a, b in cs.sections(SRC)}
STATE = {cid: SECTIONS[cid] for cid in cs.STATE_CONTRACTS}
VIEW = "FROM public_data.flow_estimation_input"


def _builder():
    """The runner's _input_read, with the two strings it reads, executed alone: no database, no runner."""
    ns = {}
    for node in ast.parse(SRC).body:
        names = {t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)} | {getattr(node, "name", "")}
        if names & {"_KY_SPILL", "_KY", "_input_read"}:
            exec(compile(ast.Module([node], []), "check_contracts.py", "exec"), ns)
    return ns["_input_read"], ns["_KY"]


def test_no_state_contract_counts_distinct_values():
    for cid, text in STATE.items():
        code = "\n".join(line for line in text.split("\n") if not line.lstrip().startswith("#"))
        assert "count(DISTINCT" not in code, cid                                    # a sort per group, single-threaded: groups are counted instead


def test_c1_reads_the_view_once_for_four_contracts_and_copies_none_of_its_rules():
    assert SECTIONS["C1"].count("q(_input_read(") == 1
    read, _ky = _builder()
    sql = read(True, True)
    assert sql.count(VIEW) == 1                                                     # the view itself, read once
    for rule in ("flow_truth_year", "NOT EXISTS", "is_lt_truth"):                    # its exclusions stay in the view: a copy here would check the ledger against itself
        assert rule not in sql, rule
    assert "CROSS JOIN LATERAL (VALUES (1, i.equipment_id, NULL::timestamptz), (2, NULL, i.ts))" in sql      # each row once per device and once per hour, one hash
    # the view is named in the state sections only there and in C1's branch for a warehouse without the ledger (before migrate_028)
    assert sum(t.count(VIEW) for t in STATE.values()) == 2
    assert SECTIONS["C1"].count('q("SELECT count(*) FROM public_data.flow_estimation_input WHERE is_lt_truth")') == 1


def test_c1_measured_years_come_from_a_skip_scan_with_the_spill_rule_not_from_every_row():
    c1 = SECTIONS["C1"]
    assert "WITH RECURSIVE p AS" in c1 and "ORDER BY 1, 2 LIMIT 1" in c1
    assert "({_KY_SPILL}) IS NOT TRUE" in c1 and "SELECT 'KYUSHU', 2024 WHERE EXISTS (SELECT 1 FROM public_data.flow_measured WHERE {_KY_SPILL})" in c1
    assert "SELECT DISTINCT utility, {_KY} FROM public_data.flow_measured" not in c1
    _read, ky = _builder()
    assert ky.startswith("CASE WHEN utility = 'KYUSHU' AND source_file IN (") and ky.endswith(" THEN 2024 ELSE fiscal_year END")


def test_c2_takes_rows_devices_and_hours_from_the_one_read():
    c2 = SECTIONS["C2"]
    assert "q(" not in c2 and 't == "fill"' in c2 and "FY2024 fill rate" in c2
    sql = _builder()[0](False, False)
    for part in ("WHERE fiscal_year = 2024 GROUP BY 1", "sum(n) FILTER (WHERE per = 1) AS c", "count(equipment_id) FILTER (WHERE per = 1) AS eq",
                 "count(ts) FILTER (WHERE per = 2) AS h", "round(100.0 * c / (eq::bigint * h), 1)"):
        assert part in sql, part


def test_only_fy2024_rows_are_counted_under_their_hour_because_only_c2_reads_hours_and_only_for_fy2024():
    """The hours (`per` 2) of other years were grouped and never read. Each part of the read that is not C2's fill rate reads `per = 1`; the fill rate reads FY2024."""
    read, _ky = _builder()
    sql = read(True, True)
    assert "WHERE x.per = 1 OR i.fiscal_year = 2024" in sql.split(") AS x(per, equipment_id, ts)", 1)[1].split("GROUP BY 1, 2, 3, 4, 5)", 1)[0]
    outer = sql.split("GROUP BY 1, 2, 3, 4, 5)", 1)[1]
    parts = outer.split("UNION ALL")
    for part in parts:
        if "'fill'" in part:
            assert "WHERE fiscal_year = 2024" in part and part.count("per = 2") == 1
        else:
            assert "per = 2" not in part and "per = 1" in part, part


def test_c33_leak_is_members_in_the_read_that_are_measured_devices():
    c33 = SECTIONS["C33"]
    assert VIEW not in c33 and '_leak = str(_input_n["leak"])' in c33
    read, ky = _builder()
    sql = read(True, False)
    assert "SELECT 'leak'" in sql and f"AND {ky} = g.fiscal_year" in sql and "FROM public_data.flow_measured k WHERE k.utility = g.utility" in sql


def test_c34_reach_is_held_devices_in_the_read():
    c34 = SECTIONS["C34"]
    assert VIEW not in c34 and '_h_reach = str(_input_n["hold"])' in c34
    assert "JOIN public_data.flow_input_hold h USING (utility, fiscal_year, equipment_id)" in _builder()[0](False, True)


def test_the_read_names_only_the_tables_that_exist():
    read, _ky = _builder()
    bare = read(False, False)
    assert "flow_truth_membership" not in bare and "flow_input_hold" not in bare and "'member'" not in bare and "'hold'" not in bare
    assert "flow_truth_membership" in read(True, False) and "flow_input_hold" not in read(True, False)
    assert "flow_input_hold" in read(False, True) and "flow_truth_membership" not in read(False, True)


def test_a_cut_that_keeps_c2_c33_or_c34_keeps_the_read():
    deps = cs.dependencies(SRC, cs.sections(SRC))
    for cid in ("C2", "C33", "C34"):
        assert "C1" in deps[cid], cid
