-- (utility, fiscal_year) names a row: the model, like the stored relation, is grouped by those two columns. Any row returned is a pair recorded more than once.
select utility, fiscal_year, count(*) as n
from {{ ref('input_coverage') }}
group by utility, fiscal_year
having count(*) > 1
