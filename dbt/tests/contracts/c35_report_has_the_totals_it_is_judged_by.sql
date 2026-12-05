-- Contract C35 (governance/check_contracts.py), its report rows: grid.pv_rollup_report holds the four totals C35 reads (its _rep and _missing),
-- each exactly once and with both sides. C35 sets the split and the roll-up false when a total is missing, and stops when one is null; here either
-- returns the item, and so does a total held twice, which C35 would read as whichever row came first. PENDING until migrate_031 (macros/contract_gates.sql).
{% call pgdt_pending_until('031', pgdt_migrate_031_relations()) %}
with wanted(item) as (
    values ('uncovered_cells'), ('mesh_1km_total'), ('no_registry_child'), ('raw_area_border_loss')
),
found as (
    select item, count(*) as n_rows, count(*) filter (where pv_res_kw is null or pv_com_kw is null) as n_null
    from {{ source('grid', 'pv_rollup_report') }}
    group by item
)
select w.item, coalesce(f.n_rows, 0) as n_rows, coalesce(f.n_null, 0) as n_null
from wanted w
left join found f on f.item = w.item
where coalesce(f.n_rows, 0) <> 1 or f.n_null > 0
{% endcall %}
