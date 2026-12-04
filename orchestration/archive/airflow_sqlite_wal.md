# Airflow's SQLite lock: the timeout, applied by a restart (issue 756, step 1)

A change file with its steps. Nothing here is installed by the repository; the Operator restarts Airflow on the host.

## What changes

The lock timeout, in the repository, taking effect at the next start of Airflow. `orchestration/wsl/airflow_env.sh` puts `orchestration/airflow_conf` on `PYTHONPATH` and sets
two settings to the dicts in `orchestration/airflow_conf/pgdt_airflow_db.py`, each `{"timeout": 60}`:

- `AIRFLOW__DATABASE__SQL_ALCHEMY_CONNECT_ARGS=pgdt_airflow_db.CONNECT_ARGS`, for the sync engine (the dag-processor, the scheduler, the triggerer);
- `AIRFLOW__DATABASE__SQL_ALCHEMY_CONNECT_ARGS_ASYNC=pgdt_airflow_db.CONNECT_ARGS_ASYNC`, for the async engine the API server uses.

Python's `sqlite3` then waits up to 60 s for the database lock instead of 5 s. A value already set in the caller's environment wins.

It does not make SQLite multi-writer: a lock held longer than 60 s still fails. If the error recurs with the timeout in place, step 3 (PostgreSQL for the metadata) goes to the card.

## Finding: the database is already in WAL

The first version of this note also switched the metadata file to the write-ahead log with `PRAGMA journal_mode=WAL`. That step was a no-op: Airflow 3.3.1 sets
`PRAGMA journal_mode=WAL` on every SQLite connection it opens (`airflow/utils/orm_event_handlers.py:50`, in `set_sqlite_pragma`), and the Operator found the file already in WAL.
So the 2026-10-20 crash happened in WAL mode, and the timeout is the live fix. No step below touches the database file.

## When

At a restart of Airflow after the catch-up `pgdt_verify` has ended, and **never across 02:00 or 05:00 JST** (the scheduled runs). Airflow is stopped for a minute or two.

## Apply

1. `bash ~/pgdt/repo/orchestration/wsl/stop_airflow.sh`, then `status_airflow.sh` must print "Airflow is not running".
2. Update the Linux clone to the merged commit (`sync_clone.sh`, as the DAG's first task does).
3. Start Airflow with the approved start command (detached `start_airflow.sh`).

## Verify

- With `airflow_env.sh` sourced, `airflow config get-value database sql_alchemy_connect_args` prints `pgdt_airflow_db.CONNECT_ARGS` (the effective configuration, not the file), and
  `python -c "import pgdt_airflow_db as m; print(m.CONNECT_ARGS)"` prints `{'timeout': 60}`.
- The same two checks for the async engine: `airflow config get-value database sql_alchemy_connect_args_async` prints `pgdt_airflow_db.CONNECT_ARGS_ASYNC`, and
  `m.CONNECT_ARGS_ASYNC` prints `{'timeout': 60}`.
- `status_airflow.sh` reports the four components; the next `pgdt_verify` run goes green.

## Rollback

Revert the repository change (the lines in `airflow_env.sh` and the `airflow_conf` folder), sync the clone, and restart Airflow as above. The database file is never changed by this,
so there is nothing to restore; unsetting the variables has the same effect and the 5 s default returns.
