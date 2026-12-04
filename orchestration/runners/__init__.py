"""The runner pool on the ESI server (RUNBOOK.md, "Runner pool on ESI"): scaler.py starts one ephemeral GitHub Actions runner container for each
queued job labelled with the pool's label, and `python -m orchestration.runners` runs it (__main__.py)."""
