# The fresh-host check of a release bundle

The done-when check of [Zetrach-Solution/power-grid-dt-history#1649](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1649): a host that has only Docker, and no repository checkout and no host Python packages, serves a tagged release from its bundle and one env file, and the snapshot restores with equal row counts and checksums. This page is that check, step by step, on a new WSL distro on this machine under the `drill` identity (a VM does the same steps with its own package manager; see the end). The bundle is described in `release_bundle.md`; the stack's own settings are in the bundle's `stack/README.md`.

**Who does what.** The Operator gives the go for the bundle folder `D:/pgdt_release/<tag>`. Platform runs steps 1 to 6 and 8. Steps marked **sudo** need root inside the new distro, nothing else does, and nothing needs Windows administrator rights. Step 7 stays with the **project lead**: the administrator account and the first sign-in. The bundle is private and stays on this machine; the whole distro is removed at the end.

## Before anything: the drill identity and the ports

This check runs under the `drill` identity, `conf/gateway/env/drill.env`: the compose project `pgdt_drill`, its own volumes, its own `GATEWAY_PORT` and `KEYCLOAK_ADMIN_PORT` (read them from the file in the bundle on `D:`: `grep PORT /mnt/d/pgdt_release/<tag>/stack/env/drill.env` from inside the distro, or the same file under `~/bundle/<tag>/` after step 3). Never run it under `staging` or `members` on this machine. WSL2 distros share one network namespace and Docker Desktop's published ports are in it: `127.0.0.1:18443` (the live staging demo) is listening inside Ubuntu-24.04, and `members` would put a listener on loopback 8443 beside the LAN switch, which holds 8443 on the host's own address. The ports are part of the committed identity file and the secrets file may not override them, which is why the drill has an identity of its own.

- In the new distro, before `up`, list what listens: `ss -ltn`. Neither of the two drill ports may be in the list.
- If either is listening, **stop**. Do not stop or move anything that is live, and do not pick other ports in the secrets file (it will refuse them). Find out what holds the port and report it.
- Never run `wsl --shutdown`: it stops Docker Desktop's distro and every live stack with it. Use `wsl --terminate pgdt-fresh` for this distro only.

## 1. The distro (Windows, no administrator)

```bash
wsl --install -d Ubuntu-24.04 --name pgdt-fresh --no-launch
wsl -d pgdt-fresh -u root -- adduser --disabled-password --gecos "" pgdt
wsl -d pgdt-fresh -u root -- sh -c "echo '[user]' >> /etc/wsl.conf && echo 'default=pgdt' >> /etc/wsl.conf"
wsl --terminate pgdt-fresh
```

The first line downloads the Ubuntu image from Microsoft and stores the disk under WSL's default path. Check the distro is fresh: `wsl -d pgdt-fresh -- sh -c "command -v docker git; ls ~"` prints nothing for docker and git, and the home folder is empty. A `docker` that answers there is Docker Desktop's integration, which this distro must not have.

## 2. Docker and `python` (inside the distro, **sudo**)

```bash
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-v2 python-is-python3
sudo usermod -aG docker pgdt
sudo systemctl enable --now docker
```

Then `wsl --terminate pgdt-fresh` and open it again (the group takes effect). Check that `docker version` shows a Server, that `docker compose version` is 2.24 or later (the stack reads `COMPOSE_ENV_FILES`), and that `python --version` answers: the stack's scripts are plain Python 3 with the standard library only and call it as `python`. If compose is older, Docker's own apt repository is a further **sudo** step; say so in the record.

## 3. Copy the bundle in

```bash
mkdir -p ~/bundle && cp -r /mnt/d/pgdt_release/<tag> ~/bundle/<tag> && cd ~/bundle/<tag> && sh load.sh
```

`load.sh` runs `sha256sum -c MANIFEST.sha256` over every file, then `docker load` of each archive. Record the number of files it checks and the image names it loads. The bundle's `stack/` is the only copy of the stack files this host has.

## 4. One env file

Outside the bundle and outside its parent folder (the stack's checks treat two folders above `stack/` as the repository root), owner-only:

```bash
mkdir -m 700 ~/secrets && cp ~/bundle/<tag>/stack/env.template ~/secrets/drill.secrets.env && chmod 600 ~/secrets/drill.secrets.env
```

Fill every name `env.template` lists, with throwaway values for this check: passwords of letters and digits only, at least 16 long, all different (`openssl rand -hex 16` makes one). `PGDT_IMAGE_TAG` is the tag; `GATEWAY_HOST` is `localhost`, `GATEWAY_ORIGIN` is `https://localhost:<GATEWAY_PORT>`, `GATEWAY_TLS` is `internal`, `PGDT_ISSUER` is the origin plus `/auth/realms/pgdt`, `PGDT_JWKS_URL` is `http://keycloak:8080/auth/realms/pgdt/protocol/openid-connect/certs`, and the three DSNs follow the template's lines with the passwords just made. Do not copy a value from a live environment.

- Why `localhost` and not `127.0.0.1`: with `GATEWAY_TLS=internal` the proxy holds a certificate for a name, and an address sends no server name, so a client could not reach the origin.
- Why `PGDT_JWKS_URL`: on a loopback origin the API container cannot fetch the signing keys from the origin's own address, so unset it refuses every token; this address reaches Keycloak on the stack's network.

## 5. Up

```bash
cd ~/bundle/<tag>/stack && PGDT_ENV_DIR=~/secrets ./release_up.sh drill up
```

It checks the env files first (a refusal names the setting, never a value), creates the two volumes once, and runs `compose up -d --wait`. Expect `pub-restore` to run once and exit 0, then `api`, `caddy` and `keycloak` healthy. `docker compose -f compose.yaml ps -a` is the record.

## 6. The data check

`docker compose -f compose.yaml logs pub-restore` ends in `restored and verified` and shows the run id the bundle names (`RELEASE.txt`). That line means the restore compared, table by table, the row count and the md5 of the rows' md5s with the source's own answers in `snapshot/expected.tsv`, and also the privileges, the seal, and that no row of another run is there. For the record, read two counts from the database itself, as the superuser inside the stack, and compare them with the lines of `expected.tsv`:

```bash
docker compose -f compose.yaml exec pub-db psql -U postgres -d pgdt_pub -Atc "select count(*) from pub.station"
docker compose -f compose.yaml exec pub-db psql -U postgres -d pgdt_pub -Atc "select count(*) from pub.station_typical"
```

Each must equal the row count on the `pub.station` and `pub.station_typical` lines of the bundle's `snapshot/expected.tsv` (table, tab, row count, tab, md5). Nothing is restated here: the counts belong to the run the bundle holds.

## 7. The accounts (**project lead**)

The check through the origin needs an account that can sign in. From `~/bundle/<tag>/stack`, with `COMPOSE_ENV_FILES=env/drill.env,<the secrets file>` exported:

- The administrator and the service account: `python admin_setup.py --secret-file <a path outside the bundle> --admin-user <name>`. It asks for the password at a hidden prompt, twice. This is the project lead's step, as in the RUNBOOK's gateway administration.
- One internal account for the check: `KEYCLOAK_OPS_SECRET_FILE=<that secret file> ./invite.sh <address> internal <given> <family>`. It prints a one-time password once. The account must change it at its first sign-in, which `check_gateway.py` cannot do: the project lead signs in once in a browser at the origin (the proxy's own CA, so the browser warns) and sets a password.

Without this step the check below still shows its anonymous part (the API refuses a request without a token; the administration console and master realm are not reachable). Say that in the record.

## 8. The check through the origin

```bash
GATEWAY_CHECK_USER=<account> GATEWAY_CHECK_PASSWORD=<its password> python check_gateway.py https://localhost:<GATEWAY_PORT> --insecure --require-api
```

`--insecure` is there only because the proxy signs with its own CA, on the loopback. Expected: 0 failed, and `/api/v1/version` answers 200 through the origin with a real token. The password is read from the environment of this one command and never written down.

## Record and clean up

Post on [Zetrach-Solution/power-grid-dt-history#1649](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1649): the tag, the sha256 of the bundle's `MANIFEST.sha256` (the last line of the build log), the Ubuntu and Docker versions, the number of files `load.sh` checked, the `ps -a` table, the `restored and verified` line with the counts of step 6, and the output of step 8. Say which steps used sudo.

Then remove the throwaway: `docker compose -f compose.yaml down` (never `-v` on a stack that matters; here the distro goes next), then `wsl --unregister pgdt-fresh` after reading the name twice. That deletes the distro's disk and nothing else; never run it for `Ubuntu-24.04` or `docker-desktop`. The secrets and the bundle copy inside it go with it. The bundle on `D:` stays where the Operator put it.

## The alternative: a virtual machine

A Hyper-V VM has its own network, so no port of the host is shared and the identity could be any of the three. The steps are the same from step 2 on, with the VM's own package manager and its own copy of the bundle (a shared folder or `scp`). Setting one up means a download of an Ubuntu image and Hyper-V enabled on the host, which needs Windows administrator rights. Nothing of that is done for this check; it is written here only so a later check that must not use the shared namespace has a route.

## If a step fails

- `load.sh` stops on a checksum: the copy or the bundle is damaged. Load nothing, copy again, and compare the file's sha256 with `MANIFEST.sha256` on `D:`.
- `up` refuses: the message names the setting. Fix the env file, not the check.
- `pub-restore` exits non-zero: its output names the first difference, and it removes what it had created, so the database is empty again. Read `docker compose -f compose.yaml logs pub-restore` and report it.
- `api` is unhealthy: `docker compose -f compose.yaml logs api` (the API says why a token was refused, as a log line).
