"""`python -m orchestration.agent_job <step>`: the agent job's steps (worker.py), as .github/workflows/agent_job.yml runs them. A package's
__main__ rather than a runnable worker.py: the entry-point ratchet of governance/lint_ratchet.py admits no new `__main__` guard, and the
workflow that starts this is declared in .github/workflows/agent_job.yml, as orchestration/runners is in conf/deploy/host_tasks.yaml."""
import sys

from orchestration.agent_job.worker import main

sys.exit(main())
