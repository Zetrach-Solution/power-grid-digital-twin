"""The rollbacks of migrations 058 to 071 refuse every server but the warehouse of record, and the record is the one dbt pins.

When the record moves, `pinned_system_identifier` in dbt/dbt_project.yml and these twelve guards change together (E15, #527).
"""
import pathlib

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
PINNED = str(yaml.safe_load((REPO / "dbt" / "dbt_project.yml").read_text(encoding="utf-8"))["vars"]["pinned_system_identifier"])
ROLLBACKS = [
    "058_input_coverage_before.sql",
    "059_substation_mesh_before.sql",
    "061_dbt_prod_schema_before.sql",
    "062_input_coverage_from_dbt_prod_before.sql",
    "063_station_features_from_dbt_prod_before.sql",
    "064_substation_mesh_from_dbt_prod_before.sql",
    "066_pv_mesh_from_dbt_prod_before.sql",
    "067_pv_grid_from_dbt_prod_before.sql",
    "068_hold_chubu_backbone_lines_before.sql",
    "069_grid_crosswalk_weight_from_dbt_prod_before.sql",
    "070_substation_pv_from_dbt_prod_before.sql",
    "071_source_catalog_from_dbt_prod_before.sql",
]


@pytest.mark.parametrize("name", ROLLBACKS)
def test_the_rollback_guard_names_the_identifier_dbt_pins(name):
    text = (REPO / "db" / "rollback" / name).read_text(encoding="utf-8")
    assert f"IS DISTINCT FROM '{PINNED}'" in text and text.count(PINNED) == 2     # the test, and the message


def test_the_pin_is_a_system_identifier_and_the_list_is_every_guarded_rollback():
    assert PINNED.isdigit() and len(PINNED) >= 19
    guarded = sorted(p.name for p in (REPO / "db" / "rollback").glob("0[56789]*_before.sql") if "pg_control_system()" in p.read_text(encoding="utf-8"))
    assert sorted(ROLLBACKS) == [n for n in guarded if n[:3] >= "058"]
