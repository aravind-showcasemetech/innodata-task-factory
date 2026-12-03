"""Fast tests for the pipeline's deterministic parts (no Docker, no model)."""

import importlib.util
import json
import tomllib
from pathlib import Path

import pytest

from taskfactory import ideas, mutate, review
from taskfactory.llm import ModelError, parse_json_text
from taskfactory.package import TaskSpec, task_toml
from taskfactory.profiles import CLICK

TEMPLATES = Path(__file__).resolve().parent.parent / "taskfactory" / "templates"


def load_grade():
    spec = importlib.util.spec_from_file_location("grade", TEMPLATES / "tests" / "grade.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.grade


@pytest.mark.parametrize(
    ("outcomes", "reward"),
    [
        ({"f1": "passed", "f2": "passed", "p1": "passed"}, 1.0),
        ({"f1": "passed", "f2": "failed", "p1": "passed"}, 0.5),
        ({"f1": "failed", "f2": "failed", "p1": "passed"}, 0.0),
        ({"f1": "passed", "f2": "passed", "p1": "failed"}, 0.0),  # a regression zeroes it
        ({"f1": "passed", "f2": "passed"}, 0.0),  # a regression test that did not run
        ({}, 0.0),
    ],
)
def test_grade_follows_the_validation_matrix(outcomes, reward):
    result = load_grade()(outcomes, ["f1", "f2"], ["p1"])
    assert result["reward"] == reward


def test_task_toml_records_base_commit_and_license():
    spec = TaskSpec(slug="x", title="A title", instruction="i", solution_patch="p",
                    feature_test_file="test_feature_x.py", feature_test_source="s",
                    fail_to_pass=["a"], pass_to_pass=["b", "c"], tags=["t"])
    data = tomllib.loads(task_toml(CLICK, "a" * 40, "8.5.1", spec))
    assert data["metadata"]["base_commit"] == "a" * 40
    assert data["metadata"]["license"] == "BSD-3-Clause"
    assert data["metadata"]["pass_to_pass_count"] == 2
    assert data["schema_version"] == "1.4"
    with pytest.raises(ValueError):
        task_toml(CLICK, "abc123", "8.5.1", spec)


PATCH = """\
diff --git a/src/click/types.py b/src/click/types.py
--- a/src/click/types.py
+++ b/src/click/types.py
@@ -10,3 +10,5 @@ class Path:
     keep = 1
+    added_one = 2
+    added_two = 3
     keep_again = 4
@@ -40,2 +42,3 @@ def f():
-    old = 1
+    new = 1
+    newer = 2
diff --git a/CHANGES.md b/CHANGES.md
--- a/CHANGES.md
+++ b/CHANGES.md
@@ -1,1 +1,2 @@
+- a change
"""


def test_added_lines_maps_to_patched_line_numbers_in_source_files_only():
    assert mutate.added_lines(PATCH, ("src/click",)) == {"src/click/types.py": [11, 12, 42, 43]}


@pytest.mark.parametrize(
    ("line", "operator", "expected"),
    [
        ("        if x == 1:", "negate-condition", "        if not (x == 1):"),
        ("        if not ok:", "negate-condition", "        if ok:"),
        ("        return value", "return-none", "        return None"),
        ('        raise ValueError("bad value")', "remove-raise", "        pass"),
        ("        y = a and b", "swap 'and'", "        y = a or b"),
    ],
)
def test_line_mutations(line, operator, expected):
    assert (operator, expected) in mutate.line_mutations(line)


def test_docstrings_and_comments_are_not_mutated():
    assert mutate.line_mutations("    # if x == 1:") == []
    source = 'def f():\n    """Docstring with == and and."""\n    return 1\n'
    assert mutate.statement_lines(source) == {1, 3}


def idea(slug, category, primary_file, words):
    return {"slug": slug, "title": words, "summary": words, "category": category,
            "primary_file": primary_file, "behaviours": [words] * 4}


def test_select_keeps_categories_distinct_and_similar_ideas_apart():
    pool = [
        idea("a", "parameter-type", "src/click/types.py", "range type with step increments"),
        idea("b", "parameter-type", "src/click/types.py", "color type parsing hex values"),
        idea("c", "help-and-usage", "src/click/core.py", "range type with step increments"),
        idea("d", "prompts-and-input", "src/click/termui.py", "confirm prompt default answer"),
    ]
    selected, spares, _ = ideas.select(pool, 2)
    assert [i["slug"] for i in selected] == ["a", "d"]
    assert "b" in [s["slug"] for s in spares]  # different wording, same category: a spare
    assert "c" not in [s["slug"] for s in spares]  # same wording as a: never used


def test_static_review_flags_leaks():
    tests = "def test_accepts_json():\n    pass\n"
    patch = "+++ b/src/click/x.py\n" + "".join(
        f"+        value_number_{i} = compute_something_long(argument_{i})\n" for i in range(3))
    instruction = ("See test_feature_demo.py and test_accepts_json.\n" + "".join(
        f"        value_number_{i} = compute_something_long(argument_{i})\n" for i in range(3)))
    problems = review.static_issues(instruction, "test_feature_demo.py", tests, patch)
    assert len(problems) == 3
    assert review.static_issues("A clean requirement.", "test_feature_demo.py", tests,
                                patch) == []


def test_parse_json_text_accepts_fenced_json():
    assert parse_json_text('Here:\n```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ModelError):
        parse_json_text("no json here")


def test_add_worktree_reads_a_relative_path_from_the_current_directory(tmp_path, monkeypatch):
    import subprocess

    from taskfactory.repo import add_worktree, remove_worktree

    repo = tmp_path / "repo"
    repo.mkdir()
    for cmd in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                                 "--allow-empty", "-m", "base"]):
        subprocess.run(["git", "-C", str(repo), *cmd], check=True)
    commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True,
                            capture_output=True, text=True).stdout.strip()
    monkeypatch.chdir(tmp_path)
    wt = add_worktree(repo, Path("out/wt"), commit)
    assert wt == tmp_path / "out" / "wt"
    assert (tmp_path / "out" / "wt" / ".git").exists()
    assert not (repo / "out").exists()
    remove_worktree(repo, Path("out/wt"))
    assert not wt.exists()


