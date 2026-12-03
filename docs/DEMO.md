# Walkthrough video: recording guide (Windows, about 6 minutes)

## Before you record (15 minutes)

1. Open **Docker Desktop** and wait for "Engine running".
2. Open **Windows Terminal** (PowerShell) in the project folder, then:
   ```powershell
   .venv\Scripts\Activate.ps1
   git pull
   ```
3. Warm up once, so nothing downloads on camera (about 2 minutes):
   ```powershell
   python scripts\dry_run.py --repo-path ..\click --out runs\warmup
   ```
4. Open the project in **VS Code** (`code .`). Markdown files look best in preview (`Ctrl+Shift+V`).
5. Make text big: terminal and VS Code at about 150% (`Ctrl` + `+`). Turn on Windows "Do not
   disturb" so no notifications pop up. Close email, chat and anything personal.
6. Run `cls` in the terminal before each scene.

**Recording tool:** Clipchamp (built into Windows 11): *Record & create* → *Screen*, or OBS
Studio. Record **each scene as its own clip**; retakes are easy and you can cut the waiting.
Join the clips, export at 1080p, upload to YouTube as **Unlisted** (or Google Drive with "Anyone
with the link can view") and put the link in the submission.

## Scene 1: Who and what (20 s)

**Show:** the GitHub repo page (README at the top).

**Say:** "Hi, I'm Aravind Nethi. This is my Track 1 entry for the Innodata AI Hackathon: a Coding
Task Factory. It reads a real repository, pallets/click at release 8.5.1, and automatically
produces feature-development tasks in Harbor's format, each one checked before it is kept."

## Scene 2: How it works (45 s)

**Show:** `docs/TECHNICAL.md`, section 1 (the diagram and the stage table). Scroll slowly.

**Say:** "An AI proposes feature ideas from the code. Ideas already done upstream are dropped,
and five are picked so they differ in kind and in which file they change. A coding agent writes
the requirement, the reference code and the tests. Then everything is checked by code, not by the
AI: in Docker, the new tests must fail without the solution and pass with it, and all 2,434
existing click tests must still pass. Mutation testing breaks the solution on purpose to prove the
tests catch it. A separate review checks the requirement explains everything the tests check. If
anything fails, the agent gets the exact error and repairs it. Finally, Harbor must give 0 without
the solution and 1 with it."

## Scene 3: The pipeline running, live (60 to 90 s, cut the waiting)

**Run:**
```powershell
python scripts\dry_run.py --repo-path ..\click --out runs\demo
```

**Say while it runs:** "This is the whole pipeline running live. To keep the video short, a
stand-in replays one hand-written task instead of calling the AI, but every check is real: the
Docker environment, the 2,434 existing tests, the test lists, mutation testing, and Harbor."

**Point at:** "2434 existing tests pass at base", then the last line `accepted 1/1`.

## Scene 4: The real AI run (60 s)

**Show:** `runs/click-8.5.1/report.md` in preview.

**Say:** "This is the real run with the AI. Five of five tasks accepted: a Duration parameter
type, conflicting options, command aliases, a table formatter, and a retry limit for prompts.
Five different kinds of change across four files. Every task scores 0 without the solution and 1
with it in Harbor, and the tests catch 93 to 100 percent of the broken versions. The whole run took
about ten minutes and three and a half dollars."

**Then show:** `runs/click-8.5.1/ideas.json`, collapsed in VS Code, briefly: "It proposed twelve
ideas and kept a spare in case a task failed."

## Scene 5: One task up close (60 s)

**Show** these files in `runs/click-8.5.1/tasks/prompt-max-attempts/`, one after another:

1. `instruction.md` (preview): "This is all the AI being tested sees: the requirement, with exact
   messages, edge cases and an example."
2. `solution/solution.patch`: "The reference solution: code, changelog and docs."
3. `tests/test_feature_prompt_max_attempts.py`: "Seventeen tests through click's own test runner."
4. `tests/fail_to_pass.json` and `task.toml`: "The feature tests that must flip from fail to pass,
   and the metadata with the full forty-character base commit and the license."

## Scene 6: Harbor, live (90 s, cut the waiting)

**Run:**
```powershell
harbor run -p runs\click-8.5.1\tasks\prompt-max-attempts -a nop -k 1 -o jobs --no-delete -y
```
**Point at** `Mean: 0.000` and `Reward 0.0`. **Say:** "Without the solution: zero."

**Run:**
```powershell
harbor run -p runs\click-8.5.1\tasks\prompt-max-attempts -a oracle -k 1 -o jobs --no-delete -y
```
**Point at** `Mean: 1.000` and `Reward 1.0`. **Say:** "With the reference solution: one."

**Run:**
```powershell
Get-ChildItem jobs -Recurse -Filter grading.json | Sort-Object LastWriteTime | Select-Object -Last 1 | Get-Content
```
**Say:** "All 17 feature tests passed and all 2,434 existing tests still pass."

## Scene 7: Evidence and repeatability (40 s)

**Show:** `runs/click-8.5.1/evidence/prompt-max-attempts.json`, the `mutation` part: "18 of 19
broken versions were caught. The one left only changes an error message the requirement never
fixes."

**Then show:** `runs/click-8.5.1/revalidation/revalidation.json`: "I re-ran every check from
scratch with no AI at all. The test lists came out identical and Harbor gave the same scores."

**Then run:**
```powershell
pytest tests
```
"And the pipeline's own unit tests pass."

## Scene 8: Close (15 s)

**Show:** the README section "Models and tools".

**Say:** "Models and tools: Claude Code for ideas, writing and review; Harbor 0.25; Docker; and
pytest. The code, all five tasks and the full evidence are in the repository. Thank you."
