-- singular: a conservation sum per city over two relations with a 1 kW tolerance; no generic test sums across relations.
-- The point of spreading a city's total over its cells is that nothing is gained or lost: each city's cells add up to its total, to within the rounding of the cells to 0.01 kW
-- (the builder's own acceptance check allows 1 kW). Any row returned is a city whose cells differ from its total by more than 1 kW.
select p.city_key, p.res_kw, sum(m.pv_res_kw) as allocated_kw
from {{ ref('pv_mesh_1km') }} m
join {{ ref('fit_pv_city_solar') }} p on p.city_key = m.city_key
group by p.city_key, p.res_kw
having abs(sum(m.pv_res_kw) - p.res_kw) > 1.0