def test_agent_test_command_uses_forward_slashes_and_quotes():
    from taskfactory.author import pytest_command

    cmd = pytest_command(CLICK)
    assert cmd.startswith('PYTHONPATH=src "') and cmd.endswith('" -m pytest')
    assert "\\" not in cmd


def test_every_file_and_subprocess_call_states_its_encoding():
    """On Windows the default encoding is the ANSI code page (cp1252) and text writes use CRLF;
    both break patches and click's UTF-8 sources. Every call must say UTF-8 (and LF on write)."""
    import ast

    root = Path(__file__).resolve().parent.parent
    problems = []
    for path in [*root.glob("taskfactory/*.py"), *root.glob("scripts/*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            keys = {k.arg for k in node.keywords}
            where = f"{path.name}:{node.lineno} {name}"
            builtin_open = isinstance(node.func, ast.Name) and node.func.id == "open"
            if (name in ("read_text", "NamedTemporaryFile") or builtin_open) \
                    and "encoding" not in keys:
                problems.append(where)
            if name == "write_text" and not {"encoding", "newline"} <= keys:
                problems.append(where)
            if name == "run" and any(k.arg == "text" for k in node.keywords) \
                    and "encoding" not in keys:
                problems.append(where)
    assert problems == []


def _raw_session(ws):
    return "\n".join(json.dumps(e) for e in [
        {"type": "system", "subtype": "init", "slash_commands": ["private-skill"],
         "cwd": f"{ws}/repo"},
        {"type": "system", "subtype": "hook_response", "output": "/root/.claude/plugins/x"},
        {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}},
        {"type": "assistant", "message": {"model": "m", "content": [
            {"type": "thinking", "thinking": "secret thoughts"},
            {"type": "tool_use", "name": "Bash",
             "input": {"command": f"cd {ws}/repo && cat /tmp/claude-0/abc/scratchpad/t.py"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
        {"type": "result", "subtype": "success", "num_turns": 2, "total_cost_usd": 0.01,
         "modelUsage": {"m": {}}, "session_id": "s"},
    ])


def test_sanitize_transcript_keeps_the_work_and_drops_the_machine(tmp_path):
    from taskfactory.solve import sanitize_transcript

    ws = tmp_path / "attempt"
    clean = sanitize_transcript(_raw_session(ws.as_posix()), ws)
    for private in ("private-skill", "/root/.claude", "rate_limit", "secret thoughts",
                    "/tmp/claude-0", ws.as_posix(), "session_id"):
        assert private not in clean
    events = [json.loads(line) for line in clean.splitlines()]
    assert [e["type"] for e in events] == ["assistant", "user", "result"]
    assert "cd <workspace> && cat <agent-scratch>" in events[0]["content"][0]["input"]["command"]


def test_audit_reads_raw_and_cleaned_logs_and_flags_task_files(tmp_path):
    from taskfactory.solve import audit, sanitize_transcript

    ws = tmp_path / "attempt"
    factory = tmp_path / "factory"
    raw = _raw_session(ws.as_posix()).replace(
        "&& cat", f"&& cat {factory}/runs/x/tasks/t/solution/solution.patch &&")
    raw_file, clean_file = tmp_path / "raw.jsonl", tmp_path / "clean.jsonl"
    raw_file.write_text(raw, encoding="utf-8")
    clean_file.write_text(sanitize_transcript(raw, ws), encoding="utf-8")
    for f in (raw_file, clean_file):
        result = audit(f, ws, [factory])
        assert result["tool_calls"] == 1
        assert result["flagged"] and "solution.patch" in result["flagged"][0]["matched"]
