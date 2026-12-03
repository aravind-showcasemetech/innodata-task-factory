"""The one place the pipeline calls a model: Claude Code in headless mode (`claude -p`).

Claude Code is used for two kinds of call:
- ask_json: a question answered as JSON matching a schema (ideas, novelty, review), optionally
  with read-only tools so the model can look at the repository;
- run_agent: a coding agent that edits a working copy and runs its tests (authoring, repair).

Authentication is Claude Code's own: a logged-in Claude Code subscription, or ANTHROPIC_API_KEY in
the environment. The model is chosen with TASKFACTORY_MODEL (Claude Code's default when unset).
Every call's cost and turn count is recorded for the run report.
"""

import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

READ_TOOLS = ["Read", "Glob", "Grep"]
EDIT_TOOLS = ["Read", "Glob", "Grep", "Edit", "Write", "Bash"]


class ModelError(Exception):
    pass


@dataclass
class CallRecord:
    stage: str
    seconds: float
    cost_usd: float | None
    turns: int | None
    ok: bool
    models: list[str] = field(default_factory=list)


@dataclass
class ClaudeCode:
    model: str | None = field(default_factory=lambda: os.environ.get("TASKFACTORY_MODEL") or None)
    binary: str = field(default_factory=lambda: os.environ.get("CLAUDE_BIN", "claude"))
    max_budget_usd: float | None = field(
        default_factory=lambda: float(os.environ["TASKFACTORY_MAX_BUDGET_USD"])
        if os.environ.get("TASKFACTORY_MAX_BUDGET_USD") else None
    )
    calls: list[CallRecord] = field(default_factory=list)

    def check_available(self) -> None:
        if not shutil.which(self.binary):
            raise SystemExit(
                f"'{self.binary}' not found. Install Claude Code (npm install -g "
                "@anthropic-ai/claude-code) and log in, or set ANTHROPIC_API_KEY."
            )

    def _run(self, stage: str, prompt: str, cwd: Path, tools: list[str], timeout: int,
             schema: dict | None = None, system: str | None = None,
             transcript: Path | None = None) -> dict:
        """transcript: also save every event of the session (tool calls included) as JSON
        lines, for auditing what the model did."""
        # The full path also finds claude.cmd on Windows, which a bare name does not.
        binary = shutil.which(self.binary) or self.binary
        output = ["--output-format", "stream-json", "--verbose"] if transcript else \
            ["--output-format", "json"]
        cmd = [binary, "-p", *output, "--no-session-persistence",
               "--strict-mcp-config", "--permission-mode", "dontAsk",
               "--tools", ",".join(tools)]
        if tools:
            cmd += ["--allowedTools", *tools]
        if self.model:
            cmd += ["--model", self.model]
        if self.max_budget_usd:
            cmd += ["--max-budget-usd", str(self.max_budget_usd)]
        if schema is not None:
            cmd += ["--json-schema", json.dumps(schema)]
        if system:
            cmd += ["--append-system-prompt", system]
        started = time.monotonic()
        try:
            # CLAUDECODE marks a parent Claude Code session; the pipeline's calls are separate.
            env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
            proc = subprocess.run(cmd, input=prompt, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=timeout, env=env)
        except subprocess.TimeoutExpired as exc:
            self.calls.append(CallRecord(stage, round(time.monotonic() - started, 1), None, None,
                                         False))
            raise ModelError(f"{stage}: Claude Code timed out after {timeout}s") from exc
        seconds = round(time.monotonic() - started, 1)
        try:
            if transcript:
                transcript.parent.mkdir(parents=True, exist_ok=True)
                transcript.write_text(proc.stdout, encoding="utf-8", newline="\n")
                events = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
                out = next(e for e in reversed(events) if e.get("type") == "result")
            else:
                out = json.loads(proc.stdout)
        except (ValueError, StopIteration) as exc:
            self.calls.append(CallRecord(stage, seconds, None, None, False))
            raise ModelError(f"{stage}: Claude Code returned no JSON (exit {proc.returncode}): "
                             f"{(proc.stderr or proc.stdout)[-1500:]}") from exc
        ok = not out.get("is_error") and out.get("subtype", "success") == "success"
        self.calls.append(CallRecord(stage, seconds, out.get("total_cost_usd"),
                                     out.get("num_turns"), ok,
                                     sorted((out.get("modelUsage") or {}).keys())))
        log.info("%s: %ss, %s turns, $%s", stage, seconds, out.get("num_turns"),
                 out.get("total_cost_usd"))
        if not ok:
            raise ModelError(f"{stage}: {out.get('subtype')}: {str(out.get('result'))[-1500:]}")
        return out

    def ask_json(self, stage: str, prompt: str, schema: dict, cwd: Path,
                 read_repo: bool = False, timeout: int = 900) -> dict:
        out = self._run(stage, prompt, cwd, READ_TOOLS if read_repo else [], timeout,
                        schema=schema)
        structured = out.get("structured_output")
        if isinstance(structured, dict):
            return structured
        return parse_json_text(str(out.get("result", "")))

    def run_agent(self, stage: str, prompt: str, cwd: Path, timeout: int = 2400,
                  system: str | None = None, transcript: Path | None = None) -> str:
        out = self._run(stage, prompt, cwd, EDIT_TOOLS, timeout, system=system,
                        transcript=transcript)
        return str(out.get("result", ""))

    def usage(self) -> dict:
        costs = [c.cost_usd for c in self.calls if c.cost_usd is not None]
        served = sorted({m for c in self.calls for m in c.models})
        return {
            "model": self.model or "Claude Code default",
            "models_served": served,
            "calls": len(self.calls),
            "failed_calls": sum(not c.ok for c in self.calls),
            "seconds": round(sum(c.seconds for c in self.calls), 1),
            "cost_usd": round(sum(costs), 4) if costs else None,
            "by_stage": [c.__dict__ for c in self.calls],
        }


def parse_json_text(text: str) -> dict:
    """Parse a JSON object from model text, allowing a ```json fence around it."""
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    candidate = fenced.group(1) if fenced else text[text.find("{"): text.rfind("}") + 1]
    try:
        value = json.loads(candidate)
    except ValueError as exc:
        raise ModelError(f"model answer is not JSON: {text[:500]}") from exc
    if not isinstance(value, dict):
        raise ModelError("model answer is not a JSON object")
    return value
