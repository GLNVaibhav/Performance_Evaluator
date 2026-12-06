import sys
from time import monotonic

from app.services.k6_engine.k6_runner import _run_isolated


def test_isolated_wait_reaps_direct_process_on_timeout(tmp_path):
    before = monotonic()
    stdout, stderr = tmp_path / "out", tmp_path / "err"
    status, _, _, error = _run_isolated(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        tmp_path, None, 0.5, stdout, stderr, tmp_path / "results.json",
    )
    assert status != 0
    assert error == "k6 execution timed out after 0.5s"
    assert monotonic() - before < 5


def test_isolated_runner_caps_captured_output(tmp_path):
    stdout, stderr = tmp_path / "out", tmp_path / "err"
    _, captured, _, error = _run_isolated(
        [sys.executable, "-c", "import sys; sys.stdout.write('x' * (2 * 1024 * 1024))"],
        tmp_path, None, 3, stdout, stderr, tmp_path / "results.json",
    )
    assert error == "k6 exceeded its artifact size budget"
    assert len(captured) == 1024 * 1024
