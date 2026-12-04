"""Docker hygiene of a user-space host account (RUNBOOK.md, "A user-space host (no sudo)"): prune.py trims the account's rootless Docker stores, the
build cache, dangling images and named images that nothing keeps, and `python -m orchestration.docker_hygiene` runs it (__main__.py), as the user unit
pgdt-docker-hygiene.service of conf/deploy/host_tasks.yaml does daily."""
