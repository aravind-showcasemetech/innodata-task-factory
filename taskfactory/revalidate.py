"""Redo every deterministic check of a finished run from what it recorded, with no model calls.

For each accepted candidate: rebuild the environment, re-derive the fail_to_pass/pass_to_pass
lists, re-run mutation testing, re-package, and re-run the Harbor matrix. The result says whether
the test lists came out identical to the run's and whether nop is still 0.0 and oracle 1.0.
"""

import json
import logging
from pathlib import Path

from .author import Candidate
from .env import build_image
from .mutate import make_mutants, run_mutants
from .package import TaskSpec, write_task
from .profiles import get_profile
from .validate import TaskRejected, derive_test_lists, harbor_check, stable_base_passing

log = logging.getLogger(__name__)


def revalidate(run_dir: Path, repo_path: Path, run_harbor: bool = True) -> bool:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    profile = get_profile(run.get("profile", "click"))
    commit = run["base_commit"]
    image = build_image(profile, commit)
    base_passing = stable_base_passing(image)
    out = run_dir / "revalidation"
    results = []
    for task_dir in sorted((run_dir / "tasks").iterdir()):
        cand_dir = run_dir / "candidates" / task_dir.name
        if not task_dir.is_dir() or (task_dir / "REJECTED").exists() or not cand_dir.exists():
            continue
        cand = Candidate.load(cand_dir)
        entry: dict = {"slug": cand.slug}
        try:
            lists = derive_test_lists(image, cand.solution_patch, cand.feature_test_file,
                                      cand.feature_test_source, base_passing)
            old_f2p = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
            old_p2p = json.loads((task_dir / "tests" / "pass_to_pass.json").read_text(encoding="utf-8"))
            entry["fail_to_pass_identical"] = lists.fail_to_pass == old_f2p
            entry["pass_to_pass_identical"] = lists.pass_to_pass == old_p2p
            mutants = make_mutants(repo_path, profile, commit, cand.solution_patch,
                                   out / ".work" / cand.slug)
            mutation = run_mutants(image, mutants, cand.feature_test_file,
                                   cand.feature_test_source, lists.fail_to_pass)
            entry["mutation_score"] = mutation["score"]
            spec = TaskSpec(slug=cand.slug, title=cand.idea["title"],
                            instruction=cand.instruction, solution_patch=cand.solution_patch,
                            feature_test_file=cand.feature_test_file,
                            feature_test_source=cand.feature_test_source,
                            fail_to_pass=lists.fail_to_pass, pass_to_pass=lists.pass_to_pass,
                            category=cand.idea["category"])
            new_dir = write_task(out / "tasks", profile, commit, run["base_ref"], spec)
            if run_harbor:
                h = harbor_check(new_dir, out / "harbor-jobs" / cand.slug)
                entry.update(nop=h["nop"]["reward"], oracle=h["oracle"]["reward"],
                             harbor_passed=h["passed"])
            entry["ok"] = (entry["fail_to_pass_identical"] and entry["pass_to_pass_identical"]
                           and entry.get("harbor_passed", True))
        except TaskRejected as exc:
            entry.update(ok=False, error=str(exc)[:2000])
        log.info("revalidated %s: %s", cand.slug, entry)
        results.append(entry)
    out.mkdir(parents=True, exist_ok=True)
    (out / "revalidation.json").write_text(json.dumps(results, indent=2), encoding="utf-8", newline="\n")
    return bool(results) and all(r["ok"] for r in results)
