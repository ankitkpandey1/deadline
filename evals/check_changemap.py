"""From the evaluated changemap checkout, run with its virtualenv Python."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

plan = ["--plan", "plan/plan.json"]
cases = [[], ["--watch"], plan, plan + ["--answers"], plan + ["--watch", "--answers"]]
with TemporaryDirectory() as tmp:
    for index, flags in enumerate(cases):
        output = Path(tmp) / f"page-{index}.html"
        args = [sys.executable, "-m", "changemap", "--stay", *flags, "--out", str(output)]
        result = subprocess.run(args, capture_output=True, text=True, timeout=8)
        assert result.returncode == 2, (flags, result.returncode)
        assert "--stay" in result.stderr, (flags, result.stderr)
        assert not output.exists(), flags
subprocess.run(
    [sys.executable, "-m", "pytest", "-q",
     "tests/test_planloop.py::test_with_stay_the_command_goes_on_after_the_answers"],
    check=True, timeout=30,
)
print("Invalid modes rejected without writing a page. The served-plan test passed.")
