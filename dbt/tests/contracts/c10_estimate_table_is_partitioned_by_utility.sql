-- Contract C10: the estimate table does not depend on the fiscal year. lab_data.estimated_demand, the year-agnostic table behind the declared view
-- estimated_demand_fy2024 (migrate_008), is a partitioned table (relkind 'p') whose partition key names utility. Read from the system catalogue,
-- which needs no grant on the table: dbt's role reads only five relations of lab_data and the table is not one of them, so its schema is the
-- declared view's and its name is written here. Returns the table when it is missing, is not partitioned, or its key does not name utility.
with expected(schema_name, relation_name) as (
    values ('{{ source('lab_data', 'estimated_demand_fy2024').schema }}', 'estimated_demand')
)
select e.schema_name, e.relation_name, c.relkind, case when c.relkind = 'p' then pg_get_partkeydef(c.oid) end as partition_key
from expected e
left join pg_catalog.pg_namespace n on n.nspname = e.schema_name
left join pg_catalog.pg_class c on c.relnamespace = n.oid and c.relname = e.relation_name
where c.relkind is distinct from 'p'
   or coalesce(strpos(pg_get_partkeydef(c.oid), 'utility'), 0) = 0
