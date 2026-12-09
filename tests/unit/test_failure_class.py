"""The failure taxonomy of red checks (orchestration/agent_job/failure_class.py), on log tails of the kind this repository's jobs print."""
import pytest

from orchestration.agent_job import failure_class as fc

DB_LIMIT = """2026-12-07T03:11:02.1Z tests/contracts/test_c05.py::test_x ERROR
2026-12-07T03:11:02.2Z psycopg.OperationalError: connection failed: FATAL:  too many connections for role "pgdt_ci_ro"
"""
RUNNER_LOST = "2026-12-07T03:11:02Z ##[error]The runner has received a shutdown signal. This can happen when the runner service is stopped.\n"
NETWORK = "ERROR: Could not install packages\nWARNING: Retrying: Temporary failure in name resolution\nconnection reset by peer\n"
REGISTRY = "npm ERR! network request to https://registry.npmjs.org/vite failed, reason: connect ETIMEDOUT 104.16.0.1:443\n"
UPLOAD_UNREACHABLE = "##[error]Failed to CreateArtifact: Unable to make request: EHOSTUNREACH\n"
GITHUB_API = "fatal: unable to access 'https://github.com/Zetrach-Solution/power-grid-digital-twin.git/': The requested URL returned error: 503\n"
TIMEOUT_QUIET = "Collecting packages\nBuilding wheels\nThe job running on runner esi-3 has exceeded the maximum execution time of 30 minutes.\n"
TEST_FAILURE = "FAILED tests/unit/test_x.py::test_a - AssertionError: assert 1 == 2\n=========== 1 failed, 40 passed in 3.2s ===========\n"
HANG_AFTER_TESTS = "FAILED tests/unit/test_x.py::test_a - AssertionError\n1 failed\nThe job running on runner has exceeded the maximum execution time\n"


@pytest.mark.parametrize("conclusion, log", [("failure", DB_LIMIT), ("failure", RUNNER_LOST), ("failure", NETWORK), ("failure", REGISTRY),
                                             ("failure", UPLOAD_UNREACHABLE),
                                             ("failure", GITHUB_API), ("timed_out", ""), ("failure", TIMEOUT_QUIET), ("cancelled", "")])
def test_infrastructure_failures(conclusion, log):
    cls, evidence = fc.classify_log(conclusion, log)
    assert cls == "infra" and evidence


def test_database_role_limit_names_the_line():
    assert "too many connections for role" in fc.classify_log("failure", DB_LIMIT)[1]


@pytest.mark.parametrize("conclusion, log", [("failure", TEST_FAILURE), ("timed_out", HANG_AFTER_TESTS), ("failure", HANG_AFTER_TESTS)])
def test_code_failures(conclusion, log):
    cls, evidence = fc.classify_log(conclusion, log)
    assert cls == "code" and evidence


def test_drift_is_a_code_looking_failure_also_red_on_main():
    job = {"workflow": "gates.yml", "job": "unit"}
    assert fc.classify(job, "failure", TEST_FAILURE, {("gates.yml", "unit")})[0] == "drift"
    assert fc.classify(job, "failure", TEST_FAILURE, {("gates.yml", "other")})[0] == "code"
    assert fc.classify(job, "failure", RUNNER_LOST, {("gates.yml", "unit")})[0] == "infra"


def test_overall_is_infra_only_when_every_job_is():
    assert fc.overall(["infra", "infra"]) == "infra"
    assert fc.overall(["infra", "code"]) == "code"
    assert fc.overall(["drift", "infra"]) == "drift"
    assert fc.overall([]) is None


def test_labels():
    assert fc.LABELS == ("cause/infra", "cause/drift", "cause/code", "cause/policy")
