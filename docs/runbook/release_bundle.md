# The release bundle

A release is one folder that runs on any Docker host with nothing but Docker: the three images built from a tag, the files of the serving stack, the data of one sealed run and the basemap
tiles, with a checksum for every file ([Zetrach-Solution/power-grid-dt-history#1649](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1649)). It is built on the machine that holds the publication database, in one step, and it stays on hosts the project controls.

## Build one

1. The tag exists and the sealed run is the one the Lead named on [Zetrach-Solution/power-grid-dt-history#1649](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1649). The basemap file is the one the live origins ask for (the Control Plane names it).
2. By hand, from a checkout of the tag on the main checkout's host, by the Operator or the project lead (the release workflow was retired 2026-11-24: it needed Docker on a runner, and no pull request may reach a runner with Docker):
   `python conf/deploy/build_bundle.py --tag TAG --run-id RUN --basemap FILE --basemap-sha256 HEX`
   The basemap file's sha256 is optional but the build refuses any other file when given.
   Add `--from-record` to build no image: the bundle then takes the images `.github/workflows/build_images.yml` built when the tag's commit merged, read from that commit's
   record (`conf/deploy/image_digests.py`, the host folder `PGDT_IMAGE_RECORDS` names), found by digest and tagged TAG; a tag that already names another image is refused,
   and a commit with no record stops the bundle. RELEASE.txt names the run that built them. Building here is the fallback until the first bundle made with `--from-record` (decision 0051; the retire condition in `build_bundle.py`).
3. It builds `pgdt-api`, `pgdt-web` and `pgdt-pubdb` tagged TAG, saves them and the digest-pinned images of the compose file (`docker save`), copies the files of `conf/gateway/` as committed, takes
   the snapshot (`db/pub/make_snapshot.py`, read-only on `pgdt_pub`), and runs the restore drill: the pub image just built, a throwaway container with no network, the snapshot just made. The bundle
   is written only if the drill ends in "restored and verified". A build that fails removes what it wrote.
4. The result is `D:/pgdt_release/TAG/` (outside the repository; the Operator owns that folder). The last lines of the log give the sha256 of `MANIFEST.sha256`: record it where the release is recorded.

What it does not do: push, upload, log in to a registry, read a secret, or write to any database. The glyph files of the web build are made once, with network, into `D:/pgdt_release/_cache/glyphs`
by `conf/gateway/prepare_glyphs.sh`; every file is checked against `web/scripts/glyphs.manifest.json` by the web build.

## Use one

On the target host: `sh load.sh` (checks `MANIFEST.sha256`, loads the archives), then the stack's own steps in `stack/README.md`. The restore of the data is a service of the compose file
(`pub-restore`), not a step of this page.

## What the bundle holds and does not

It holds the members' content, `pub_internal` included, so it is private: do not publish it, and move it off this machine only on the project lead's go. It holds no password, no key and nothing
from the NDA data (`proprietary`, `lab_data`, `validation` are never touched). It is not encrypted at rest; that is the chosen policy for a private bundle on controlled hosts. A copy that travels
somewhere else is encrypted for the trip, with `MANIFEST.sha256` kept beside it.

## If it fails

- "is not a tag" or "the checkout is ...": the workflow checks out the tag; by hand, `git checkout TAG` first. A tracked file that differs from the tag stops it.
- "exists": a bundle is never overwritten. Move the old one, or build a new tag.
- The drill failed: the output names the first difference. Nothing was written. Fix the cause (the snapshot's own README is `db/pub/make_snapshot.py`) and run again.
- Never `docker compose down -v` on a host that holds a stack.
