"""The pipeline: repository + base commit in, N validated Harbor task packages out.

    survey  ->  ideas  ->  novelty  ->  select (variation)
       for each idea, in parallel:
           author  ->  [collect -> static checks -> test lists -> mutation -> review] -> repair?
           -> package -> harbor lint -> harbor nop (0.0) + oracle (1.0)
       a failed idea is dropped and replaced by the next spare idea that keeps the variation rules
    ->  report

Every stage writes what it produced into the run folder, so a run can be inspected afterwards and
`taskfactory revalidate` can redo every check without calling a model.
"""

import json
import logging
import subprocess
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import author
from . import ideas as ideas_mod
from . import review as review_mod
from .env import build_image
from .llm import ClaudeCode, ModelError
from .mutate import make_mutants, run_mutants
from .package import TaskSpec, write_task
from .profiles import RepoProfile
from .repo import add_worktree, git, remove_worktree, resolve_base, survey, upstream_history
from .validate import TaskRejected, derive_test_lists, harbor_bin, harbor_check, stable_base_passing

log = logging.getLogger(__name__)

SEED_DIR = Path(__file__).resolve().parent.parent / "examples" / "seed" / "path-extensions"

_git_lock = threading.Lock()


@dataclass
class Settings:
    count: int = 5
    ideas: int = 12
    jobs: int = 3
    max_repairs: int = 2
    mutation_limit: int = 30
    mutation_target: float = 0.75  # below this, ask the agent once to strengthen the tests
    mutation_floor: float = 0.5  # below this, the task is dropped
    run_harbor: bool = True
    fetch: bool = True


@dataclass
class TaskOutcome:
    slug: str
    accepted: bool
    reason: str = ""
    idea: dict = field(default_factory=dict)
    rounds: list[dict] = field(default_factory=list)
    fail_to_pass: int = 0
    pass_to_pass: int = 0
    mutation: dict = field(default_factory=dict)
    review: dict = field(default_factory=dict)
    harbor: dict = field(default_factory=dict)
    lint: dict = field(default_factory=dict)
    seconds: float = 0.0
    task_dir: str = ""


