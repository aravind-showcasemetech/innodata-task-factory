# Walkthrough video: final recording script (Windows, about 6 minutes)

## Setup, once before recording

1. Docker Desktop open, showing "Engine running".
2. Windows Terminal (PowerShell) in the project folder:
   ```powershell
   .venv\Scripts\Activate.ps1
   Remove-Item -Recurse -Force jobs -ErrorAction SilentlyContinue
   ```
3. VS Code open on the project (`code .`). Markdown preview: `Ctrl+Shift+V`.
4. Browser tab open on the GitHub repo page.
5. Zoom terminal and VS Code to about 150% (`Ctrl` + `+`). Windows "Do not disturb" on. Email and
   chat closed.
6. Recorder: Clipchamp → Record & create → Screen. Record each scene as its own clip. Before each
   terminal scene, type `cls`.

## Scene 1: Introduction (20 s)

**Screen:** the GitHub repo page, README at the top.

**Say:**
> Hi, I'm Aravind Nethi. This is my entry for Track 1 of the Innodata AI Hackathon: the Coding
> Task Factory.
>
> It takes a real open-source project, pallets/click at release 8.5.1, and automatically creates
> new feature tasks for testing AI coding systems. Each task is in Harbor's format, and every task
> is checked before it's kept.

## Scene 2: How it works (45 s)

**Screen:** VS Code, `docs/TECHNICAL.md` in preview, section 1 (the diagram and the stage table).
Scroll slowly while you talk.

**Say:**
> Here's how the pipeline works.
>
> First, an AI reads the click code and proposes twelve feature ideas. Any idea that already
> exists upstream is dropped. Then five ideas are picked so that each one is a different kind of
> change, in a different part of the code.
>
> For each idea, a coding agent writes three things: the requirement, the reference solution, and
> the tests.
>
> Then the important part: everything is checked by code, not by the AI. Inside Docker, the new
> tests must fail without the solution and pass with it, and all 2,434 of click's existing tests
> must still pass. Mutation testing breaks the solution on purpose, to prove the tests actually
> catch mistakes. And a separate review checks that the requirement clearly explains everything
> the tests check.
>
> If any check fails, the agent gets the exact error and fixes it. Nothing is fixed by hand.
> Finally, Harbor must score zero without the solution and one with it.

## Scene 3: The pipeline running live (about 60 s)

**Screen:** terminal. Run (use a new folder name for each retake: `runs\demo2`, `runs\demo3`):
```powershell
python scripts\dry_run.py --repo-path ..\click --out runs\demo
```

**Say, right after pressing Enter:**
> Now let's see it run live. To keep this video short, a stand-in replays one hand-written task
> instead of calling the AI. But every check you see is real.

**When "2434 existing tests pass at base" appears:**
> It has built the Docker environment, and all 2,434 existing click tests pass at the starting
> commit.

**While it keeps running:**
> Now it's working out which tests must flip from fail to pass, running mutation testing, and
> running Harbor.

**When "accepted 1/1" appears:**
> And the task is accepted.

## Scene 4: The real AI run (60 s)

**Screen:** VS Code, `runs/click-8.5.1/report.md` in preview, the Tasks table.

**Say:**
> This is the real run with the AI.
>
> Five out of five tasks were accepted: a Duration type for time values like "1h30m", options
> that can't be used together, command aliases, a table formatter, and a limit on wrong answers
> to a prompt.
>
> That's five different kinds of change across four different files. Every task scores zero
> without the solution and one with it. And the tests catch 93 to 100 percent of the deliberately
> broken versions.
>
> The whole run took about ten minutes and cost about three and a half dollars.

**Screen:** open `runs/click-8.5.1/ideas.json` for a few seconds.

**Say:**
> The AI proposed twelve ideas, and the pipeline kept a spare in case a task failed.

## Scene 5: One task up close (60 s)

**Screen:** VS Code, folder `runs/click-8.5.1/tasks/prompt-max-attempts`. Open each file as you
mention it.

**Say:**
> Let's look at one task: the prompt retry limit.

**Open `instruction.md` (preview):**
> This requirement is the only thing the AI being tested gets to see. It spells out the exact
> error messages, the edge cases, and an example.

**Open `solution/solution.patch`:**
> This is the reference solution: the code change, plus the changelog and docs.

**Open `tests/test_feature_prompt_max_attempts.py`:**
> These are the seventeen tests, written with click's own test tools.

**Open `tests/fail_to_pass.json`, then `task.toml`:**
> This file lists the tests that must go from failing to passing. And task.toml records the full
> forty-character starting commit and the license.

## Scene 6: Harbor, live (about 90 s; cut the waiting)

**Screen:** terminal. Run:
```powershell
harbor run -p runs\click-8.5.1\tasks\prompt-max-attempts -a nop -k 1 -o jobs --no-delete -y
```

**Say, after pressing Enter:**
> Now let's check this task with Harbor, the same way the judges will. First, without the
> solution...

**When it finishes, point at `Mean: 0.000`:**
> ...the score is zero. The new feature doesn't exist yet, so its tests fail.

**Run:**
```powershell
harbor run -p runs\click-8.5.1\tasks\prompt-max-attempts -a oracle -k 1 -o jobs --no-delete -y
```

**Say:**
> Now with the reference solution...

**When it finishes, point at `Mean: 1.000`:**
> ...the score is one.

**Run:**
```powershell
Get-ChildItem jobs -Recurse -Filter grading.json | Sort-Object LastWriteTime | Select-Object -Last 1 | Get-Content
```

**Point at the two totals and say:**
> And here are the details: all seventeen feature tests passed, and all 2,434 existing tests
> still pass.

## Scene 7: Evidence and repeatability (40 s)

**Screen:** VS Code, `runs/click-8.5.1/evidence/prompt-max-attempts.json`. Scroll to `"mutation"`.

**Say:**
> Every task comes with evidence. Here, eighteen out of nineteen broken versions of the solution
> were caught. The one that got through only changes an error message the requirement never
> specifies.

**Open `runs/click-8.5.1/revalidation/revalidation.json`:**
> I also re-ran every check from scratch, without the AI. The test lists came out exactly the
> same, and Harbor gave the same scores.

**Terminal, run `pytest tests`:**
> And the pipeline's own unit tests all pass.

## Scene 8: Closing (15 s)

**Screen:** the GitHub repo page, scrolled to "Models and tools" in the README.

**Say:**
> To sum up: the tools are Claude Code for ideas, writing and review; Harbor 0.25 for scoring;
> Docker; and pytest.
>
> The code, all five tasks, and the full evidence are in the repository. Thank you for watching.

## After recording

1. Clipchamp: put the 8 clips in order, trim the waiting in scenes 3 and 6.
2. Export at 1080p.
3. Upload to YouTube as **Unlisted** (or Google Drive, "Anyone with the link can view").
4. Paste the link into the submission.
