"""AI solve test: can a coding agent solve each task from its requirement alone?

For each task, model and attempt:

1. A fresh workspace holds the repository at the task's base commit, exported with `git archive`:
   no history, and none of the task's tests or reference solution.
2. A Claude Code agent gets the task's `instruction.md` (plus the command that runs the
   repository's existing tests) and edits the workspace until it stops.
3. Its changes, except anything under `tests/`, become a patch. The patch replaces the reference
   solution in a scratch copy of the task, and Harbor's oracle runner applies it; the task's own
   unchanged verifier (`tests/test.sh`) grades it. The score is what Harbor gives that patch.
4. The agent's session log is audited: no tool call may name the factory's folder (tasks,
   candidates, evidence), the task's folder, or the original clone (which has upstream history),
   or the task's solution and test-list files. The agent's own scratch folder is excluded.

The result shows whether each task is solvable from its requirement, and how hard it is.
"""

import json
import logging
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from .author import pytest_command
from .llm import ClaudeCode, ModelError
from .profiles import RepoProfile
from .validate import copy_verifier_logs, harbor_run

log = logging.getLogger(__name__)

SOLVE_PROMPT = """\
You are working in a Python repository ({repo} at release {base_ref}) in the current directory.
Implement the change described in the requirement below by editing the repository's code. Hidden
tests will check your work against the requirement, together with the repository's existing tests.
You may add tests of your own. Run the existing tests with:
    {pytest} tests -q -p no:cacheprovider
When the implementation is complete, stop.

<requirement>
{instruction}
</requirement>
"""

FACTORY_ROOT = Path(__file__).resolve().parent.parent
# File names that only exist in a task package or a run folder, never in the workspace.
FORBIDDEN_NAMES = ["solution.patch", "fail_to_pass", "pass_to_pass", "grading.json"]


