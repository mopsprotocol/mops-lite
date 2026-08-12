import subprocess
import sys
from pathlib import Path

from examples.golden_path import run_golden_path


def test_executable_golden_path(tmp_path):
    run_golden_path(tmp_path / "golden-path.jsonl")


def test_golden_path_rejects_optimized_mode():
    example = Path(__file__).parents[1] / "examples" / "golden_path.py"
    result = subprocess.run(
        [sys.executable, "-O", str(example)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "Golden Path verification requires assertions" in result.stderr
