-- singular: a conservation sum per cell over two relations with a tolerance of 1e-9 relative; no generic test sums across relations.
-- Each cell's capacity is split among the utility areas that overlap it, in proportion to the overlap, so nothing is gained or lost: over all areas a
-- cell's parts add up to the cell's capacity (pv_capacity_cell, residential plus commercial). Any row returned is a cell of the crosswalk whose parts differ
-- from its capacity by more than 1e-9 relative, or 1e-9 kW where the capacity is zero.
select w.mesh_code, c.pv_res_kw + c.pv_com_kw as cell_kw, sum(w.cap_kw) as parts_kw
from {{ ref('pv_cell_weight') }} w
join {{ ref('pv_capacity_cell') }} c using (mesh_code)
group by w.mesh_code, c.pv_res_kw, c.pv_com_kw
having abs(sum(w.cap_kw) - (c.pv_res_kw + c.pv_com_kw)) > 1e-9 * greatest(abs(c.pv_res_kw + c.pv_com_kw), 1)
