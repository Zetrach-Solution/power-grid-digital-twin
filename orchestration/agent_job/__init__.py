"""The agent job (to-do row E20; RUNBOOK.md, "Agent jobs on ESI"): Claude Code, headless, in one ephemeral container of the runner pool on ESI,
for an issue a trusted account labels `agent:work`, ending in a pull request through the normal gates. worker.py holds the decisions; the workflow
.github/workflows/agent_job.yml runs them as `python -m orchestration.agent_job <step>` (__main__.py)."""
