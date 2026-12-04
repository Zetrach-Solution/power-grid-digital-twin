-- The guard of the development database's dump (db/dev_database.py; RUNBOOK.md, "Development database on ESI"). It runs on the Windows
-- host before pg_dump, read through dt/db on the warehouse's server, and is never copied into the development database. pg_dump takes only
-- the schemas and extensions of db/dev_database.py's allowlists; this finds what those lists alone would not stop. Each row is one reason
-- to refuse the dump, as `<kind>|<what>`: no row, and the dump goes ahead; a query that fails refuses it too. Only objects outside
-- proprietary are named, never one of its own. db/dev_database.py binds {allowed}, {withheld} and {extensions}, each a comma-separated
-- literal, with psycopg.sql; a brace in this file is such a placeholder and nothing else.
WITH withheld AS (
    -- the schemas that never leave: proprietary, and the others db/dev_database.py withholds. An object that leaves and reads one of
    -- them would carry its rows out (proprietary) or fail the restore on ESI (the others), so both refuse the dump here
    SELECT oid FROM pg_namespace WHERE nspname = ANY (string_to_array({withheld}, ','))
), problems AS (
    -- a view, a materialized view or a rule outside the withheld schemas that reads a relation in one of them
    SELECT DISTINCT 'derived' AS kind,
           format('%I.%I, a %s that leaves, reads a relation in the withheld schema %I', vs.nspname, v.relname,
                  CASE v.relkind WHEN 'v' THEN 'view' WHEN 'm' THEN 'materialized view' ELSE 'rule' END,
                  (SELECT nspname FROM pg_namespace WHERE oid = t.relnamespace)) AS what
    FROM pg_depend d
    JOIN pg_rewrite r ON d.classid = 'pg_rewrite'::regclass AND d.objid = r.oid
    JOIN pg_class v ON v.oid = r.ev_class
    JOIN pg_namespace vs ON vs.oid = v.relnamespace
    JOIN pg_class t ON d.refclassid = 'pg_class'::regclass AND d.refobjid = t.oid
    WHERE t.relnamespace IN (SELECT oid FROM withheld) AND v.relnamespace NOT IN (SELECT oid FROM withheld)
    UNION ALL
    -- a foreign key outside the withheld schemas that references a table in one of them
    SELECT 'foreign key', format('%I on %s references a table in a withheld schema', c.conname, c.conrelid::regclass)
    FROM pg_constraint c JOIN pg_class t ON t.oid = c.confrelid
    WHERE c.contype = 'f' AND t.relnamespace IN (SELECT oid FROM withheld) AND c.connamespace NOT IN (SELECT oid FROM withheld)
    UNION ALL
    -- a function outside proprietary whose body or settings name it (an extension's own functions are the extension's code)
    SELECT 'function', format('%s names proprietary in its body or its settings', p.oid::regprocedure)
    FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname <> 'proprietary' AND n.nspname <> 'information_schema' AND n.nspname NOT LIKE 'pg\_%'
      AND (p.prosrc ILIKE '%proprietary%' OR coalesce(array_to_string(p.proconfig, ','), '') ILIKE '%proprietary%')
      AND NOT EXISTS (SELECT 1 FROM pg_depend e WHERE e.classid = 'pg_proc'::regclass AND e.objid = p.oid AND e.deptype = 'e')
    UNION ALL
    -- a table the data catalog marks proprietary outside the schema proprietary
    SELECT 'catalog', format('metadata.table_catalog marks %I.%I proprietary', c.schema_name, c.table_name)
    FROM metadata.table_catalog c
    WHERE c.sensitivity = 'proprietary' AND c.schema_name IS DISTINCT FROM 'proprietary'
    UNION ALL
    -- a schema that is neither allowed nor withheld: it is decided by a reviewed change, never dropped or sent unseen
    SELECT 'schema', format('the schema %I is not in the allowlist', n.nspname)
    FROM pg_namespace n
    WHERE n.nspname NOT LIKE 'pg\_%' AND n.nspname <> 'information_schema'
      AND n.nspname <> ALL (string_to_array({withheld}, ','))
      AND n.nspname <> ALL (string_to_array({allowed}, ','))
    UNION ALL
    -- an extension that is not allowed, or that lives in a withheld schema
    SELECT 'extension', format('the extension %I is not in the allowlist or lives in a withheld schema', e.extname)
    FROM pg_extension e
    WHERE e.extname <> 'plpgsql'
      AND (e.extname <> ALL (string_to_array({extensions}, ',')) OR e.extnamespace IN (SELECT oid FROM withheld))
)
SELECT kind || '|' || what FROM problems ORDER BY 1;
