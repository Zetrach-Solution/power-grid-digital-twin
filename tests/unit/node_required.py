"""One rule for the tests that run a piece of page JavaScript under node: with no node on the machine they skip, except in CI, where a missing node is a failure.

The unit job runs in the ESI runner pool's image, which carries Node.js (.devcontainer/Dockerfile), so a green run proves these tests ran. (A skip is silent: `pytest -q` does not name it.)"""
import os
import shutil

import pytest


def require_node():
    node = shutil.which("node")
    if node:
        return node
    if os.environ.get("CI"):
        pytest.fail("node is not installed, and CI must run the page-JavaScript tests, not skip them")
    pytest.skip("node is not installed")
