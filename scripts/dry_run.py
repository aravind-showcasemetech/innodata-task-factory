"""Smoke test of the whole pipeline without a model.

A stand-in model proposes one idea and "writes" it by copying the hand-written seed task into the
working copy, so every other stage runs for real: environment build, test lists, mutation testing,
packaging, Harbor lint and the Harbor nop/oracle matrix, and the report.

    python scripts/dry_run.py --repo-path ../click --base 8.5.1 --out runs/dry-run
"""

import argparse
import logging
import shutil
import subprocess
from pathlib import Path

from taskfactory.pipeline import SEED_DIR, Run, Settings
from taskfactory.profiles import CLICK

SLUG = "seed-replay"


class StandInModel:
    model = "stand-in (no model)"

    def __init__(self):
        self.calls = []

    def check_available(self):
        return None

    def ask_json(self, stage, prompt, schema, cwd, read_repo=False, timeout=900):
        self.calls.append(stage)
        if stage == "ideas":
            return {"ideas": [{
                "slug": SLUG, "title": "Restrict click.Path to file extensions (replayed seed)",
                "category": "parameter-type", "primary_file": "src/click/types.py",
                "area": "Path", "summary": "Replays the seed task through the pipeline.",
                "behaviours": ["accepts listed extensions", "rejects others with a message",
                               "ignores case", "skips directories"],
                "user_story": "smoke test", "checked_not_present": "n/a", "difficulty": "medium",
            }]}
        if stage == "novelty":
            return {"verdicts": [{"slug": SLUG, "exists_upstream": False, "evidence": "n/a"}]}
        return {"issues": [], "summary": "stand-in review"}

    def run_agent(self, stage, prompt, cwd, timeout=2400, system=None):
        self.calls.append(stage)
        if stage.startswith("author:"):
            subprocess.run(["git", "-C", str(cwd), "apply", str(SEED_DIR / "solution.patch")],
                           check=True)
            shutil.copy(SEED_DIR / "instruction.md", cwd / "TASK_INSTRUCTION.md")
            seed_test = next(SEED_DIR.glob("test_feature_*.py"))
            shutil.copy(seed_test, cwd / "tests" / f"test_feature_{SLUG.replace('-', '_')}.py")
        return "done"

    def usage(self):
        return {"model": self.model, "calls": len(self.calls), "failed_calls": 0,
                "seconds": 0.0, "cost_usd": None, "by_stage": self.calls}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-path", type=Path, required=True)
    parser.add_argument("--base", default="8.5.1")
    parser.add_argument("--out", type=Path, default=Path("runs/dry-run"))
    parser.add_argument("--skip-harbor", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")
    settings = Settings(count=1, ideas=1, jobs=1, run_harbor=not args.skip_harbor, fetch=False)
    summary = Run(args.repo_path, args.base, CLICK, args.out, settings,
                  llm=StandInModel()).execute()
    print(f"accepted {summary['accepted']}/{summary['requested']}; report: {args.out}/report.md")


if __name__ == "__main__":
    main()
