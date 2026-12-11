"""import-linter's contracts of pyproject.toml (`[tool.importlinter]`, code_structure_rules, decision 0059) are kept.

The unit job runs this on every pull request that changes pyproject.toml or a module of the package import-linter reads (governance/contract_scope.py,
`tests_scope`, selects it by the name `lint-imports` below). The tool's own report is the failure message; its logic is its own to test.
"""

import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]


def test_import_contracts_kept():
    lint_imports = pathlib.Path(sys.executable).parent / ("lint-imports.exe" if sys.platform == "win32" else "lint-imports")
    run = subprocess.run([str(lint_imports), "--no-cache", "--no-logo"], cwd=REPO, capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stdout + run.stderr
