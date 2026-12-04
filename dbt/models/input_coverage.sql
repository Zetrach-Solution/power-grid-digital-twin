-- What the estimation input holds, one row per utility and fiscal year: rows, distinct devices, the first and last hour, the load time of the newest
-- row, and when these rows were computed. The defining query of the materialized view of db/migrate_054_input_coverage_stored.sql, unchanged (migrate_035
-- before it was the same query as a view, without the last column). These rows are the ones readers get: public_data.input_coverage is a view over this
-- relation (db/migrate_058_input_coverage_from_dbt.sql), so the names, the order and the expressions are what its readers and contract C15 read.
-- refreshed_at is now() inside the definition, so it is the time of the build that computed the rows: dbt creates or refreshes a materialized view
-- (schema.yml), and now() is evaluated again at each refresh, as in migrate_054. C15 compares it with the newest successful flow_measured batch.
-- It reads the estimating side's input view and nothing else: a device that has an answer key or is held out of the input is not in it, as in the
-- migration. Counts and times only: no measured value is read.
-- loaded_at is max(ingested_at) of the rows, the load time of the newest row, not a claim about the published file.
select utility,
       fiscal_year,
       count(*)                       as n_rows,
       count(distinct equipment_id)   as n_devices,
       min(ts)                        as min_ts,
       max(ts)                        as max_ts,
       max(ingested_at)               as loaded_at,
       now()                          as refreshed_at
from {{ source('public_data', 'flow_estimation_input') }}
group by utility, fiscal_year
