"""Stage 2: a coding agent turns one idea into a candidate task in a clean working copy.

The agent writes the requirement first (TASK_INSTRUCTION.md), then the reference implementation,
then the feature tests, and runs the tests itself. The pipeline then collects the three parts:
the instruction, the solution patch (code and docs only) and the feature test file. Changes the
agent made anywhere else (existing tests, packaging) are reverted, so they never reach the task.
"""

import json
import logging
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .llm import ClaudeCode
from .profiles import RepoProfile
from .repo import changed_files, diff_against_base, git

log = logging.getLogger(__name__)

INSTRUCTION_FILE = "TASK_INSTRUCTION.md"


def feature_test_name(slug: str) -> str:
    return f"test_feature_{slug.replace('-', '_')}.py"


@dataclass
class Candidate:
    slug: str
    idea: dict
    instruction: str
    solution_patch: str
    feature_test_file: str
    feature_test_source: str
    reverted: list[str]

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "instruction.md").write_text(self.instruction, encoding="utf-8", newline="\n")
        (folder / "solution.patch").write_text(self.solution_patch, encoding="utf-8", newline="\n")
        (folder / self.feature_test_file).write_text(self.feature_test_source, encoding="utf-8", newline="\n")
        (folder / "meta.json").write_text(json.dumps(
            {"slug": self.slug, "idea": self.idea, "feature_test_file": self.feature_test_file,
             "reverted_changes": self.reverted}, indent=2), encoding="utf-8", newline="\n")

    @classmethod
    def load(cls, folder: Path) -> "Candidate":
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        name = meta["feature_test_file"]
        return cls(slug=meta["slug"], idea=meta["idea"],
                   instruction=(folder / "instruction.md").read_text(encoding="utf-8"),
                   solution_patch=(folder / "solution.patch").read_text(encoding="utf-8"),
                   feature_test_file=name, feature_test_source=(folder / name).read_text(encoding="utf-8"),
                   reverted=meta.get("reverted_changes", []))


AUTHOR_PROMPT = """\
You are writing one feature-development task that will be used to evaluate AI coding systems.
The current directory is a clean working copy of {repo} at commit {commit} (release {base_ref}).

The feature to build:
{idea}

Deliver three things in this working copy:

1. `{instruction_file}` at the repository root: the requirement document. The AI system being
   evaluated sees ONLY this file and the repository, never your implementation or tests. It must:
   - explain briefly why a user wants the feature, then state every rule precisely: names,
     signatures, defaults, return values, exact error messages and exit codes, edge cases;
   - state every behaviour your tests check. A careful engineer who follows it exactly must pass
     every test. Do not test anything it does not state;
   - say that existing behaviour and existing tests must keep working;
   - not mention the test file, test names or how it will be graded, and not include the
     implementation.
2. The reference implementation, in {source_dirs} only (you may add an entry to CHANGES.md and
   update docs/). Follow the repository's style, typing and docstring conventions. No new
   dependencies.
3. Tests in `{tests_dir}/{test_file}` only (do not edit any other test file). Use pytest; prefer
   end-to-end tests through `click.testing.CliRunner` plus a few direct unit tests. Write 8 to 20
   tests that pin down every rule, including the edge cases and error messages. Tests must be
   deterministic and offline, and must not depend on the terminal, time, locale or test order.
   Import the new names inside the test functions or through `click.` attributes, so the file
   still imports when the feature is missing. The repository runs pytest with warnings as errors.

Work in this order: write `{instruction_file}`, implement, write the tests, then run
    {pytest} {tests_dir}/{test_file} -q
and then the whole suite:
    {pytest} {tests_dir} -q -p no:cacheprovider
Everything must pass. Also make sure the feature tests would FAIL without your implementation
(each test must exercise the new behaviour). Do not commit. Finish with a two-line summary.

Example of a finished task, for format and level of detail only (a different feature):

--- {instruction_file} ---
{seed_instruction}
--- {tests_dir}/{seed_test_file} ---
{seed_tests}
"""

