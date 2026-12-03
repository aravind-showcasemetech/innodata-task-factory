"""Checks a candidate task before and after packaging.

1. derive_test_lists: in the task image, the feature tests must all fail at the base commit and
   all pass with the solution, and no existing test may break. Gives fail_to_pass/pass_to_pass.
2. harbor_check: the official matrix. `harbor run -a nop` must score 0.0 and `-a oracle` 1.0.
"""

import json
import logging
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from .env import passing, run_tests

log = logging.getLogger(__name__)


class TaskRejected(Exception):
    """The candidate does not meet a validation rule; the message says which."""


@dataclass
class TestLists:
    fail_to_pass: list[str]
    pass_to_pass: list[str]
    evidence: dict = field(default_factory=dict)


def derive_test_lists(
    image: str, patch: str, feature_file: str, feature_source: str,
    base_passing: set[str],
) -> TestLists:
    """base_passing: existing tests that pass at the base commit (from two clean runs)."""
    feature = (feature_file, feature_source)
    prefix = f"tests/{feature_file}::"

    base_out, base_tail = run_tests(image, feature_test=feature)
    patched_out, patched_tail = run_tests(image, patch=patch, feature_test=feature)
    if "<patch>" in patched_out:
        raise TaskRejected(f"solution patch does not apply: {patched_tail}")

    feature_ids = sorted(t for t in patched_out if t.startswith(prefix))
    if not feature_ids:
        raise TaskRejected(f"no feature tests were collected from {feature_file}:\n{patched_tail}")
    not_passing = [t for t in feature_ids if patched_out[t] != "passed"]
    if not_passing:
        raise TaskRejected(
            f"{len(not_passing)} feature tests do not pass with the solution: {not_passing[:5]}\n"
            f"{patched_tail}"
        )
    already_passing = sorted(t for t in feature_ids if base_out.get(t) == "passed")
    if already_passing:
        raise TaskRejected(
            f"{len(already_passing)} feature tests already pass without the solution "
            f"(they do not test the new behaviour): {already_passing[:5]}"
        )
    broken = sorted(t for t in base_passing if patched_out.get(t) != "passed")
    if broken:
        raise TaskRejected(
            f"the solution breaks {len(broken)} existing tests: {broken[:5]}\n{patched_tail}"
        )
    p2p = sorted(base_passing)
    return TestLists(
        fail_to_pass=feature_ids,
        pass_to_pass=p2p,
        evidence={
            "base": {"feature_failing": len(feature_ids), "existing_passing": len(p2p)},
            "with_solution": {"feature_passing": len(feature_ids), "existing_passing": len(p2p)},
        },
    )


def stable_base_passing(image: str, runs: int = 2) -> set[str]:
    """Existing tests that pass at the base commit in every one of `runs` clean runs."""
    result: set[str] | None = None
    for _ in range(runs):
        outcomes, tail = run_tests(image)
        ok = passing(outcomes)
        result = ok if result is None else result & ok
    if not result:
        raise RuntimeError(f"no test passes at the base commit:\n{tail}")
    return result


def harbor_bin() -> str:
    found = os.environ.get("HARBOR_BIN") or shutil.which("harbor")
    if not found:
        raise SystemExit("Harbor CLI not found: pip install 'harbor==0.25.*' (or set HARBOR_BIN).")
    return found


def harbor_run(task_dir: Path, agent: str, out_dir: Path, timeout: int = 1800) -> dict:
    """Run one Harbor trial with the given agent (nop or oracle). Returns reward and paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    before = set(out_dir.iterdir())
    cmd = [harbor_bin(), "run", "-p", str(task_dir), "-a", agent, "-k", "1",
           "-o", str(out_dir), "--no-delete", "-y"]
    started = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    elapsed = round(time.monotonic() - started, 1)
    new_dirs = sorted(set(out_dir.iterdir()) - before)
    reward = None
    reward_files = [p for d in new_dirs for p in d.rglob("verifier/reward.txt")]
    if reward_files:
        try:
            reward = float(reward_files[0].read_text(encoding="utf-8").strip())
        except ValueError:
            reward = None
    grading = [p for d in new_dirs for p in d.rglob("verifier/grading.json")]
    return {
        "agent": agent,
        "command": " ".join(cmd),
        "exit_code": proc.returncode,
        "reward": reward,
        "seconds": elapsed,
        "job_dir": str(new_dirs[0]) if new_dirs else None,
        "grading": json.loads(grading[0].read_text(encoding="utf-8")) if grading else None,
        "output_tail": (proc.stdout + proc.stderr)[-3000:],
    }


def harbor_check(task_dir: Path, out_dir: Path, keep_logs: Path | None = None) -> dict:
    """The validation matrix: nop must score 0.0 and oracle 1.0.

    keep_logs: folder to copy each run's verifier files into (pytest.log, grading.json,
    reward.txt, test-stdout), so the evidence survives deleting Harbor's job folders.
    """
    nop = harbor_run(task_dir, "nop", out_dir)
    oracle = harbor_run(task_dir, "oracle", out_dir)
    ok = nop["reward"] == 0.0 and oracle["reward"] == 1.0
    if keep_logs is not None:
        for run in (nop, oracle):
            copy_verifier_logs(run, keep_logs / run["agent"])
    return {"passed": ok, "nop": nop, "oracle": oracle}


def copy_verifier_logs(run: dict, dest: Path) -> None:
    if not run.get("job_dir"):
        return
    dest.mkdir(parents=True, exist_ok=True)
    for verifier in Path(run["job_dir"]).rglob("verifier"):
        if verifier.is_dir():
            for name in ("pytest.log", "grading.json", "reward.txt", "test-stdout.txt"):
                if (verifier / name).exists():
                    shutil.copy(verifier / name, dest / name)
    (dest / "command.txt").write_text(run["command"] + "\n", encoding="utf-8", newline="\n")
