-- singular: a ratio of two relations' row counts (at least 90 percent); dbt_utils.equal_rowcount and fewer_rows_than compare counts without a ratio.
-- The headroom screen covers the stations (formerly contract C9): canonical.hosting_capacity has at least 90 percent as many rows as the station features have
-- stations of the blind product. A screen built on an older foundation lost stations without a word. Returns the two counts when it has fewer.
select hc.n_rows as hosting_capacity_rows, sf.n_rows as station_feature_rows
from (select count(*) as n_rows from {{ source('canonical_checks', 'hosting_capacity') }}) hc
cross join (select count(*) as n_rows from {{ ref('station_features') }} where product = 'v5_blind') sf
where hc.n_rows < 0.9 * sf.n_rows