REPAIR_PROMPT = """\
The current directory holds your earlier attempt at this task (the idea is below). An automated
check rejected it:

{problem}

Fix the attempt so the check passes, keeping all the rules from before: the requirement stays in
`{instruction_file}`, the implementation in {source_dirs} (and CHANGES.md/docs), the tests in
`{tests_dir}/{test_file}` only. If you change behaviour, update the requirement document and the
tests to match each other. Run the feature tests and the whole suite again:
    {pytest} {tests_dir}/{test_file} -q
    {pytest} {tests_dir} -q -p no:cacheprovider
Do not commit. Finish with a two-line summary.

The idea:
{idea}
"""


def pytest_command(profile: RepoProfile) -> str:
    """The test command given to the agent, for its shell (bash, or Git Bash on Windows, where
    a backslash path would be misread: hence forward slashes and quotes)."""
    src = profile.source_dirs[0].split("/")[0]
    python = Path(sys.executable).as_posix()
    return f'PYTHONPATH={src} "{python}" -m pytest'


def write_task(llm: ClaudeCode, worktree: Path, profile: RepoProfile, commit: str,
               base_ref: str, idea: dict, seed: dict) -> None:
    prompt = AUTHOR_PROMPT.format(
        repo=profile.repo, commit=commit, base_ref=base_ref,
        idea=json.dumps(idea, indent=1), instruction_file=INSTRUCTION_FILE,
        source_dirs=", ".join(profile.source_dirs), tests_dir=profile.tests_dir,
        test_file=feature_test_name(idea["slug"]), pytest=pytest_command(profile),
        seed_instruction=seed["instruction"], seed_test_file=seed["test_file"],
        seed_tests=seed["tests"],
    )
    llm.run_agent(f"author:{idea['slug']}", prompt, cwd=worktree)


def repair(llm: ClaudeCode, worktree: Path, profile: RepoProfile, idea: dict,
           problem: str) -> None:
    prompt = REPAIR_PROMPT.format(
        problem=problem[:6000], instruction_file=INSTRUCTION_FILE,
        source_dirs=", ".join(profile.source_dirs), tests_dir=profile.tests_dir,
        test_file=feature_test_name(idea["slug"]), pytest=pytest_command(profile),
        idea=json.dumps(idea, indent=1),
    )
    llm.run_agent(f"repair:{idea['slug']}", prompt, cwd=worktree)


class AuthoringFailed(Exception):
    pass


def collect(worktree: Path, profile: RepoProfile, commit: str, idea: dict) -> Candidate:
    """Read the agent's work out of the working copy."""
    slug = idea["slug"]
    test_file = feature_test_name(slug)
    test_rel = f"{profile.tests_dir}/{test_file}"
    instruction_path = worktree / INSTRUCTION_FILE
    if not instruction_path.exists() or len(instruction_path.read_text(encoding="utf-8").strip()) < 400:
        raise AuthoringFailed(f"{INSTRUCTION_FILE} is missing or too short")
    if not (worktree / test_rel).exists():
        raise AuthoringFailed(f"the feature test file {test_rel} is missing")

    allowed_prefixes = tuple(p.rstrip("/") + "/" for p in profile.source_dirs + profile.docs_paths)
    allowed_files = set(profile.docs_paths) | {INSTRUCTION_FILE, test_rel}
    reverted = []
    for path in changed_files(worktree, commit):
        if path in allowed_files or path.startswith(allowed_prefixes):
            continue
        reverted.append(path)
    for path in reverted:
        if _exists_at(worktree, commit, path):
            git(worktree, "checkout", commit, "--", path)
        else:
            git(worktree, "rm", "--cached", "--quiet", "--", path, check=False)
            (worktree / path).unlink(missing_ok=True)
    if reverted:
        log.info("%s: reverted changes outside the allowed paths: %s", slug, reverted)

    patch = diff_against_base(worktree, commit, list(profile.source_dirs + profile.docs_paths))
    if not any(line.startswith("+++ b/" + d) for d in profile.source_dirs
               for line in patch.splitlines()):
        raise AuthoringFailed("the solution does not change any source file")
    return Candidate(
        slug=slug, idea=idea, instruction=instruction_path.read_text(encoding="utf-8"), solution_patch=patch,
        feature_test_file=test_file, feature_test_source=(worktree / test_rel).read_text(encoding="utf-8"),
        reverted=reverted,
    )


def _exists_at(worktree: Path, commit: str, path: str) -> bool:
    return subprocess.run(["git", "-C", str(worktree), "cat-file", "-e", f"{commit}:{path}"],
                          capture_output=True).returncode == 0
