#!/usr/bin/env bash
# The restore of the development database and of the warehouse of record on ESI (db/dev_database.py; RUNBOOK.md, "Development database
# on ESI" and "Warehouse of record on ESI"). db/dev_database.py copies this file into a new container's /docker-entrypoint-initdb.d, so the
# postgres image's entrypoint sources it at the first start, after the roles file and before check.sql, while its temporary server listens
# on the socket alone; a failure here stops the entrypoint, and the container exits instead of serving a partial copy.
#
# The database first, made here: the dump is of named schemas (pg_dump --schema each), and such a dump holds no DATABASE entry, so
# pg_restore --create would make nothing and restore into the database postgres (`schema "public" already exists`, a record restore,
# 2026-12-04). It is made from template0, so nothing of the image's own setup is in it, as the warehouse's was made (docker-compose.yml:
# owner postgres, the image's POSTGRES_USER here; UTF8; locale C). A dump of named schemas carries no database-level setting or comment
# either, so the E13 freeze's default_transaction_read_only and comment (db/e13_freeze.py) never arrive; check.sql fails the start if the
# database starts read-only all the same.
#
# Then everything into it, without --create, with restore.list: the dump's table of contents with its `SCHEMA - public` entry commented
# out (db/dev_database.py, restore_list). template0's public is there already, with its initial privileges, and public's comment and
# grants in the dump apply to it, as pg_dump wrote them: as changes from those initial privileges.
#
# Owners are kept (there is no --no-owner): the roles exist once the roles file has run, and the grants, the row-level security policies
# and the owners they bypass for are what the CI role's reads are tested against. --enable-row-security: the materialized views are
# refreshed by their owners, who do not bypass the row-level security policies (the register's, on substation_master); with pg_restore's
# default row_security=off such a refresh is an error, where the warehouse itself refreshes them with the policies applied (first run on
# ESI, 2026-12-03). The data loads run as the superuser, whom the policies do not apply to. The dump and the list are removed once read:
# they are in the container's own layer.
createdb --username "$POSTGRES_USER" --owner "$POSTGRES_USER" --template template0 --encoding UTF8 --locale C "$PGDT_DEV_DB_NAME"
pg_restore --username "$POSTGRES_USER" --dbname "$PGDT_DEV_DB_NAME" --use-list /var/lib/postgresql/restore.list --exit-on-error --enable-row-security --jobs "${PGDT_RESTORE_JOBS:-16}" /var/lib/postgresql/restore.dump
rm -f /var/lib/postgresql/restore.dump /var/lib/postgresql/restore.list
# The planner's statistics, before the checks and before the server answers: pg_restore writes none, and the first CI run on the
# development copy found 112 of 270 tables never analysed (2026-12-03). ANALYZE samples each table as the superuser and changes no data.
vacuumdb --username "$POSTGRES_USER" --dbname "$PGDT_DEV_DB_NAME" --analyze-only --jobs 8
