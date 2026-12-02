"""Turns test outcomes into the task's reward, as the hackathon's validation matrix defines it.

- any regression test (pass_to_pass) not passing: reward 0.0
- otherwise: the share of feature tests (fail_to_pass) that pass, so 1.0 when all pass

Usage: grade.py OUTCOMES FAIL_TO_PASS PASS_TO_PASS OUT_DIR
Writes OUT_DIR/reward.txt and OUT_DIR/grading.json.
"""

import json
import sys
from pathlib import Path


def grade(outcomes: dict[str, str], f2p: list[str], p2p: list[str]) -> dict:
    def passed(test_id: str) -> bool:
        return outcomes.get(test_id) == "passed"

    p2p_failed = [t for t in p2p if not passed(t)]
    f2p_passed = [t for t in f2p if passed(t)]
    if p2p_failed:
        reward = 0.0
    elif not f2p:
        reward = 0.0
    else:
        reward = len(f2p_passed) / len(f2p)
    return {
        "reward": round(reward, 4),
        "fail_to_pass": {"total": len(f2p), "passed": len(f2p_passed),
                         "failing": [t for t in f2p if not passed(t)]},
        "pass_to_pass": {"total": len(p2p), "passed": len(p2p) - len(p2p_failed),
                         "failing": p2p_failed},
    }


def main() -> None:
    outcomes_path, f2p_path, p2p_path, out_dir = sys.argv[1:5]
    try:
        outcomes = json.loads(Path(outcomes_path).read_text())
    except (OSError, ValueError):
        outcomes = {}
    result = grade(outcomes, json.loads(Path(f2p_path).read_text()),
                   json.loads(Path(p2p_path).read_text()))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "reward.txt").write_text(f"{result['reward']}\n")
    (out / "grading.json").write_text(json.dumps(result, indent=2))
    print(f"reward={result['reward']} feature={result['fail_to_pass']['passed']}/"
          f"{result['fail_to_pass']['total']} regression={result['pass_to_pass']['passed']}/"
          f"{result['pass_to_pass']['total']}")


if __name__ == "__main__":
    main()
