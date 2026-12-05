{#- PENDING for the data tests that take over a contract (tests/contracts/, E29). A contract of governance/check_contracts.py passes as PENDING
    while the migration that builds what it reads is not applied, and bites from then on. A dbt test of the same predicate must do the same, or it
    fails on every database the migration has not reached yet (a fresh copy, a rehearsal) where the contract passes.

    The contract asks metadata.schema_migrations; a dbt test cannot, because dbt_runner (the dev and prod targets) has no grant on metadata, and a read
    outside source() is a read the firewall check and the lineage do not see. So the gate asks the catalogue instead, through dbt's own
    adapter.get_relation, which needs no grant on the table: are the relations the migration created there?
      * every one is there: the test runs (the body of the call block);
      * none is there: the migration is not applied, so the test returns no row and passes, and the log says PENDING;
      * some are there and others are not: a broken half state, not a pending one. The test returns one row per missing relation, so it fails and
        names each, as the contract fails when its migration is recorded and a relation it reads is gone.
    When dbt parses (execute is false) the body is rendered as it is, so every source() it names is in the test's depends_on, and the firewall check
    and `--select source:...` see it.

    Use:  {% call pgdt_pending_until('031', pgdt_migrate_031_relations()) %} select ... {% endcall %} -#}
{% macro pgdt_pending_until(migration, relations) -%}
  {%- if not execute -%}
    {{ caller() }}
  {%- else -%}
    {%- set missing = [] -%}
    {%- for r in relations -%}
      {%- if adapter.get_relation(database=r.database, schema=r.schema, identifier=r.identifier) is none -%}
        {%- do missing.append(r.schema ~ '.' ~ r.identifier) -%}
      {%- endif -%}
    {%- endfor -%}
    {%- if missing | length == relations | length -%}
      {{ log("PENDING: migrate_" ~ migration ~ " is not applied (none of " ~ (missing | join(', ')) ~ " exists); " ~ model.name ~ " bites from the window", info=True) }}
select 'migrate_{{ migration }} is not applied: PENDING' as pending where false
    {%- elif missing -%}
      {%- for m in missing %}
select 'migrate_{{ migration }} built this relation and it is gone: {{ m }}' as missing_relation{{ " union all" if not loop.last }}
      {%- endfor -%}
    {%- else -%}
    {{ caller() }}
    {%- endif -%}
  {%- endif -%}
{%- endmacro %}

{#- The four relations migrate_031 created on the 500 m grid (IWA-154, decision 0019 phase 1), views over the prod target's models since migrate_067.
    Contract C35's tests (tests/contracts/c35_*.sql) read them, and canonical.substation_pv, which is older than migrate_031 and is not part of the gate. -#}
{% macro pgdt_migrate_031_relations() -%}
  {{ return([source('grid', 'pv_capacity_cell'), source('grid', 'substation_pv_area_weighted'),
             source('grid', 'pv_rollup_report'), source('grid', 'pv_rollup_movement')]) }}
{%- endmacro %}
