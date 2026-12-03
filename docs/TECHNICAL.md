# Technical explanation

## 1. What the pipeline does

Input: a local clone of `pallets/click` and a base reference (`8.5.1`). Output: N Harbor 0.25
task packages, each a new feature with a requirement document, a reference patch and tests, all
validated, plus a report and the evidence for every check.

```
 survey ─► ideas ─► novelty ─► select ─┬─► author ─► collect ─► static checks ─► test lists ─► mutation ─► review ─┐
 (code map)  (model,   (model vs    (variation  │   (agent)                     (Docker)       (Docker)    (model)    │
             reads     upstream     rules)      │      ▲                                                             │
             repo)     history)                 │      └───────────── repair with the exact failure (max 2) ◄───────┤
                                                │                                                                    ▼
                                                │                                     package ─► harbor lint ─► Harbor nop 0.0 / oracle 1.0
                                                └─ a dropped task is replaced by the next spare idea that keeps the variation rules
```

| Stage | Module | Model? | What it guarantees |
|---|---|---|---|
| Base | `repo.py`, `env.py`, `validate.py` | no | The base commit is resolved to 40 characters; the task image is built; the existing suite is run twice and only tests passing both times become `pass_to_pass`. |
| Survey | `repo.py` | no | A compact map of click's modules, public API and tests for the ideation prompt. |
| Ideas | `ideas.py` | yes, read-only repo access | 12 ideas, each with a category, main file and 4 to 10 concrete behaviour rules; the model searches the code to confirm the feature is absent. |
| Novelty | `ideas.py` | yes | Drops ideas covered by the upstream changelog (`CHANGES.md` on `main`) or commits after the base. |
| Select | `ideas.py` | no | Variation rules (section 4). Keeps the rest as spares. |
| Author | `author.py` | yes, coding agent | In a clean working copy: writes the requirement first, implements, writes 8 to 20 tests, runs them and the whole suite. |
| Collect | `author.py` | no | Takes the requirement, the patch (only `src/click`, `docs/`, `CHANGES.md`) and the one feature test file. Any other change (existing tests, packaging) is reverted. |
| Static checks | `review.py` | no | The requirement must not name the test file or test functions, or paste the solution's code. |
| Test lists | `validate.py` | no | In the task image: every feature test fails at base and passes with the patch, and no existing test breaks. Gives `fail_to_pass` and `pass_to_pass`. |
| Mutation | `mutate.py` | no | Up to 30 mutants of the lines the solution adds; the feature tests must kill them (section 5). |
| Review | `review.py` | yes, no tools | A separate call sees only the requirement and the tests and lists hidden requirements, contradictions or ambiguities. |
| Repair | `author.py` | yes, coding agent | Any failure above goes back to the agent verbatim; up to 2 rounds per task. |
| Package | `package.py` | no | Writes the five parts Harbor expects. |
| Harbor | `validate.py`, `pipeline.py` | no | `harbor lint`, then `harbor run -a nop` must give 0.0 and `-a oracle` 1.0. |
| Report | `report.py` | no | `report.md`, `report.json`, `evidence/<task>.json`. |

## 2. Design decisions

**Validate in the task's own image.** Every check before Harbor (test lists, mutation testing)
runs in the same Docker image the task ships (`environment/Dockerfile`), with `--network none`.
The pipeline sees the Python, click install and pytest the judges' Harbor run sees, and a test
that needs the network fails here first.

**One reward rule, in the task.** `tests/test.sh` runs the feature tests together with the whole
existing suite once, a small pytest plugin (`tests/outcomes.py`) records each test id's outcome,
and `tests/grade.py` applies the hackathon's rule: any `pass_to_pass` test not passing gives 0.0;
otherwise the reward is the share of `fail_to_pass` tests passing. A missing test counts as not
passing, so a crash cannot score.

**Requirement first.** The agent writes `instruction.md` before the code and tests, and is told
to test only what the requirement states. The review stage then checks that independently. This
targets the judges' "requirement clarity" criterion: a careful engineer who reads only the
requirement should pass every test.

**Mutation testing on the new lines only.** Mutants are made on lines the solution adds (where
the new behaviour lives), never on docstrings or comments: flipped comparisons and booleans,
negated conditions, removed `raise`, `return None`, changed constants and messages, deleted
statements. Each mutant is a full solution patch; all of a task's mutants run in one container
(about 10 seconds for 25). Below a score of 0.75 the agent gets one round to strengthen the
tests, with the surviving mutants listed; below 0.5 the task is dropped.

