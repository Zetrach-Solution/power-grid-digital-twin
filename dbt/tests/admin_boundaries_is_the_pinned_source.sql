-- singular: a pin of the relation's content (its row count and an md5 over its rows); no generic test hashes a relation.
-- public_data.admin_boundaries is the source canonical.japan_land was built from. This test pins its content, so a change to it is noticed and a person decides
-- whether the polygon is still the polygon of that data. Encoding: md5 over the rows in city_code order of city_code and the md5 of the lowercase hexadecimal text of
-- ST_AsBinary(geom) (little-endian well-known binary); the same value is read on pgdt-db.
-- Returns a row when the table does not have 1,905 rows and that md5.
select count(*) as n_rows,
       md5(string_agg(city_code || '|' || md5(st_asbinary(geom)::text), ',' order by city_code, md5(st_asbinary(geom)::text))) as content_md5
from {{ source('public_data_inputs', 'admin_boundaries') }}
having count(*) <> 1905
    or md5(string_agg(city_code || '|' || md5(st_asbinary(geom)::text), ',' order by city_code, md5(st_asbinary(geom)::text))) <> '50f807314c5a7622651a9c0c361ed79e'
