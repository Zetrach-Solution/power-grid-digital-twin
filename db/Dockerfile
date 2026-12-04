FROM postgis/postgis:16-3.4@sha256:44126d872ac91993766c341e369c539e8196614321765d36a6f1bab0419a5fa5

# h3-pg (https://github.com/postgis/h3-pg): the official PGDG binary package, same
# GitHub org as PostGIS itself (decision 0019 §1, phase 1 — the grid registry's H3
# index, IWA-154). postgis/postgis's base image already has apt.postgresql.org
# configured, since that is how it installs postgis itself — this is a plain apt
# install of a pinned version, not a from-source compile.
#
# Pinned by exact version, not a floating `apt-get install postgresql-16-h3`: this
# repository pins GitHub Actions by sha and treats requirements_lock.txt as the only
# dependency truth (CLAUDE.md) — an unpinned image would contradict both. A rebuild
# of this file, today or in five years, must produce the same image or fail loudly,
# never silently install a different h3.
#
# Rehearsed twice on a throwaway container and volume, never pgdt-db or
# the frozen baseline: once with a floating `apt-get install postgresql-16-h3` to
# prove the approach, and again built from these exact pinned strings (built
# 2026-09-24, resulting image sha256:b131c4b5f5e881e4e81067d69bfc9fd0319c09c4187b36c2607908fbf540f4f6)
# to prove the pins themselves resolve and work, not only the idea of pinning them.
# Both rehearsals confirmed: data survives recreating the container on this image
# against the same volume; CREATE EXTENSION h3 and h3_postgis both succeed
# (h3_postgis pulls in postgis_raster via CASCADE — named here so it is not
# discovered later in pg_extension); rolling the container back to the plain
# postgis/postgis:16-3.4 image, same volume, boots fine and every ordinary query
# still works — but SELECT * (or naming an h3index column directly) on a table
# that has one fails outright, since Postgres needs that type's now-missing I/O
# functions to format the row at all, not merely to interpret the h3 column.
#
# REQUIREMENT for whoever writes the grid registry and its readers (grid.* does
# not exist yet, and nothing reads it yet): every reader must name its columns
# explicitly, never SELECT * — including governance/role_probes.py's own write-
# grant probes, which use `SELECT *` today and will need a column-named form for
# any grid.* table (tracked on IWA-154, not yet done).
#
# Built by: docker build --no-cache -t pgdt-postgis-h3:16-3.4-h3.4.2.2 -f db/Dockerfile db/
# docker-compose.yml's db service names this tag explicitly, not
# postgis/postgis:16-3.4 directly — an unbuilt image makes `docker compose up`
# refuse to start rather than silently bring the database up without h3.
#
# The digest above (sha256:b131c4b5...) is REHEARSAL EVIDENCE — proof of exactly
# what was built and tested — not something docker-compose.yml resolves against.
# A locally built image is not bit-reproducible (the base's own packages can
# differ build to build even with these pinned version strings), so compose
# correctly names the tag, never that digest; pinning compose to it would be
# wrong the day this image is built fresh on another host. No image is
# pre-placed for an apply session either, for the same reason: the window
# builds from source as its own first step, and an image sitting on a host
# that nobody can prove came from this file is its own trap.
#
# apt.postgresql.org dropped bullseye-pgdg when Debian 11 left support: a build with no cache
# returned 404 on 2026-10-06 (the earlier 'it builds' was a cached layer), and the base image's
# pgdg.list still names it. PGDG keeps every version it ever published on
# apt-archive.postgresql.org, so the exact pins below resolve there. The source keeps its
# signed-by keyring: apt still verifies the archive's Release signature against it.
RUN sed -i 's#http://apt.postgresql.org/pub/repos/apt/#http://apt-archive.postgresql.org/pub/repos/apt/#' /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
       libh3-1=4.5.0-1.pgdg11+1 \
       postgresql-16-h3=4.2.2-1.pgdg110+1 \
    && rm -rf /var/lib/apt/lists/*