**Shared verifier, hardened.** `harbor lint` suggests a separate verifier environment. A coding
task has to be graded in the solver's own container, against its changes to `/app`, so the
verifier is shared (`--ignore shared-verifier` in our lint call). So that a solver cannot weaken
grading, `test.sh` first restores the repository's own `tests/` folder (including `conftest.py`)
to the base commit (tagged `task-base` in the image), then copies the feature tests over any file
of the same name. Tests are uploaded by Harbor only after the solver finishes.

**Windows hosts.** On a Windows host, Harbor converts CRLF line endings back to LF after
uploading, but only in `.sh` and `.py` files, so a patch checked out with CRLF endings would make
the oracle fail (nop 0.0, oracle 0.0). `.gitattributes` keeps every file LF on checkout, and
`solve.sh` also strips carriage returns before `git apply`. Tested by giving a task's patch CRLF
endings: the old `solve.sh` scored oracle 0.0, the new one 1.0; all 5 tasks were then re-checked
(`runs/click-8.5.1/harbor-recheck/`).

**History not visible.** The image fetches only the base commit (`git fetch --depth 1`), so the
solver cannot read later upstream commits.

**Recorded runs.** Every stage writes its output into the run folder. `taskfactory revalidate`
re-derives the test lists, reruns mutation testing and the Harbor matrix from the recorded
candidates without a model, and reports whether the lists are identical.

## 3. Assumptions

