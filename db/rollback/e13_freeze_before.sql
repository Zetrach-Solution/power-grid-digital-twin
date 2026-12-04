-- Reversal of the freeze of the Windows warehouse at T0 (to-do E13; db/e13_freeze.py): the state before it, as the warehouse had
-- it before T0, by hand. The way back is `DT_DB_SUPERUSER=1 python db/archive_warehouse.py freeze --undo`, which puts back what the
-- freeze comment recorded; this file is for when that program cannot run. It assumes the state before T0 was: no database-level
-- default_transaction_read_only, the role dbt_runner LOGIN (db/migrate_030 creates it so) and no comment on the database. Read
-- `python db/archive_warehouse.py freeze --check` first: the comment's `before=` JSON says what was there, and where it says
-- otherwise, write that instead of the lines below.
--
-- Not a migration (it lives in db/rollback/, which apply_migrations does not read). Run it as the superuser, connected to the
-- warehouse database (the statements name it by current_database(), so no name is written here), in one psql session:
--   docker exec -i <the warehouse's container> psql -U postgres -d <the warehouse database> -v ON_ERROR_STOP=1 < db/rollback/e13_freeze_before.sql
-- The transaction begins READ WRITE: while frozen, every new session's default is read-only, this one's included.

BEGIN READ WRITE;
DO $$
BEGIN
  EXECUTE format('ALTER DATABASE %I RESET default_transaction_read_only', current_database());
  EXECUTE format('COMMENT ON DATABASE %I IS NULL', current_database());
END
$$;
ALTER ROLE dbt_runner LOGIN;
COMMIT;
