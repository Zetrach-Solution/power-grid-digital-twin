"""migrate_028 (decision 0020, IWA-W1): what can be checked without a database.

The database side is proved on a full-size throwaway copy (the write-window rehearsal); these tests hold
what the file itself must keep true: it can be rehearsed in a rolled-back transaction, the usage it
declares is the firewall's list, the views keep their columns, and the rollback file really is the
previous definition.
"""
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "governance"))
import firewall_scope as fw  # noqa: E402
import migration_engine_reads as mer  # noqa: E402

MIG = REPO / "db" / "migrate_028_usage_and_truth_membership.sql"
ROLLBACK = REPO / "db" / "rollback" / "028_views_before.sql"
SQL = MIG.read_text(encoding="utf-8")


def _catalog_usage():
    """(schema.table -> usage) as the migration declares it: the INSERT's VALUES and the UPDATE's."""
    use = {}
    ins = SQL[SQL.index("INSERT INTO metadata.table_catalog"):SQL.index("-- rows that already existed")]
    for m in re.finditer(r"\('(\w+)',\s*'(\w+)',\s*'[^']*',\s*'(?:public|lab|proprietary)',\s*'(\w+)'\)", ins):
        use[f"{m.group(1)}.{m.group(2)}"] = m.group(3)
    upd = SQL[SQL.index("-- rows that already existed"):SQL.index("-- 4. the two views")]
    for m in re.finditer(r"\('(\w+)',\s*'(\w+)',\s*'(\w+)'\)", upd):
        use[f"{m.group(1)}.{m.group(2)}"] = m.group(3)
    return use


def test_it_can_be_rehearsed_in_a_rolled_back_transaction():
    assert mer.refusals(SQL) == []


def _declared():
    return {t for t, u in _catalog_usage().items() if u in ("evaluation_only", "source")}


def _tagged_for_a_later_migration():
    """FORBIDDEN names whose catalog row or table arrives with a migration after 028 (the same tags C31 reads). They are
    derived from the tag tables, never listed here, and read with getattr so this test also runs where the tags do not exist."""
    later = set()
    for tags in (getattr(fw, "PENDING_MIGRATION", {}), getattr(fw, "PENDING_CATALOG", {})):
        later |= {t for t, version in tags.items() if version > "028"}
    return later


def _usage_matches_the_firewall(declared):
    """The comparison the next two tests share: what 028 declares is the firewall's list minus the names a later migration owns."""
    return declared == set(fw.FORBIDDEN) - _tagged_for_a_later_migration()


def test_the_usage_it_declares_is_exactly_the_firewalls_list():
    declared, later = _declared(), _tagged_for_a_later_migration()
    assert later <= set(fw.FORBIDDEN)
    # guard (a): what is left out is exactly the tagged set: not empty while tags exist, and not larger than the tags
    assert set(fw.FORBIDDEN) - declared == later, (sorted(set(fw.FORBIDDEN) - declared - later), sorted(later - (set(fw.FORBIDDEN) - declared)))
    assert _usage_matches_the_firewall(declared), (sorted(declared - set(fw.FORBIDDEN)), sorted(set(fw.FORBIDDEN) - declared - later))


def test_the_comparison_still_bites_when_an_untagged_entry_goes_missing():
    declared, later = _declared(), _tagged_for_a_later_migration()
    untagged = sorted(set(fw.FORBIDDEN) - later)
    assert untagged, "every FORBIDDEN entry is tagged: the comparison would check nothing"
    assert not _usage_matches_the_firewall(declared - {untagged[0]})            # one untagged entry dropped: must fail
    assert not _usage_matches_the_firewall(declared | {"public_data.invented"})  # one extra name: must fail
    if later:
        assert not _usage_matches_the_firewall(declared | {sorted(later)[0]})    # a tagged name declared by 028 too early: must fail


def test_every_usage_is_one_the_check_constraint_allows():
    allowed = set(re.search(r"usage IN \(([^)]*)\)", SQL).group(1).replace("'", "").replace(" ", "").split(","))
    assert set(_catalog_usage().values()) <= allowed


def test_the_flow_base_table_is_a_source_and_the_input_view_an_estimation_input():
    use = _catalog_usage()
    assert use["public_data.flow_measured"] == "source" and "public_data.flow_measured" in fw.FORBIDDEN
    assert use["public_data.flow_estimation_input"] == "estimation_input"
    assert use["validation.flow_truth_membership"] == "evaluation_only"
    assert "validation.flow_truth_membership" in fw.FORBIDDEN and "validation.flow_truth_rule" in fw.FORBIDDEN


def _view_columns(sql, view):
    body = sql[sql.index(f"CREATE OR REPLACE VIEW {view} AS"):]
    sel = body[body.index("SELECT") : body.index("FROM")]
    return [c.strip().split(" AS ")[-1].split(".")[-1] for c in re.split(r",\s*(?![^()]*\))", sel[len("SELECT"):]) if c.strip()]


def _old_columns(sql, view):
    body = sql[sql.index(f"CREATE OR REPLACE VIEW {view} AS"):]
    body = body[:body.index("WHERE")]
    flat = re.sub(r"CASE.*?END AS (\w+)", r"\1", body, flags=re.S)       # the two CASE columns
    flat = flat[flat.index("SELECT") + len("SELECT"):flat.index("FROM public_data.flow_measured")]
    return [c.strip() for c in flat.split(",") if c.strip()]


def test_the_views_keep_their_columns_so_no_reader_changes():
    rb = ROLLBACK.read_text(encoding="utf-8")
    for view in ("validation.flow_lt_truth", "public_data.flow_estimation_input"):
        old = _old_columns(rb, view)
        assert len(old) == 18 and old[-1] == "is_lt_truth", (view, old)
        new = _view_columns(SQL, view)
        assert new == old, (view, new, old)


def test_the_views_read_the_membership_and_no_longer_the_flag():
    for view in ("validation.flow_lt_truth", "public_data.flow_estimation_input"):
        body = SQL[SQL.index(f"CREATE OR REPLACE VIEW {view} AS"):]
        body = body[:body.index(";")]
        assert "validation.flow_truth_membership" in body
        assert not re.search(r"\bis_lt_truth\b(?!\s*$)", body.replace("AS is_lt_truth", "")), view


def test_the_rollback_restores_the_flag_reading_definitions_and_is_not_a_migration():
    rb = ROLLBACK.read_text(encoding="utf-8")
    assert "WHERE is_lt_truth;" in rb and "WHERE NOT is_lt_truth;" in rb
    assert not re.match(r"migrate_\d+", ROLLBACK.name)          # apply_migrations reads db/migrate_*.sql only
    assert ROLLBACK.parent.name == "rollback"


def test_nothing_is_switched_before_the_membership_has_been_proved_equal_to_the_flag():
    assert SQL.index("does not reproduce the flag") < SQL.index("CREATE OR REPLACE VIEW validation.flow_lt_truth")


def test_the_new_tables_are_revoked_from_public_and_follow_decision_0003():
    assert "REVOKE ALL ON validation.flow_truth_rule, validation.flow_truth_membership FROM PUBLIC;" in SQL
    assert "FROM pgdt_estimation" not in SQL      # decision 0003: the role reads all of validation (check_role_grants)
