# 0072. A change is recorded as a changelog fragment, and the release assembles the entry with towncrier

- Date: 2026-12-11
- Decided by: project lead (buy before build, name the industry pattern; issue #772)
- Status: accepted
- Amends: 0026 §5, who writes a changelog entry and when; the entry's fields are unchanged

## Context

Decision 0026 point 5 has the delivering role write a release's changelog entry in the release's last pull request. In practice
every pull request added its own line under `## [Unreleased]` of `docs/changelog/<product>.md`, and the issue specs asked for it.
Parallel pull requests insert at the same place, so the second to merge conflicts: three did on 2026-12-11, and each sent an agent
job back for a rebase. Each `data-platform-*` and `grid-*` entry also carries contract C42's fixed sentence while C42 is PENDING,
typed by hand each time.

## Decision

1. A pull request that changes `data-platform` or `grid` records its change as a changelog fragment, a file of its own:
   `changelog.d/<product>/<issue>.<type>.md`, where the type is a Keep a Changelog section (`added`, `changed`, `deprecated`,
   `removed`, `fixed`, `security`). It does not edit `docs/changelog/<product>.md`.
2. The release's last pull request assembles the fragments into the entry with towncrier
   (`towncrier build --config changelog.d/<product>/towncrier.toml --version X.Y.Z --yes`), which writes the entry under the
   heading `## [<product>-X.Y.Z] - <date>` and removes the fragments, and then writes the entry's summary in place of the
   placeholder line. The fields of 0026 point 5 (version and date, what changed, baseline, scope, numbers, pull requests) are
   unchanged.
3. C42's fixed sentence comes from the template `changelog.d/release_entry.md.j2`, never typed. It leaves the template in the
   pull request that ends C42's PENDING state.
4. A fragment is the recommended record, not a gate: no check requires one, and `towncrier check` is a command anyone may run.
5. The `estimate` changelog keeps its `[Unreleased]` section until its "Run ids" table has another home (slice 2 of #772).

## Mainstream equivalent

Changelog fragments assembled at release time: towncrier in the Python ecosystem (pip, pytest, attrs and Twisted use it),
Changesets for JavaScript packages, and GitLab's changelog entries. towncrier is used: it writes Markdown into the existing file
at a marker, takes the heading format and a Jinja template from its configuration, and takes one configuration per product.
release-please (Conventional Commits, no place for the entry's fields), GitHub's generated release notes (they do not write
the file `conf/deploy/promote.py` reads) and scriv (the same pattern, fewer users) are not.

## Consequences

- No two pull requests write the same changelog file, so they cannot conflict on it.
- A release gains one build step, `towncrier build`, in its last pull request.
- towncrier joins `requirements_lock.txt`, pinned with hashes like every other package, and runs as `.venv/bin/towncrier`.
- The issue-as-spec skill and the spec template ask for a fragment, not an `[Unreleased]` entry (the Lead's side).

## Evidence

- Issue #772: three changelog conflicts between parallel pull requests on 2026-12-11.
- `conf/deploy/promote.py` `changelog_has_entry`, which the heading towncrier writes satisfies (`tests/unit/test_changelog_fragments.py`).
