"""The failure taxonomy of a red required check (E40, PR cycle time item 10; RUNBOOK.md, "Agent jobs on ESI").

Each failed job of a red required run is put in one class before a revision is dispatched for it:

    infra   the runner was lost or cancelled, a timeout with no test output, a network or registry error, a database connection or role
            error, or a GitHub API error. Not the change's fault: the failed jobs are rerun once and no revision round is used.
    drift   the same job is red on main at the same base. Not the change's fault either; it goes to a revision as before, labelled.
    code    everything else.

`policy` is the fourth label: a review decision that routed to a person. It is named here so the four labels live in one place.

The patterns are in this module only. A pattern is checked against a real log tail in tests/unit/test_failure_class.py.
"""
from __future__ import annotations

import re

CLASSES = ("infra", "drift", "code")
LABEL_PREFIX = "cause/"
LABELS = tuple(f"{LABEL_PREFIX}{c}" for c in (*CLASSES, "policy"))

# Evidence that a test or the tool of the check really ran and failed: a timeout after this is the change's own (a hung test).
TEST_OUTPUT_RE = re.compile(r"(?m)^(?:FAILED |ERROR tests?/|=+ .*(?:failed|error).* =+$|.*\bAssertionError\b|.*\d+ failed\b|npm ERR! (?:Test|code ELIFECYCLE)"
                            r"|.*error TS\d+|.*\bFAIL\b\s+\S+\.(?:py|ts|tsx))")

# (name, pattern): the first match is the evidence line. Specific to what a runner, a registry, GitHub or the database print.
INFRA_PATTERNS = (
    ("runner lost", re.compile(r"(?i)the runner has received a shutdown signal|lost communication with the server|runner .* lost|"
                               r"the hosted runner .* encountered an error|the operation was canceled|the job was canceled")),
    ("network", re.compile(r"(?i)temporary failure in name resolution|connection reset by peer|connection timed out|read timed out|"
                           r"network is unreachable|\bETIMEDOUT\b|\bECONNRESET\b|\bEAI_AGAIN\b|\bEHOSTUNREACH\b|\bENETUNREACH\b|tls handshake timeout|"
                           r"remote end hung up unexpectedly|early eof")),
    ("registry", re.compile(r"(?i)(?:registry|pypi|files\.pythonhosted|npmjs).*(?:\b50[234]\b|timed? ?out|unreachable)|"
                            r"\b50[234]\b.*(?:registry|pypi|npmjs)|failed to fetch .* from the index|npm ERR! network|"
                            r"error: request failed after \d+ retries")),
    ("database connection", re.compile(r"(?i)too many connections for role|remaining connection slots are reserved|"
                                       r"connection to server .* failed|could not connect to server|the database system is (?:starting up|shutting down)|"
                                       r"password authentication failed for user|role \S+ does not exist|connection refused.*5432")),
    ("github api", re.compile(r"(?i)(?:HTTP|status) ?(?:50[0234]|429)\b.*(?:github|api\.github)|api rate limit exceeded|"
                              r"secondary rate limit|unicorn|github\.com.*\b50[234]\b|fatal: unable to access 'https://github\.com")),
)
TIMEOUT_RE = re.compile(r"(?i)\b(?:timed out|timeout)\b|exceeded the maximum execution time|has been cancelled because it exceeded")


def classify_log(conclusion, log_tail):
    """(class, evidence) for one failed job from its conclusion and the tail of its log: 'infra' with the matching line, or 'code' with
    the line that looks like the failure (the last non-empty one). Drift is decided by `classify`, which knows main."""
    text = str(log_tail or "")
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n") if ln.strip()]
    if conclusion == "cancelled":
        return "infra", "the job was cancelled"
    ran = TEST_OUTPUT_RE.search(text) is not None
    for name, pattern in INFRA_PATTERNS:
        for ln in lines:
            if pattern.search(ln):
                if ran and name in ("registry", "github api"):
                    continue       # test output ahead of a stray mention: the change's own failure
                return "infra", f"{name}: {ln[:200]}"
    if conclusion == "timed_out" and not ran:
        return "infra", "timed out with no test output"
    for ln in lines:
        if TIMEOUT_RE.search(ln) and not ran:
            return "infra", f"timeout with no test output: {ln[:200]}"
    return "code", (lines[-1][:200] if lines else "(empty log)")


def classify(job, conclusion, log_tail, red_on_main=frozenset()):
    """(class, evidence) of one failed job. `red_on_main` is the set of (workflow, job name) red on main at the same base."""
    cls, evidence = classify_log(conclusion, log_tail)
    if cls == "code" and (job.get("workflow"), job.get("job")) in red_on_main:
        return "drift", f"also red on main: {job.get('workflow')} / {job.get('job')}"
    return cls, evidence


def overall(classes):
    """The class a pull request's red checks have together, and whether a rerun answers it: infra only when every failed job is infra."""
    classes = [c for c in classes if c]
    if not classes:
        return None
    if all(c == "infra" for c in classes):
        return "infra"
    for c in ("code", "drift", "infra"):
        if c in classes:
            return c
    return None


def label_for(cls):
    return f"{LABEL_PREFIX}{cls}"
