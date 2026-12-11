-- Contract C10: the hour of the estimate table is a timestamp with time zone. The column ts of lab_data.estimated_demand, the year-agnostic table
-- behind the declared view estimated_demand_fy2024 (migrate_008), has the type timestamptz. Read from the system catalogue, as
-- c10_estimate_table_is_partitioned_by_utility.sql reads it. Returns the column when the table or the column is missing, or its type is another.
with expected(schema_name, relation_name, column_name) as (
    values ('{{ source('lab_data', 'estimated_demand_fy2024').schema }}', 'estimated_demand', 'ts')
)
select e.schema_name, e.relation_name, e.column_name, format_type(a.atttypid, a.atttypmod) as data_type
from expected e
left join pg_catalog.pg_namespace n on n.nspname = e.schema_name
left join pg_catalog.pg_class c on c.relnamespace = n.oid and c.relname = e.relation_name
left join pg_catalog.pg_attribute a on a.attrelid = c.oid and a.attname = e.column_name and a.attnum > 0 and not a.attisdropped
where a.atttypid is distinct from 'timestamptz'::regtype::oid
