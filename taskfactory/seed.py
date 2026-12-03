"""Package a hand-written candidate (instruction.md, solution.patch, test_feature_*.py,
meta.json) through the same checks as generated tasks. Used for the seed example."""

import json
import logging
from pathlib import Path

from .env import build_image
from .mutate import make_mutants, run_mutants
from .package import TaskSpec, write_task
from .profiles import RepoProfile
from .repo import resolve_base
from .validate import derive_test_lists, stable_base_passing

log = logging.getLogger(__name__)


def package_candidate(candidate: Path, repo_path: Path, base_ref: str, profile: RepoProfile,
                      out: Path) -> Path:
    meta = json.loads((candidate / "meta.json").read_text(encoding="utf-8"))
    test_file = next(candidate.glob("test_feature_*.py"))
    commit = resolve_base(repo_path, base_ref)
    image = build_image(profile, commit)
    base_passing = stable_base_passing(image)
    patch = (candidate / "solution.patch").read_text(encoding="utf-8")
    lists = derive_test_lists(image, patch, test_file.name, test_file.read_text(encoding="utf-8"), base_passing)
    mutants = make_mutants(repo_path, profile, commit, patch, out / ".work" / meta["slug"])
    mutation = run_mutants(image, mutants, test_file.name, test_file.read_text(encoding="utf-8"),
                           lists.fail_to_pass)
    log.info("%s: %d feature tests, %d regression tests, mutation score %s", meta["slug"],
             len(lists.fail_to_pass), len(lists.pass_to_pass), mutation["score"])
    spec = TaskSpec(
        slug=meta["slug"], title=meta["title"],
        instruction=(candidate / "instruction.md").read_text(encoding="utf-8"), solution_patch=patch,
        feature_test_file=test_file.name, feature_test_source=test_file.read_text(encoding="utf-8"),
        fail_to_pass=lists.fail_to_pass, pass_to_pass=lists.pass_to_pass,
        category=meta.get("category", "feature"), difficulty=meta.get("difficulty", "medium"),
        tags=meta.get("tags", []),
        extra_metadata={"origin": meta.get("origin", "hand-written"),
                        "mutation_score": mutation["score"]},
    )
    return write_task(out, profile, commit, base_ref, spec)