class Run:
    def __init__(self, repo_path: Path, base_ref: str, profile: RepoProfile, out: Path,
                 settings: Settings, llm: ClaudeCode | None = None):
        self.repo = repo_path.resolve()
        self.base_ref = base_ref
        self.profile = profile
        self.out = out.resolve()
        self.settings = settings
        self.llm = llm or ClaudeCode()
        self.commit = resolve_base(self.repo, base_ref)
        self.image = ""
        self.base_passing: set[str] = set()
        self.seed = load_seed()

    # ---- shared setup -------------------------------------------------------------------
    def prepare(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "tasks").mkdir(exist_ok=True)
        log.info("base %s = %s", self.base_ref, self.commit)
        self.image = build_image(self.profile, self.commit)
        self.base_passing = stable_base_passing(self.image)
        log.info("environment %s: %d existing tests pass at base (two runs)",
                 self.image, len(self.base_passing))
        write_json(self.out / "run.json", {
            "profile": self.profile.key, "repository": self.profile.repo,
            "repo_path": str(self.repo),
            "base_ref": self.base_ref, "base_commit": self.commit, "image": self.image,
            "existing_tests_passing_at_base": len(self.base_passing),
            "settings": asdict(self.settings), "model": self.llm.model or "Claude Code default",
            "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        })

    def remote_ref(self) -> str | None:
        if self.settings.fetch:
            subprocess.run(["git", "-C", str(self.repo), "fetch", "--quiet", "origin"],
                           capture_output=True)
        for ref in ("origin/HEAD", "origin/main", "origin/master"):
            if git(self.repo, "rev-parse", "--verify", "--quiet", ref, check=False).strip():
                return ref
        return None

    # ---- stage 1: ideas -------------------------------------------------------------------
    def plan(self) -> tuple[list[dict], list[dict]]:
        remote = self.remote_ref()
        history = (upstream_history(self.repo, self.profile, self.commit, remote) if remote
                   else {"remote_ref": None, "changelog": "", "later_commit_subjects": []})
        write_json(self.out / "upstream.json", history)
        with _git_lock:
            base_wt = add_worktree(self.repo, self.out / "work" / "_base", self.commit)
        write_json(self.out / "survey.json", survey(base_wt, self.profile))

        proposed = ideas_mod.propose(self.llm, base_wt, self.profile.repo, self.commit,
                                     self.base_ref, history, self.seed["title"],
                                     self.settings.ideas)
        verdicts = ideas_mod.check_novelty(self.llm, proposed, self.profile.repo, history,
                                           base_wt) if proposed else {}
        novel = [i for i in proposed if not verdicts.get(i["slug"], {}).get("exists_upstream")]
        selected, spares, skipped = ideas_mod.select(novel, self.settings.count)
        write_json(self.out / "ideas.json", {
            "proposed": proposed, "novelty": verdicts,
            "dropped_as_upstream": [i["slug"] for i in proposed if i not in novel],
            "selected": [i["slug"] for i in selected], "spares": [i["slug"] for i in spares],
            "skipped": skipped, "variation": ideas_mod.variation_matrix(selected),
        })
        log.info("ideas: %d proposed, %d novel, %d selected, %d spare", len(proposed),
                 len(novel), len(selected), len(spares))
        return selected, spares

    # ---- stage 2-5: one task ----------------------------------------------------------------
    def build_task(self, idea: dict) -> TaskOutcome:
        slug = idea["slug"]
        started = time.monotonic()
        outcome = TaskOutcome(slug=slug, accepted=False, idea=idea)
        work = self.out / "work" / slug
        with _git_lock:
            wt = add_worktree(self.repo, work / "repo", self.commit)
        try:
            author.write_task(self.llm, wt, self.profile, self.commit, self.base_ref, idea,
                              self.seed)
            candidate, lists, mutation, rev = self._check_with_repairs(wt, idea, work, outcome)
            candidate.save(self.out / "candidates" / slug)
            spec = TaskSpec(
                slug=slug, title=idea["title"], instruction=candidate.instruction,
                solution_patch=candidate.solution_patch,
                feature_test_file=candidate.feature_test_file,
                feature_test_source=candidate.feature_test_source,
                fail_to_pass=lists.fail_to_pass, pass_to_pass=lists.pass_to_pass,
                category=idea["category"], difficulty=idea.get("difficulty", "medium"),
                tags=[idea["category"], idea["primary_file"]],
                extra_metadata={"primary_file": idea["primary_file"],
                                "mutation_score": mutation.get("score")},
            )
            task_dir = write_task(self.out / "tasks", self.profile, self.commit, self.base_ref,
                                  spec)
            outcome.task_dir = str(task_dir)
            outcome.fail_to_pass = len(lists.fail_to_pass)
            outcome.pass_to_pass = len(lists.pass_to_pass)
            outcome.mutation = mutation
            outcome.review = rev
            if self.settings.run_harbor:
                outcome.lint = harbor_lint(task_dir)
                outcome.harbor = harbor_check(task_dir, self.out / "harbor-jobs" / slug,
                                              keep_logs=self.out / "evidence" / slug)
                if not outcome.harbor["passed"]:
                    raise TaskRejected(
                        f"Harbor matrix failed: nop={outcome.harbor['nop']['reward']} "
                        f"oracle={outcome.harbor['oracle']['reward']}")
            outcome.accepted = True
        except (author.AuthoringFailed, TaskRejected, ModelError) as exc:
            outcome.reason = str(exc)[:3000]
            log.warning("%s dropped: %s", slug, outcome.reason.splitlines()[0])
            if outcome.task_dir:
                (Path(outcome.task_dir) / "REJECTED").write_text(outcome.reason, encoding="utf-8", newline="\n")
        finally:
            outcome.seconds = round(time.monotonic() - started, 1)
            with _git_lock:
                remove_worktree(self.repo, wt)
            write_json(self.out / "evidence" / f"{slug}.json", asdict(outcome))
        return outcome

    def _check_with_repairs(self, wt: Path, idea: dict, work: Path, outcome: TaskOutcome):
        repairs_left = self.settings.max_repairs
        mutation_repaired = review_repaired = False
        while True:
            round_log: dict = {"round": len(outcome.rounds) + 1}
            outcome.rounds.append(round_log)
            problem = None
            try:
                cand = author.collect(wt, self.profile, self.commit, idea)
                round_log["reverted"] = cand.reverted
                static = review_mod.static_issues(cand.instruction, cand.feature_test_file,
                                                  cand.feature_test_source, cand.solution_patch)
                if static:
                    raise TaskRejected("; ".join(static))
                lists = derive_test_lists(self.image, cand.solution_patch,
                                          cand.feature_test_file, cand.feature_test_source,
                                          self.base_passing)
                round_log["fail_to_pass"] = len(lists.fail_to_pass)
                with _git_lock:
                    mutants = make_mutants(self.repo, self.profile, self.commit,
                                           cand.solution_patch, work,
                                           limit=self.settings.mutation_limit)
                mutation = run_mutants(self.image, mutants, cand.feature_test_file,
                                       cand.feature_test_source, lists.fail_to_pass)
                round_log["mutation_score"] = mutation["score"]
                score = mutation["score"] if mutation["score"] is not None else 1.0
                if score < self.settings.mutation_target and not mutation_repaired \
                        and repairs_left > 0:
                    mutation_repaired = True
                    problem = weak_tests_problem(mutation)
                elif score < self.settings.mutation_floor:
                    raise TaskRejected(f"feature tests too weak: mutation score {score}")
                else:
                    rev = review_mod.review(self.llm, idea["slug"], cand.instruction,
                                            cand.feature_test_file, cand.feature_test_source,
                                            cwd=work)
                    round_log["review_issues"] = len(rev["issues"])
                    if rev["issues"] and not review_repaired and repairs_left > 0:
                        review_repaired = True
                        problem = review_mod.problems_text([], rev["issues"])
                    else:
                        return cand, lists, mutation, rev
            except (author.AuthoringFailed, TaskRejected) as exc:
                if repairs_left <= 0:
                    raise
                problem = str(exc)
            round_log["problem"] = problem[:2000]
            repairs_left -= 1
            log.info("%s: repair round (%d left): %s", idea["slug"], repairs_left,
                     problem.splitlines()[0][:160])
            author.repair(self.llm, wt, self.profile, idea, problem)

    # ---- the whole run ------------------------------------------------------------------
    def execute(self) -> dict:
        self.llm.check_available()
        if self.settings.run_harbor:
            harbor_bin()
        self.prepare()
        selected, spares = self.plan()
        accepted: list[TaskOutcome] = []
        dropped: list[TaskOutcome] = []
        with ThreadPoolExecutor(max_workers=self.settings.jobs) as pool:
            running = {pool.submit(self.build_task, idea): idea for idea in selected}
            while running:
                done, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in done:
                    idea = running.pop(future)
                    result = future.result()
                    (accepted if result.accepted else dropped).append(result)
                    if not result.accepted and len(accepted) + len(running) < self.settings.count:
                        in_play = [o.idea for o in accepted] + list(running.values())
                        replacement = next(
                            (s for s in spares if ideas_mod.rejection_reason(
                                s, in_play, 0.3, 2, relax_category=True) is None), None)
                        if replacement:
                            spares.remove(replacement)
                            log.info("replacing %s with spare idea %s", idea["slug"],
                                     replacement["slug"])
                            running[pool.submit(self.build_task, replacement)] = replacement
        from .report import write_report

        summary = write_report(self.out, accepted, dropped, self.llm.usage())
        with _git_lock:
            remove_worktree(self.repo, self.out / "work" / "_base")
        return summary


def harbor_lint(task_dir: Path) -> dict:
    """Harbor's static checks. shared-verifier is expected: the tests must run in the solver's
    container to test its changes (see docs/TECHNICAL.md)."""
    proc = subprocess.run([harbor_bin(), "lint", "--json", "--ignore", "shared-verifier",
                           str(task_dir)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        findings = json.loads(proc.stdout or "[]")
    except ValueError:
        findings = [{"raw": (proc.stdout + proc.stderr)[-1000:]}]
    return {"findings": findings, "ignored": ["shared-verifier"]}


def weak_tests_problem(mutation: dict) -> str:
    lines = [f"- {s['file']}:{s['line']} `{s['original']}` -> `{s['mutated']}`"
             for s in mutation["survived"][:15]]
    return (f"Mutation testing: the feature tests still pass on {len(mutation['survived'])} of "
            f"{mutation['total']} deliberately broken versions of your implementation (mutation "
            f"score {mutation['score']}). Add tests (and state the behaviour in the requirement "
            "if it is not already there) so these changes make a feature test fail. A change "
            "that cannot alter behaviour can be left. Surviving changes:\n" + "\n".join(lines))


def load_seed() -> dict:
    test_file = next(SEED_DIR.glob("test_feature_*.py"))
    meta = json.loads((SEED_DIR / "meta.json").read_text(encoding="utf-8"))
    return {"title": meta["title"], "instruction": (SEED_DIR / "instruction.md").read_text(encoding="utf-8"),
            "test_file": test_file.name, "tests": test_file.read_text(encoding="utf-8")}


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8", newline="\n")
