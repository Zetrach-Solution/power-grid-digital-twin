#!/usr/bin/env bash
# The agent sandbox's postCreateCommand (devcontainer.json), run once as dev in /workspace when the container is created.
#
# The locked environment is already in the image at /opt/venv; this adds the project itself, editable and without its dependencies, as
# CLAUDE.md does. Then .venv in the checkout points at /opt/venv when the checkout has none, so CLAUDE.md's commands and
# governance/verify.py, which look for .venv, find the image's environment. That link is a symlink, which the `.venv/` line of .gitignore
# does not match, so it goes into the checkout's own info/exclude, which is never committed.
set -euo pipefail

cd /workspace
uv pip install -p /opt/venv/bin/python -e . --no-deps --no-build-isolation

if [ ! -e .venv ]; then
  ln -s /opt/venv .venv
  exclude="$(git rev-parse --git-path info/exclude)"
  mkdir -p "$(dirname "$exclude")"
  grep -qxF '/.venv' "$exclude" 2>/dev/null || echo '/.venv' >> "$exclude"
fi
