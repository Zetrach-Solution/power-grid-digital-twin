ARG BASE=pgdt-postgis-h3:16-3.4-h3.4.2.2
FROM ${BASE}

# pgBackRest (https://pgbackrest.org, MIT licence) inside the warehouse's Postgres container: WAL archiving, point-in-time
# recovery and the tool's own retention (decision 0062, to-do E13t). A layer on the image db/Dockerfile builds, so db/Dockerfile and the
# tag of pgdt_pub and pgdt_airflow_db do not change.
#
# Build (after the base exists; BASE defaults to the 16 image, which db/dev_database.py's PITR_IMAGE names):
#   docker build --no-cache -t pgdt-postgis-h3:16-3.4-h3.4.2.2-pgbackrest2.59.1 -f db/pgbackrest/Dockerfile db/pgbackrest/
#   docker build --no-cache --build-arg BASE=pgdt-postgis-h3:18-3.7-h3.4.2.3 -t pgdt-postgis-h3:18-3.7-h3.4.2.3-pgbackrest<v> \
#     -f db/pgbackrest/Dockerfile db/pgbackrest/                      # the 18 variant (#786), <v> the trixie pin below
#
# Pinned versions, one per Debian release of the base, so the build argument chooses a base and never a version:
#   bullseye (16): pgbackrest 2.59.1-1.pgdg11+1, from http://apt-archive.postgresql.org/pub/repos/apt/ (the PGDG archive; the same source
#                  rewrite as db/Dockerfile's pg16 stage, for the same reason: apt.postgresql.org dropped bullseye-pgdg);
#   trixie (18):   unpinned, from the live apt.postgresql.org: its PGDG trixie version has not been read yet; the first build's log names
#                  it (dpkg-query below), and the commit after that build pins it here and in the 18 tag.
# A bullseye pin that does not resolve, or a base of another release, fails the build loudly; it never installs another version. A new pin
# is a change to this file and to its tag, and the 16 tag is named in db/dev_database.py (PITR_IMAGE).
#
# The three directories are made here, owned by postgres, mode 0750. An empty named volume takes the ownership of the directory it is
# first mounted on, which is what makes the repository volume work under rootless Docker without a chown at run time.
#
# The configuration holds no secret: the repository's cipher key reaches pgbackrest through the container's environment, by name.
RUN . /etc/os-release \
    && case "$VERSION_CODENAME" in \
         bullseye) pin=2.59.1-1.pgdg11+1 \
                   && sed -i 's#http://apt.postgresql.org/pub/repos/apt/#http://apt-archive.postgresql.org/pub/repos/apt/#' /etc/apt/sources.list.d/pgdg.list ;; \
         trixie) pin= ;; \
         *) echo "no pgBackRest pin for Debian $VERSION_CODENAME" >&2; exit 1 ;; \
       esac \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
       "pgbackrest${pin:+=$pin}" \
    && dpkg-query -W pgbackrest \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -o postgres -g postgres -m 0750 /var/lib/pgbackrest /var/log/pgbackrest /var/spool/pgbackrest

# The mode is set here, not taken from the checkout: on ESI the accounts' umask is 0007, so a checkout's file is 0660 and the postgres
# user could not read a root-owned copy (pgBackRest error 041, rehearsal of 2026-12-10). The file holds no secret. The folder is made
# first: COPY --chmod would give a folder it creates the file's mode (0644, not searchable).
RUN install -d -m 0755 /etc/pgbackrest
COPY --chmod=0644 pgbackrest.conf /etc/pgbackrest/pgbackrest.conf