- Base: click `8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (released 2026-11-05),
  the latest stable release. At this commit all 2,434 tests selected by click's own pytest
  settings pass in the image, twice. click deselects its `stress` tests by default
  (`-m 'not stress'` in `pyproject.toml`); we keep that.
- The image is `python:3.12-slim` with `git` and `less` (click's pager tests call `less`), and
  pytest 9.0.2, the version in click's `uv.lock`.
- A feature "exists upstream" when the changelog on `main` or a later commit subject covers it.
  Open pull requests and issues are not checked.
- Tests must be deterministic and offline; click's `filterwarnings = error` applies to them.

## 4. Task variation strategy

Variation is enforced when ideas are selected, not checked afterwards:

1. **Different kinds of change.** Each idea has one of ten categories (parameter types, option
   behaviour, command structure, context and state, output and formatting, help and usage,
   prompts and input, testing utilities, environment and config, shell completion). The 5
   selected tasks use 5 different categories while ideas allow it.
2. **Different code.** At most two tasks may change the same main file.
3. **Different behaviour, not different words.** Ideas are compared by token overlap of their
   title, summary and behaviour rules; any pair above 0.3 is never selected together. The rules
   become the requirement and the tests, so ideas that differ here differ in behaviour.
4. **Spares keep the rules.** A dropped task is replaced by the next spare idea that still meets
   1 to 3 against everything already accepted or in progress.

The report shows the categories, the main files and every pairwise overlap of the accepted set.

## 5. Validation evidence per task

`evidence/<task>.json` holds: each authoring and repair round with the failure that triggered
it, the feature and regression test counts, the mutation result with every surviving mutant
(some can be equivalent, for example a changed error message the requirement does not fix), the
review's findings, `harbor lint` findings, and both Harbor runs (reward, command, time, job
folder, grading detail). The Harbor job folders keep the verifier's `pytest.log`,
`grading.json` and `outcomes.json`.

## 6. Reused components

- **Harbor 0.25**: task format, `nop` and `oracle` agents, `harbor lint`.
- **Claude Code** in headless mode (`claude -p` with `--json-schema` for structured answers) for
  every model call, so one login or one `ANTHROPIC_API_KEY` covers the pipeline.
- **click's own test suite and pytest configuration**, unchanged, as the regression suite.
- SWE-bench's `fail_to_pass` / `pass_to_pass` convention for the test lists.

## 7. Model choices

All model calls go through `taskfactory/llm.py`, Claude Code in headless mode, with the model
set by `TASKFACTORY_MODEL` (Claude Code's default when unset). The sample run used Claude Code's
default; `report.json` lists the model that served each call and its cost. Calls are kept to
what needs judgement: ideas, novelty, authoring and repair, review. Everything that can be
checked mechanically (test lists, mutation, rewards, variation rules) is code, so a model can
never mark its own work as passing.

## 8. Results of the sample run

`runs/click-8.5.1/` (2026-12-02): 12 ideas proposed, none found upstream, 5 selected, 5 accepted,
none dropped, no repair rounds needed. About 10 minutes end to end with 3 tasks in parallel;
12 model calls, $3.48 in total.

| Task | Category | Main file | Feature tests | Mutants killed | nop | oracle |
|---|---|---|---|---|---|---|
| `duration-param-type` | parameter type | `types.py` | 30 | 27/27 | 0.0 | 1.0 |
| `option-conflicts-with` | option behaviour | `core.py` | 17 | 17/18 | 0.0 | 1.0 |
| `group-command-aliases` | command structure | `core.py` | 19 | 22/22 | 0.0 | 1.0 |
| `format-table-helper` | output and formatting | `formatting.py` | 19 | 28/30 | 0.0 | 1.0 |
| `prompt-max-attempts` | prompts and input | `termui.py` | 17 | 18/19 | 0.0 | 1.0 |

`taskfactory revalidate` then redid every check from the recorded candidates with no model call
(`runs/click-8.5.1/revalidation/revalidation.json`): for all 5 tasks the `fail_to_pass` and
`pass_to_pass` lists came out identical, the mutation scores matched, and Harbor again gave nop
0.0 and oracle 1.0.

Every task keeps all 2,434 existing tests passing. Highest wording overlap between two tasks:
0.149. Each solution changes source code plus `CHANGES.md` and the docs, 52 to 116 added lines.

What manual inspection found (left as generated, recorded here rather than fixed by hand):

- `option-conflicts-with`: one surviving mutant (`isinstance(param, Option) and ...` changed to
  `or`) shows that no feature test uses a command that also has an `Argument`.
- `prompt-max-attempts`: one test replaces `click.termui.visible_prompt_func` and `echo` to drive
  `click.prompt` directly. A solver who keeps `prompt`'s existing structure passes it; one who
  rewrites `prompt` to read input another way could fail it without being wrong.
- The other surviving mutants change an error message the requirement does not fix, or a
  constant with no visible effect (equivalent mutants).

### AI solve test

`taskfactory solve` checks the tasks from the solver's side. For each task, a Claude Code agent
gets only `instruction.md` and a fresh copy of click at the base commit (exported with
`git archive`: no history, none of the task's tests or solution, in a temporary folder outside
the factory). Its changes outside `tests/` replace the reference patch in a scratch copy of the
task, and the task's own Harbor verifier grades them, so each score is the Harbor reward for that
agent's work. Every session log is audited: no tool call may name the factory's tasks or
candidates, the task's folder, the original clone (which has upstream history), or a task-only
file (`solution.patch`, `fail_to_pass`, `pass_to_pass`, `grading.json`). The published logs keep
the agent's messages and tool calls and drop everything about the machine and account.

Result (`runs/click-8.5.1/ai-solve/`), 3 models x 5 tasks x 2 attempts:

| Model | Fully solved | Mean reward | Median turns | Agent time | Cost |
|---|---|---|---|---|---|
| claude-opus-5-5 | 10/10 | 1.00 | 7 | 8.3 min | $1.85 |
| claude-sonnet-5-5 | 10/10 | 1.00 | 4.5 | 4.0 min | $0.56 |
| claude-haiku-5-5 | 10/10 | 1.00 | 9.5 | 11.2 min | $0.09 |

No attempt broke an existing test, and the audit found no call that looked at a task's tests or
solution (194 tool calls). What this shows, and what it does not:

- **The requirements are complete and fair.** Every model reached 1.0 from the requirement
  alone, so nothing the tests check is missing from `instruction.md`. This confirms the clarity
  review independently.
- **These five tasks are easy for current models.** They do not separate a small model from a
  large one; the smaller model needs more turns and more time, not more luck. Telling models apart
  needs harder tasks (changes across several modules, behaviour stated at the user level rather
  than rule by rule). The solve test is built to serve as that filter: keep the tasks a small
  model fails and a large one passes.

## 9. Limitations

- Only `pallets/click` is implemented. `profiles.py` has the shape another repository needs
  (Dockerfile template, test runner, source and test paths); zod and jsoncpp would need their own
  outcome recorder for vitest and ctest.
- The novelty check covers the default branch's changelog and commit history, not open pull
  requests.
- The clarity review is a model's judgement. Its findings drive a repair round; remaining
  findings are reported, not hidden.
- Mutation survivors are listed but not classified; some are equivalent mutants.
- The sample tasks are solved by all three models tested (section 8, AI solve test), so they
  measure correctness on clearly specified features rather than separating model strength.
