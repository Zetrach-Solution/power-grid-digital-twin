"""migrate_032 creates empty feature tables whose rows carry their provenance; it feeds nothing.

Reads the migration's text (no database) and holds it to what the Lead ruled for grid step 2: feature tables only,
no engine input changes, the native-resolution and derivation labels on every derived row and enforced by the
database, and the catalog rows (usage reference, never estimation_input) it writes.
"""
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[2]
SQL = (REPO / "db" / "migrate_032_grid_features.sql").read_text(encoding="utf-8")
CONTRACTS = (REPO / "governance" / "check_contracts.py").read_text(encoding="utf-8")
FEATURE_TABLES = ["feature_dwelling_500m", "feature_landuse_500m", "feature_census_500m", "feature_climate_500m"]


def _code(sql):
    sql = re.sub(r"--[^\n]*", "", sql)
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def test_it_creates_five_tables_in_grid_and_writes_only_there_and_in_the_catalog():
    code = _code(SQL)
    created = re.findall(r"CREATE TABLE\s+([a-z_\.0-9]+)", code, re.I)
    assert sorted(created) == sorted(f"grid.{t}" for t in FEATURE_TABLES + ["feature_report"])
    writes = re.findall(r"(?:INSERT INTO|UPDATE(?!\s+SET\b)|DELETE FROM|TRUNCATE|ALTER TABLE|DROP TABLE)\s+([a-z_\.0-9]+)", code, re.I)
    assert set(writes) <= {"metadata.table_catalog"}, set(writes)        # the catalog rows, nothing the engine reads


def test_every_feature_table_has_both_labels_not_null_and_a_pairing_check():
    code = _code(SQL)
    for t in FEATURE_TABLES:
        block = re.search(rf"CREATE TABLE grid\.{t} \((.*?)\n\);", code, re.S).group(1)
        assert re.search(r"native_resolution\s+text\s+NOT NULL", block), t
        assert re.search(r"derivation\s+text\s+NOT NULL", block), t
        assert "CHECK (native_resolution IN" in SQL and "derivation IN ('nested_sum', 'nested_mean', 'equal_split', 'replicated', 'undefined_zero_weight')" in SQL
        assert re.search(r"CONSTRAINT feature_\w+_labels CHECK", block), t
    # the pairing rule: nested means 500 m or finer, split or copied means 1 km
    assert SQL.count("derivation IN ('equal_split', 'replicated') AND native_resolution = '1km'") == 4


def test_the_tables_are_keyed_to_the_registry_and_read_only_for_the_agent_roles():
    code = _code(SQL)
    assert code.count("REFERENCES grid.cell_500m (mesh_code)") == 4
    assert "REVOKE ALL ON" in code and "FROM PUBLIC" in code
    assert re.findall(r"GRANT\s+([A-Z, ]+?)\s+ON", code) == ["SELECT"]


def test_it_needs_026_and_028_and_says_so():
    assert "needs migrate_026" in SQL and "needs migrate_028" in SQL


def test_catalog_rows_are_reference_public_and_the_doubling_is_stated():
    assert "'estimation_input'" not in SQL                                 # never without a decision
    rows = re.findall(r"\('(?:grid|public_data)', '[a-z_0-9]+',.*?'migrate_032', 'public', 'platform', '(\w+)'\)", SQL, re.S)
    assert rows == ["reference"] * 6
    assert "COUNTS ARE EXACTLY DOUBLED" in SQL and "shares (building / n100) only" in SQL


def test_c36s_dbt_tests_are_pending_until_applied_and_until_loaded_and_state_the_bound():
    gate = (REPO / "dbt" / "macros" / "contract_gates.sql").read_text(encoding="utf-8")
    assert "{% macro pgdt_migrate_032_relations() -%}" in gate and "where item = 'loaded' having count(*) = 1" in gate
    assert "C36" not in CONTRACTS                  # C36 is dbt tests only (dbt/tests/contracts/c36_*.sql)
    undefined = (REPO / "dbt" / "tests" / "contracts" / "c36_no_undefined_weighted_mean.sql").read_text(encoding="utf-8")
    assert "0 as bound" in undefined and "n_undefined > bound" in undefined