def make_workspace(repo: Path, commit: str, dest: Path) -> Path:
    """The repository at `commit`, without history, as a fresh one-commit git repository
    (so the agent's changes can be diffed)."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    archive = subprocess.run(["git", "-C", str(repo), "archive", commit], check=True,
                             capture_output=True).stdout
    with tarfile.open(fileobj=BytesIO(archive)) as tar:
        tar.extractall(dest, filter="data")
    git = ["git", "-C", str(dest), "-c", "user.name=solver", "-c", "user.email=solver@localhost"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "base"]):
        subprocess.run(git + args, check=True, capture_output=True)
    return dest


def workspace_patch(ws: Path) -> str:
    """The agent's changes as a patch, leaving out tests/ (the task's verifier owns tests)."""
    subprocess.run(["git", "-C", str(ws), "add", "-A", "--intent-to-add"], capture_output=True)
    out = subprocess.run(["git", "-C", str(ws), "diff", "--no-color", "HEAD", "--", ".",
                          ":(exclude)tests"], capture_output=True, text=True, encoding="utf-8",
                         errors="replace", check=True)
    return out.stdout


def audit(transcript: Path, own_dir: Path, forbidden_paths: list[Path]) -> dict:
    """Tool calls in the session log that name the factory, the task, the original clone, or a
    task-only file. Paths inside `own_dir` (the attempt's workspace and scratch) are allowed."""
    calls, flagged = 0, []
    own = own_dir.resolve().as_posix()
    paths = [p.resolve().as_posix() for p in forbidden_paths]
    for line in transcript.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        # raw stream-json keeps content under "message"; a cleaned log keeps it at the top
        content = ((event.get("message") or {}).get("content") or event.get("content")) \
            if event.get("type") == "assistant" else None
        for item in content if isinstance(content, list) else []:
            if item.get("type") != "tool_use":
                continue
            calls += 1
            # Our test command names our own Python, and the agent may use its own folder.
            text = json.dumps(item.get("input", {})).replace("\\/", "/")
            text = text.replace(Path(sys.executable).as_posix(), "<python>").replace(own, "<own>")
            hits = [p for p in paths if p in text] + [m for m in FORBIDDEN_NAMES if m in text]
            if hits:
                flagged.append({"tool": item.get("name"), "matched": hits, "input": text[:300]})
    return {"tool_calls": calls, "flagged": flagged}


_SCRATCH = re.compile(r"/tmp/claude-0/[^\\s\"'`]*")
_CLAUDE_CONFIG = re.compile(r"/root/\\.claude[^\\s\"'`]*")


def sanitize_transcript(raw: str, own_dir: Path) -> str:
    """The part of a session log worth publishing: the agent's messages, its tool calls with
    their inputs, tool results (capped), and the final cost/turns summary. Everything about the
    machine or the account (installed skills and plugins, hooks, rate limits, streaming events)
    is dropped, and local paths become placeholders."""
    own = own_dir.resolve().as_posix()
    keep = []
    for line in raw.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        kind = e.get("type")
        if kind == "assistant":
            items = []
            for item in (e.get("message") or {}).get("content") or []:
                if item.get("type") == "text":
                    items.append({"type": "text", "text": item.get("text", "")})
                elif item.get("type") == "tool_use":
                    items.append({"type": "tool_use", "name": item.get("name"),
                                  "input": item.get("input", {})})
            if items:
                keep.append({"type": "assistant", "model": (e.get("message") or {}).get("model"),
                             "content": items})
        elif kind == "user":
            items = []
            for item in (e.get("message") or {}).get("content") or []:
                if isinstance(item, dict) and item.get("type") == "tool_result":
                    content = item.get("content")
                    if isinstance(content, list):
                        content = "\n".join(c.get("text", "") for c in content
                                            if isinstance(c, dict))
                    items.append({"type": "tool_result", "content": str(content)[:4000]})
            if items:
                keep.append({"type": "user", "content": items})
        elif kind == "result":
            keep.append({"type": "result", **{k: e.get(k) for k in (
                "subtype", "is_error", "num_turns", "duration_ms", "total_cost_usd", "result")},
                "models": sorted((e.get("modelUsage") or {}).keys())})
    text = "\n".join(json.dumps(k, ensure_ascii=False) for k in keep) + "\n"
    text = text.replace(own + "/repo", "<workspace>").replace(own, "<attempt-dir>")
    text = text.replace(Path(sys.executable).as_posix(), "<python>")
    text = _SCRATCH.sub("<agent-scratch>", text)
    return _CLAUDE_CONFIG.sub("<claude-config>", text)


def solve_one(task_dir: Path, repo: Path, profile: RepoProfile, model: str | None,
              attempt: int, out: Path) -> dict:
    meta = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))["metadata"]
    label = model or "default"
    name = f"{task_dir.name}__{label}__a{attempt}"
    # Outside the factory's folder, so nothing of the factory is a few directories up.
    work = Path(tempfile.mkdtemp(prefix=f"taskfactory-solve-{name}-"))
    record = {"task": task_dir.name, "model": label, "attempt": attempt, "reward": None}
    started = time.monotonic()
    llm = ClaudeCode(model=model)
    try:
        ws = make_workspace(repo, meta["base_commit"], work / "repo")
        prompt = SOLVE_PROMPT.format(
            repo=profile.repo, base_ref=meta.get("base_ref", ""), pytest=pytest_command(profile),
            instruction=(task_dir / "instruction.md").read_text(encoding="utf-8"))
        raw = work / "session.jsonl"
        llm.run_agent(f"solve:{name}", prompt, cwd=ws, timeout=2400, transcript=raw)
        record["audit"] = audit(raw, work, [FACTORY_ROOT, task_dir, repo])
        (out / "transcripts").mkdir(parents=True, exist_ok=True)
        (out / "transcripts" / f"{name}.jsonl").write_text(
            sanitize_transcript(raw.read_text(encoding="utf-8"), work), encoding="utf-8",
            newline="\n")
        patch = workspace_patch(ws)
        (out / "patches").mkdir(parents=True, exist_ok=True)
        (out / "patches" / f"{name}.patch").write_text(patch, encoding="utf-8", newline="\n")
        record["patch_lines"] = sum(1 for line in patch.splitlines()
                                    if line.startswith(("+", "-"))
                                    and not line.startswith(("+++", "---")))
        record["files_changed"] = re.findall(r"^\+\+\+ b/(\S+)", patch, re.M)
        if not patch.strip():
            record.update(reward=0.0, note="the agent changed nothing outside tests/")
        else:
            graded = work / "task"
            shutil.copytree(task_dir, graded)
            (graded / "solution" / "solution.patch").write_text(patch, encoding="utf-8",
                                                                 newline="\n")
            run = harbor_run(graded, "oracle", out / "harbor-jobs" / name)
            copy_verifier_logs(run, out / "verifier" / name)
            record.update(reward=run["reward"], grading=run["grading"],
                          harbor_exit=run["exit_code"])
    except (ModelError, subprocess.CalledProcessError) as exc:
        record["error"] = str(exc)[:1500]
    finally:
        call = llm.calls[-1] if llm.calls else None
        record.update(seconds=round(time.monotonic() - started, 1),
                      agent_seconds=call.seconds if call else None,
                      cost_usd=call.cost_usd if call else None,
                      turns=call.turns if call else None,
                      served_model=", ".join(call.models) if call and call.models else None)
        shutil.rmtree(work, ignore_errors=True)
    log.info("%s: reward %s in %ss ($%s)", name, record["reward"], record["seconds"],
             record["cost_usd"])
    return record


