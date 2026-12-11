-- singular: a self-test of the strangler_compare macro over inline rows; it reads no relation, so a generic test has no model to attach to.
-- Proves the strangler comparison still bites (a checker that quietly narrows is worse than one that fails). Pure SQL over inline rows, no table is read.
-- Left and right differ in: key 1 by 1e-13 relative in the tolerated column (equal within 1e-12), key 2 by 1e-9 relative (must be flagged), key 3 in the exact
-- column (must be flagged), key 4 only on the left (must be flagged), and key 5 by a null against a value (must be flagged), key 6 only on the right (must be flagged), and key 7 a null on both sides (must not be reported). A row is returned for every
-- expectation that does not hold, so zero rows means the tolerance neither hides a 1e-9 change nor reports a 1e-13 one.
with flagged as (
    select distinct k
    from ({{ strangler_compare(
        "select * from (values (1, 'a', 1.0::double precision), (2, 'a', 2.0::double precision), (3, 'a', 3.0::double precision), (4, 'a', 4.0::double precision), (5, 'a', null::double precision), (7, 'a', null::double precision)) v(k, e, a)",
        "select * from (values (1, 'a', 1.0::double precision * (1 + 1e-13)), (2, 'a', 2.0::double precision * (1 + 1e-9)), (3, 'b', 3.0::double precision), (5, 'a', 5.0::double precision), (6, 'a', 6.0::double precision), (7, 'a', null::double precision)) v(k, e, a)",
        ['k', 'e', 'a'], ['k'], ['a']) }}) d
)
select expected.k, expected.should_be_flagged
from (values (1, false), (2, true), (3, true), (4, true), (5, true), (6, true), (7, false)) as expected(k, should_be_flagged)
left join flagged f on f.k = expected.k
where (f.k is not null) <> expected.should_be_flagged
