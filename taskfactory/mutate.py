"""Mutation testing of a task's feature tests: break the reference solution on purpose and check
the tests notice.

Mutants are made only on the lines the solution adds (the new behaviour). Each mutant is a full
solution patch with one small change: a flipped comparison or boolean, a negated condition, a
removed `raise`, a changed return value, constant or message. A mutant is "killed" when at least
one feature test fails on it. Some surviving mutants may be equivalent (behave the same); they are
listed in the report for inspection.
"""

import ast
import json
import logging
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .profiles import RepoProfile
from .repo import add_worktree, diff_against_base, git, remove_worktree

log = logging.getLogger(__name__)

SWAPS = [
    (" == ", " != "), (" != ", " == "), (" <= ", " > "), (" >= ", " < "),
    (" < ", " >= "), (" > ", " <= "), (" and ", " or "), (" or ", " and "),
    (" is None", " is not None"), (" is not None", " is None"),
    (" not in ", " in "), ("True", "False"), ("False", "True"),
]
_SKIP_PREFIXES = ("#", "def ", "class ", "@", '"""', "'''", "import ", "from ", "else:", "try:",
                  "finally:", "except", "...", ")", "]", "}")


@dataclass
class Mutant:
    id: int
    file: str
    line: int
    operator: str
    original: str
    mutated: str
    patch: str = ""


def added_lines(patch: str, source_dirs: tuple[str, ...]) -> dict[str, list[int]]:
    """{file: [line numbers in the patched file]} for lines the patch adds in source files."""
    result: dict[str, list[int]] = {}
    current, new_line = None, 0
    for line in patch.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
            current = path if path and path.endswith(".py") and path.startswith(source_dirs) else None
            continue
        m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if m:
            new_line = int(m.group(1))
            continue
        if current is None or line.startswith(("---", "diff ", "index ")):
            continue
        if line.startswith("+"):
            result.setdefault(current, []).append(new_line)
            new_line += 1
        elif line.startswith("-"):
            continue
        else:
            new_line += 1
    return result