def run_solve(task_dirs: list[Path], repo: Path, profile: RepoProfile, models: list[str | None],
              attempts: int, out: Path, jobs: int = 3) -> list[dict]:
    out.mkdir(parents=True, exist_ok=True)
    plan = [(t, m, a) for m in models for t in task_dirs for a in range(1, attempts + 1)]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(lambda p: solve_one(p[0], repo, profile, p[1], p[2], out), plan))
    (out / "solve-results.json").write_text(json.dumps(results, indent=2, default=str),
                                            encoding="utf-8", newline="\n")
    (out / "solve-report.md").write_text(report(results), encoding="utf-8", newline="\n")
    return results


def reaudit(out: Path, repo: Path, task_root: Path, work_root: Path | None = None) -> list[dict]:
    """Re-check a finished run's session logs with the current audit and rewrite its report.
    work_root: where that run's workspaces were (older runs kept them in out/work)."""
    results = json.loads((out / "solve-results.json").read_text(encoding="utf-8"))
    for r in results:
        name = f"{r['task']}__{r['model']}__a{r['attempt']}"
        own = (work_root or out / "work") / name
        transcript = out / "transcripts" / f"{name}.jsonl"
        if transcript.exists():
            r["audit"] = audit(transcript, own, [FACTORY_ROOT / "runs" / task_root.parent.name
                                                 / "tasks", FACTORY_ROOT / "runs" /
                                                 task_root.parent.name / "candidates",
                                                 task_root / r["task"], repo])
            raw = transcript.read_text(encoding="utf-8")
            if '"subtype": "init"' in raw or '"subtype":"init"' in raw:  # not sanitized yet
                transcript.write_text(sanitize_transcript(raw, own), encoding="utf-8",
                                      newline="\n")
    (out / "solve-results.json").write_text(json.dumps(results, indent=2, default=str),
                                            encoding="utf-8", newline="\n")
    (out / "solve-report.md").write_text(report(results), encoding="utf-8", newline="\n")
    return results


def report(results: list[dict]) -> str:
    models = sorted({r["model"] for r in results})
    tasks = sorted({r["task"] for r in results})
    lines = ["# AI solve test", "",
             "A Claude Code agent got only each task's `instruction.md` and a clean copy of the "
             "repository at the base commit (no history, no tests or solution of the task). Its "
             "changes were graded by the task's own Harbor verifier, so each score is the Harbor "
             "reward for that agent's patch.", ""]
    head = "| Task | " + " | ".join(models) + " |"
    lines += [head, "|---|" + "---|" * len(models)]
    for t in tasks:
        cells = []
        for m in models:
            rs = [r for r in results if r["task"] == t and r["model"] == m]
            cells.append(", ".join(_cell(r) for r in rs))
        lines.append(f"| `{t}` | " + " | ".join(cells) + " |")
    lines += ["", "| Model | Served as | Tasks fully solved | Mean reward | Agent time | Cost |",
              "|---|---|---|---|---|---|"]
    for m in models:
        rs = [r for r in results if r["model"] == m]
        rewards = [r["reward"] or 0.0 for r in rs]
        solved = sum(1 for x in rewards if x == 1.0)
        cost = sum(r["cost_usd"] or 0 for r in rs)
        secs = sum(r["agent_seconds"] or 0 for r in rs)
        served = ", ".join(sorted({r["served_model"] for r in rs if r.get("served_model")}))
        lines.append(f"| {m} | {served} | {solved}/{len(rs)} | "
                     f"{sum(rewards) / len(rs):.2f} | {secs / 60:.1f} min | ${cost:.2f} |")
    flagged = [r for r in results if (r.get("audit") or {}).get("flagged")]
    calls = sum((r.get("audit") or {}).get("tool_calls", 0) for r in results)
    lines += ["", f"Audit: {calls} tool calls checked. Attempts with a call that named the "
              "factory's tasks or candidates, the task's folder, the original clone, or a "
              f"task-only file (solution.patch, fail_to_pass, pass_to_pass, grading.json): "
              f"{len(flagged) or 'none'}.", ""]
    errors = [r for r in results if r.get("error")]
    if errors:
        lines += ["Errors:", *[f"- `{r['task']}` ({r['model']}): {r['error'][:200]}"
                               for r in errors], ""]
    lines.append("Per attempt: `solve-results.json` (grading detail), `patches/`, "
                 "`verifier/` (Harbor verifier logs), `transcripts/` (full agent sessions).")
    return "\n".join(lines) + "\n"


def _cell(r: dict) -> str:
    if r.get("error"):
        return "error"
    g = r.get("grading") or {}
    f2p = g.get("fail_to_pass") or {}
    p2p = g.get("pass_to_pass") or {}
    detail = (f" ({f2p.get('passed')}/{f2p.get('total')} feature"
              + ("" if not p2p.get("failing") else f", {len(p2p['failing'])} regressions")
              + ")") if g else ""
    return f"{r['reward']}{detail}"
