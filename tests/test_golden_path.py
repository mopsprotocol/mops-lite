from examples.golden_path import run_golden_path


def test_executable_golden_path(tmp_path):
    run_golden_path(tmp_path / "golden-path.jsonl")
