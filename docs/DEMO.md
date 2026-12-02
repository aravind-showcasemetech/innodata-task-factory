# Walkthrough video script (about 5 minutes)

Record the terminal at a readable font size. Run the commands live where marked; for the long
generation run, show its recorded log and outputs instead of waiting.

## 1. The problem (30 s)

Show the README's first paragraph. Say: the hackathon asks for a factory, not hand-written tasks.
This pipeline takes `pallets/click` at release 8.5.1 and produces feature-development tasks in
Harbor's format, each one checked automatically before it is kept.

## 2. The pipeline (45 s)

Show the diagram in `docs/TECHNICAL.md` section 1. Name the stages: ideas from the code, novelty
check against upstream, selection for variation, a coding agent writes the requirement, code and
tests, then checks in Docker, mutation testing, a clarity review, repair rounds, and the Harbor
matrix.

## 3. Start a run (30 s, live)

```bash
taskfactory run --repo-path ../click --base 8.5.1 --count 5 --out runs/demo
```

Let it print the base commit, the image build and "2434 existing tests pass at base". Stop it
(Ctrl+C) and say the full run takes about an hour; switch to the recorded run.

## 4. The recorded run (60 s)

Open `runs/click-8.5.1/report.md`: five tasks, five categories, different files, feature test
counts, mutants killed, nop 0.0 and oracle 1.0 for each, repair rounds. Open `ideas.json` briefly:
12 ideas proposed, which were dropped as already upstream or too similar.

## 5. One task up close (60 s)

Open one task folder. Show `instruction.md` (what the solver sees), `solution/solution.patch`,
`tests/test_feature_*.py`, `tests/fail_to_pass.json`, and `task.toml` with `base_commit`.

## 6. Harbor, live (60 s)

```bash
harbor run -p runs/click-8.5.1/tasks/<task> -a nop -k 1 -o jobs --no-delete -y
harbor run -p runs/click-8.5.1/tasks/<task> -a oracle -k 1 -o jobs --no-delete -y
```

Point at reward 0.0, then 1.0. Show `jobs/.../verifier/grading.json`: feature tests passed and all
2,434 regression tests passed.

## 7. Evidence and repeatability (30 s)

Open `runs/click-8.5.1/evidence/<task>.json`: rounds and repairs, mutation survivors, review
findings. Mention `taskfactory revalidate`, which redoes every check without a model, and the
unit tests (`pytest tests`).

## 8. Close (15 s)

Models and tools: Claude Code for ideas, authoring and review; Harbor 0.25; Docker; pytest. Code
and outputs in the repository.
