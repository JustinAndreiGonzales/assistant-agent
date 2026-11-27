"""PEP 8 enforcement."""

import subprocess
import sys

from src.harness.config import PROJECT_ROOT


def test_python_code_follows_pep8():
    """flake8, with the settings in .flake8, reports nothing."""
    result = subprocess.run(
        [sys.executable, "-m", "flake8", "src", "scripts", "tests", "evals"],
        cwd=PROJECT_ROOT, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