def statement_lines(source: str) -> set[int]:
    """Lines where a statement starts, leaving out docstrings and other bare string literals,
    so mutants change code rather than text that cannot affect behaviour."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    return {
        node.lineno for node in ast.walk(tree)
        if isinstance(node, ast.stmt)
        and not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))
    }


def line_mutations(text: str) -> list[tuple[str, str]]:
    """(operator, mutated line) candidates for one source line."""
    stripped = text.strip()
    if not stripped or stripped.startswith(_SKIP_PREFIXES):
        return []
    indent = text[: len(text) - len(text.lstrip())]
    out: list[tuple[str, str]] = []
    if stripped.startswith("raise ") and stripped.endswith(")") and stripped.count("(") == stripped.count(")"):
        out.append(("remove-raise", f"{indent}pass"))
    m = re.match(r"(if|elif|while) (.+):$", stripped)
    if m:
        cond = m.group(2)
        if cond.startswith("not "):
            out.append(("negate-condition", f"{indent}{m.group(1)} {cond[4:]}:"))
        else:
            out.append(("negate-condition", f"{indent}{m.group(1)} not ({cond}):"))
    m = re.match(r"return (.+)$", stripped)
    if m and m.group(1) not in ("None",):
        out.append(("return-none", f"{indent}return None"))
    for old, new in SWAPS:
        if old in text:
            out.append((f"swap '{old.strip()}'", text.replace(old, new, 1)))
            break
    m = re.search(r"(?<![\w.])(\d+)(?![\w.])", stripped)
    if m and not stripped.startswith(("raise ", "return ")):
        n = int(m.group(1))
        out.append(("change-constant", text.replace(m.group(0), str(n + 1), 1)))
    m = re.search(r'(["\'])([^"\'{}]{6,})\1', stripped)
    if m:
        out.append(("change-message", text.replace(m.group(0), f"{m.group(1)}{m.group(2)}!"
                                                   f"{m.group(1)}", 1)))
    if re.match(r"[\w.\[\]]+(\s*[+\-*/]?=\s*|\()", stripped) and not stripped.endswith(("(", ",", "[", "{")):
        out.append(("delete-statement", f"{indent}pass"))
    return out


def make_mutants(repo: Path, profile: RepoProfile, commit: str, patch: str, work_root: Path,
                 limit: int = 30) -> list[Mutant]:
    """Build mutant patches in a scratch working copy with the solution applied."""
    worktree = add_worktree(repo, work_root / "mutants-worktree", commit)
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False, encoding="utf-8",
                                         newline="\n") as f:
            f.write(patch)
        git(worktree, "apply", "--whitespace=nowarn", f.name)
        Path(f.name).unlink()
        targets = added_lines(patch, profile.source_dirs)
        candidates: list[Mutant] = []
        for rel, numbers in targets.items():
            path = worktree / rel
            text = path.read_text(encoding="utf-8")
            lines = text.splitlines(keepends=True)
            starts = statement_lines(text)
            for number in numbers:
                if number not in starts:
                    continue
                original = lines[number - 1].rstrip("\n")
                for operator, mutated in line_mutations(original):
                    if mutated == original:
                        continue
                    new_lines = list(lines)
                    new_lines[number - 1] = mutated + "\n"
                    try:
                        ast.parse("".join(new_lines))
                    except SyntaxError:
                        continue
                    candidates.append(Mutant(len(candidates), rel, number, operator, original,
                                             mutated))
        chosen = _spread(candidates, limit)
        paths = list(profile.source_dirs + profile.docs_paths)
        for mutant in chosen:
            path = worktree / mutant.file
            original_text = path.read_text(encoding="utf-8")
            lines = original_text.splitlines(keepends=True)
            lines[mutant.line - 1] = mutant.mutated + "\n"
            path.write_text("".join(lines), encoding="utf-8", newline="\n")
            mutant.patch = diff_against_base(worktree, commit, paths)
            path.write_text(original_text, encoding="utf-8", newline="\n")
        return chosen
    finally:
        remove_worktree(repo, worktree)


def _spread(items: list[Mutant], limit: int) -> list[Mutant]:
    """Up to `limit` mutants, spread evenly over the solution, renumbered."""
    if len(items) > limit:
        step = len(items) / limit
        items = [items[int(i * step)] for i in range(limit)]
    for i, item in enumerate(items):
        item.id = i
    return items


def run_mutants(image: str, mutants: list[Mutant], feature_file: str, feature_source: str,
                fail_to_pass: list[str], timeout: int = 1800) -> dict:
    """Run the feature tests against every mutant in one container. Returns the score."""
    if not mutants:
        return {"total": 0, "killed": 0, "score": None, "survived": [], "invalid": 0}
    plugin = (Path(__file__).parent / "templates" / "tests" / "outcomes.py").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "plugin").mkdir()
        (work / "plugin" / "outcomes.py").write_text(plugin, encoding="utf-8", newline="\n")
        (work / feature_file).write_text(feature_source, encoding="utf-8", newline="\n")
        (work / "mutants").mkdir()
        (work / "out").mkdir()
        for m in mutants:
            (work / "mutants" / f"{m.id}.patch").write_text(m.patch, encoding="utf-8", newline="\n")
        script = f"""
cd /app
for p in /work/mutants/*.patch; do
  n=$(basename "$p" .patch)
  git checkout -q task-base -- . && git clean -fdq
  # Stale bytecode could hide a mutant of the same size written within the same second.
  find . -name __pycache__ -prune -exec rm -rf {{}} +
  if ! git apply --whitespace=nowarn "$p" 2>/dev/null; then echo '{{"<patch>": "error"}}' > /work/out/$n.json; continue; fi
  cp /work/{feature_file} tests/{feature_file}
  PYTHONDONTWRITEBYTECODE=1 OUTCOMES_PATH=/work/out/$n.json PYTHONPATH=/work/plugin \\
    timeout 300 python -m pytest -p outcomes \\
    --continue-on-collection-errors -q -p no:cacheprovider -x tests/{feature_file} >/dev/null 2>&1
  [ -f /work/out/$n.json ] || echo '{{"<timeout>": "error"}}' > /work/out/$n.json
done
chmod -R a+rwX /work
"""
        subprocess.run(["docker", "run", "--rm", "--network", "none", "-v", f"{work}:/work",
                        image, "bash", "-c", script], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
        killed, survived, invalid = 0, [], 0
        for m in mutants:
            out_file = work / "out" / f"{m.id}.json"
            outcomes = json.loads(out_file.read_text(encoding="utf-8")) if out_file.exists() else {}
            if "<patch>" in outcomes:
                invalid += 1
                continue
            # -x stops at the first failure, so a test missing from the outcomes did not pass.
            if any(outcomes.get(t) != "passed" for t in fail_to_pass):
                killed += 1
            else:
                survived.append({"file": m.file, "line": m.line, "operator": m.operator,
                                 "original": m.original.strip(), "mutated": m.mutated.strip()})
    total = len(mutants) - invalid
    return {"total": total, "killed": killed,
            "score": round(killed / total, 3) if total else None,
            "survived": survived, "invalid": invalid}
