# Coding Task Factory

An automated pipeline that reads a software repository at a chosen commit and produces
feature-development tasks for evaluating AI coding systems, packaged for
[Harbor](https://pypi.org/project/harbor/) 0.25. Built for the Innodata AI Hackathon, Track 1.

Each task is a new feature (never a bug fix), starts from a real release commit where every
existing test passes, and comes with a requirement document, a reference implementation and
tests. Every task is checked before it is kept:

- in the task's own Docker image, the feature tests **fail** at the base commit and **pass** with
  the reference solution, and every existing test still passes;
- **mutation testing**: the reference solution is broken on purpose in up to 30 small ways and
  the feature tests must notice;
- a **clarity review**: a separate model call that sees only the requirement and the tests lists
  any test that checks something the requirement does not state;
- the **Harbor matrix**: `harbor run -a nop` scores **0.0** and `harbor run -a oracle` scores
  **1.0**.

A task that fails a check goes back to the authoring agent with the exact failure (up to two
repair rounds). If it still fails, it is dropped and replaced by a spare idea. Nothing is fixed
by hand.

Starting repository: [`pallets/click`](https://github.com/pallets/click) at release `8.5.1`
(`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`).

## Live prototype

- **Explorer:** https://aravind-showcasemetech.github.io/innodata-task-factory/ shows the 5
  generated tasks (requirement, reference solution, tests, validation evidence, AI solve
  results), the full run report and how to reproduce it. Built from `runs/click-8.5.1` by
  `scripts/build_site.py`; the page is static (`site/`).
- **Live check:** the `Prototype` workflow (`.github/workflows/prototype.yml`) runs on every
  push to `main`, daily and on demand. On a fresh GitHub runner it runs the unit tests, the
  Harbor matrix on all 5 tasks (nop 0.0, oracle 1.0) and the whole pipeline with a stand-in
  model, then republishes the explorer with the result and a link to the run.
- **Try it in the browser:**
  [open in GitHub Codespaces](https://codespaces.new/aravind-showcasemetech/innodata-task-factory)
  (Docker and Harbor are set up by `.devcontainer/`), then run
  `taskfactory check runs/click-8.5.1/tasks/*`.

## Requirements

- Docker (running), Git, Python 3.12 or later (Harbor 0.25 requires 3.12)
- Harbor 0.25.x (`pip install "harbor==0.25.*"`, installed with this package)
- [Claude Code](https://docs.claude.com/en/docs/claude-code) on `PATH`, logged in, or
  `ANTHROPIC_API_KEY` set. Optional: `TASKFACTORY_MODEL` to pick the model,
  `TASKFACTORY_MAX_BUDGET_USD` to cap each call.

## Run it

```bash
git clone https://github.com/pallets/click.git ../click
python -m venv .venv && . .venv/bin/activate
pip install -e .
taskfactory run --repo-path ../click --base 8.5.1 --count 5 --out runs/my-run
```

The run prints progress and ends with `runs/my-run/report.md`. Options: `--ideas` (ideas to
propose, default 12), `--jobs` (tasks built in parallel, default 3), `--max-repairs` (default 2),
`--skip-harbor` (faster, for development).

Check tasks with Harbor directly, exactly as the hackathon guide does:

```bash
harbor run -p runs/click-8.5.1/tasks/<task> -a nop -k 1 -o jobs --no-delete -y      # reward 0.0
harbor run -p runs/click-8.5.1/tasks/<task> -a oracle -k 1 -o jobs --no-delete -y   # reward 1.0
```

or all of them at once with `taskfactory check runs/click-8.5.1/tasks/*`.

Redo every check of a finished run without calling a model (rebuilds the environment, re-derives
the test lists, reruns mutation testing and the Harbor matrix, and compares):

```bash
taskfactory revalidate runs/click-8.5.1 --repo-path ../click
```

Run the whole pipeline without a model (a stand-in replays the hand-written seed task, every other
stage runs for real):

```bash
python scripts/dry_run.py --repo-path ../click --out runs/dry-run
```

AI solve test: a coding agent solves each task from its `instruction.md` alone (fresh copy of
the repository, no history, no tests or solution), and the task's own Harbor verifier grades its
patch. Session logs are audited for any look at the task's files:

```bash
taskfactory solve runs/click-8.5.1/tasks/* --repo-path ../click --model default --model haiku --attempts 2 --out ai-solve
```

Unit tests: `pip install pytest && pytest tests`.

## What a task looks like

```
<task>/
  instruction.md            the requirement; the only file the evaluated AI system sees
  task.toml                 metadata: repository, base_commit (40 characters), license, counts
  environment/Dockerfile    click at base_commit, installed with pytest
  solution/solution.patch   the reference implementation (code, changelog, docs)
  solution/solve.sh         applies the patch (Harbor's oracle agent runs it)
  tests/test_feature_*.py   the new feature tests
  tests/fail_to_pass.json   feature test ids: fail at base, pass with the solution
  tests/pass_to_pass.json   every existing test id that passes at base and must keep passing
  tests/test.sh             runs the tests and writes the reward
  tests/grade.py            reward rule: any regression failing gives 0.0, else the share of
                            feature tests passing
  tests/outcomes.py         pytest plugin that records each test's outcome
```

## Sample output

`runs/click-8.5.1/` holds a full run: 5 of 5 tasks accepted (a new `Duration` parameter type,
`conflicts_with` for options, command aliases, `click.format_table`, and a retry limit for
`click.prompt`), each with Harbor nop 0.0 and oracle 1.0 and 93 to 100% of mutants killed. It
contains `report.md` (summary table), `tasks/` (the Harbor task
packages), `evidence/` (per task: test lists, mutation survivors, review, Harbor rewards),
`ideas.json` (every idea proposed, the novelty verdicts and why ideas were skipped),
`candidates/` (what the authoring agent produced), and `pipeline.log`.

`runs/click-8.5.1/ai-solve/` is the AI solve test of those tasks: three Claude models (Opus,
Sonnet, Haiku), two attempts each, solved all 30 attempts from the requirement alone with no
regressions, and the audit found no look at any task's tests or solution. See
`solve-report.md` and `docs/TECHNICAL.md` section 8 for what this does and does not show.

`examples/seed/path-extensions/` is the one hand-written task. It is the pattern shown to the
model and is not counted among the generated tasks.

## Models and tools

- **Claude Code** (headless, `claude -p`) for every model call: proposing ideas (with read-only
  access to the repository), the novelty check, writing and repairing tasks (with edit and shell
  access to a scratch working copy), and the clarity review. The model is Claude Code's default
  unless `TASKFACTORY_MODEL` is set; each run records the model that served every call and its
  cost in `report.json`.
- **Harbor 0.25** for the nop/oracle matrix and `harbor lint`.
- **Docker** for the task environments; **pytest** as click's test runner.

The design, assumptions and limitations are in [`docs/TECHNICAL.md`](docs/TECHNICAL.md).
