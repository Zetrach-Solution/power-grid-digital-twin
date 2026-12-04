{# The strangler comparison. No strangler proof is left: each one compared a model with the hand-built table it replaced, and the last of those tables,
   canonical.substation_pv, became a view over its model with migrate_070. What stays is the comparison its self-test renders
   (tests/strangler_tolerance_selftest.sql), the home of the tolerance the swap migrations (migrate_063, 067 and 069) wrote out in their own SQL. #}

{# The comparison of two relations given as SQL text: every row on which they differ, `side` naming the relation the row is in and the
   other lacks or differs from. `columns` are all the compared columns, `keys` the columns that name a row, joined on. `approx` are the columns
   compared to a relative tolerance; every other column that is not a key is compared exactly (is distinct from).

   THE TOLERANCE, 1e-12 relative (the Lead's decision of 2026-11-19, a reversible choice of this file): a column in `approx` is a double
   precision aggregate (a sum or an avg) over rows that arrive in no fixed order, so two builds of the same rows can differ in the last digits.
   Measured: 2.8e-13 on an avg of 8,760 hours, 6.0e-15 on the roll-up's sums. Two values are equal when |a - b| <= 1e-12 * max(|a|, |b|); a
   null equals only a null. The tolerance covers floating-point aggregates and nothing else: a tie in which hour is the maximum, a count, a
   key or a text column is exact. tests/strangler_tolerance_selftest.sql proves the comparison still bites: a 1e-9 relative change fails. #}
{% macro strangler_compare(left, right, columns, keys, approx) %}
{%- set tol = '1e-12' -%}
{%- set on = [] -%}
{%- for k in keys -%}{%- set _ = on.append('a.' ~ k ~ ' = b.' ~ k) -%}{%- endfor -%}
{%- set differs = [] -%}
{%- for c in columns if c not in keys -%}
  {%- if c in approx -%}
    {%- set _ = differs.append('((a.' ~ c ~ ' is null) <> (b.' ~ c ~ ' is null) or abs(a.' ~ c ~ '::double precision - b.' ~ c ~ '::double precision) > ' ~ tol ~ ' * greatest(abs(a.' ~ c ~ '::double precision), abs(b.' ~ c ~ '::double precision)))') -%}
  {%- else -%}
    {%- set _ = differs.append('(a.' ~ c ~ ' is distinct from b.' ~ c ~ ')') -%}
  {%- endif -%}
{%- endfor -%}
{%- set acols = [] -%}
{%- for c in columns -%}{%- set _ = acols.append('a.' ~ c) -%}{%- endfor %}
(select 'dbt' as side, {{ acols | join(', ') }}
 from ({{ left }}) a left join ({{ right }}) b on {{ on | join(' and ') }}
 where b.{{ keys[0] }} is null or {{ differs | join(' or ') }})
union all
(select 'hand' as side, {{ acols | join(', ') }}
 from ({{ right }}) a left join ({{ left }}) b on {{ on | join(' and ') }}
 where b.{{ keys[0] }} is null or {{ differs | join(' or ') }})
{% endmacro %}
