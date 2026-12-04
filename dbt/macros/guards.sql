{#- Refusals that run before any model. A dbt run is a database writer, so it proves its target first.

    The frozen baseline (Paper A) and the frozen Windows warehouse (to-do E13) must never be written. A name
    match is not enough: both have the same database name as the warehouse of record, and differ in their
    port (55432 and 5432) and in the server they are. So the guard asks for the positive, not the absence of "frozen":
      1. the host is local;
      2. the port is the warehouse of record's (var pinned_port, 15432), so 5432 and 55432 are refused and so
         is anything unexpected;
      3. the server's own identity (pg_control_system().system_identifier, unique per initdb) equals the
         pinned value of pgdt-db, the warehouse of record (var pinned_system_identifier). A server that cannot
         say who it is, or says another name, is refused: unknown means refuse;
      4. the target is one of profiles.yml's two, and its schema is the one var target_schemas pins for it: dev writes dbt_dev, prod
         writes dbt_prod, and no model lands anywhere else;
      5. the prod target runs only inside the Airflow DAG pgdt_dbt (var prod_dag_id, read from AIRFLOW_CTX_DAG_ID, which Airflow sets
         for each of its tasks). It is a fence against a manual `--target prod` by mistake, not against someone who sets the variable:
         the role and the schema ownership are the database's line (dbt/README.md).
    The pins are in dbt_project.yml (not secrets). A deliberate change of server edits them in a pull
    request. The role dbt connects as logs in only on pgdt-db (dbt/README.md), the first line. -#}

{% macro pgdt_assert_safe_target() %}
  {% if target.host not in ('127.0.0.1', 'localhost', '::1') %}
    {{ exceptions.raise_compiler_error("refusing to run: host '" ~ target.host ~ "' is not local (127.0.0.1 only)") }}
  {% endif %}
  {% if (target.port | string) != (var('pinned_port') | string) %}
    {{ exceptions.raise_compiler_error("refusing to run: port " ~ target.port ~ " is not the warehouse of record's (" ~ var('pinned_port') ~ ")") }}
  {% endif %}
  {% set schemas = var('target_schemas') %}
  {% if target.name not in schemas %}
    {{ exceptions.raise_compiler_error("refusing to run: target '" ~ target.name ~ "' is not one of " ~ (schemas | list | join(', '))) }}
  {% endif %}
  {% if target.schema != schemas[target.name] %}
    {{ exceptions.raise_compiler_error("refusing to run: target schema is '" ~ target.schema ~ "', the target " ~ target.name ~ " writes only " ~ schemas[target.name]) }}
  {% endif %}
  {% if target.name == 'prod' and env_var('AIRFLOW_CTX_DAG_ID', '') != var('prod_dag_id') %}
    {{ exceptions.raise_compiler_error("refusing to run: the prod target runs only in the Airflow DAG " ~ var('prod_dag_id') ~ "; a manual run uses the default target, dev") }}
  {% endif %}
  {% if execute %}
    {% set who = run_query("select system_identifier::text from pg_control_system()") %}
    {% set got = who.columns[0].values()[0] if (who is not none and who.rows | length == 1) else none %}
    {% if got is none %}
      {{ exceptions.raise_compiler_error("refusing to run: the server did not say who it is (pg_control_system()); unknown means refuse") }}
    {% elif got != (var('pinned_system_identifier') | string) %}
      {{ exceptions.raise_compiler_error("refusing to run: the server's system_identifier " ~ got ~ " is not the warehouse of record's pinned value") }}
    {% endif %}
  {% endif %}
{% endmacro %}

{#- Schema naming by target, dbt's own hook for it: a model lands in its target's schema (var target_schemas: dev to dbt_dev, prod to
    dbt_prod) and nowhere else, so no custom schema can send a model to canonical. A test's default custom schema (dbt_test__audit,
    used only if failures are stored) is folded into the target's schema too, so even stored failures never leave it. -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
  {%- set schemas = var('target_schemas') -%}
  {%- if custom_schema_name is not none and node.resource_type != 'test' -%}
    {{ exceptions.raise_compiler_error("custom schema '" ~ custom_schema_name ~ "' on " ~ node.name ~ ": a model writes only its target's schema") }}
  {%- endif -%}
  {%- if target.name not in schemas -%}
    {{ exceptions.raise_compiler_error("target '" ~ target.name ~ "' has no schema in var target_schemas") }}
  {%- endif -%}
  {{ schemas[target.name] }}
{%- endmacro %}
