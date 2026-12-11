-- singular: a pin of the relation's content (its row count and an md5 over its rows); no generic test hashes a relation.
-- The crosswalk from the feed-in-tariff sheet's municipality name to the city (1,742 rows; rule 1: 822, rule 2: 916, rule 9: 4) has no generator anywhere (IWA-94): it is a pinned
-- input, not a transform, so a person decides if it changes. The pin is its row count and an md5 over its rows, joined as fit_name|pref_name|city_name|rule with ';', in the order of
-- those four columns. Returns a row when the view does not have exactly that.
select count(*) as row_count,
       md5(string_agg(concat_ws('|', fit_name, pref_name, city_name, rule::text), ';' order by fit_name, pref_name, city_name, rule)) as content_md5
from {{ source('canonical_fit_views', 'v_fit_city_xwalk') }}
having count(*) <> 1742
    or md5(string_agg(concat_ws('|', fit_name, pref_name, city_name, rule::text), ';' order by fit_name, pref_name, city_name, rule)) <> '5826381cc1efcd93ea6639416ccc92a8'
