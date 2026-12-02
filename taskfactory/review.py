"""Stage 4: is the requirement clear and complete for the tests that grade it?

A separate model call sees only the instruction and the feature tests (not the solution) and lists
tests that check something the instruction does not state, or contradict it. A fair task has none.
Two static checks run first: the instruction must not leak the test file or test names, and must
not paste the solution's code.
"""

import re

from .llm import ClaudeCode

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "test": {"type": "string"},
                    "kind": {"type": "string",
                             "enum": ["hidden-requirement", "contradiction", "ambiguity"]},
                    "problem": {"type": "string"},
                    "fix": {"type": "string"},
                },
                "required": ["test", "kind", "problem", "fix"],
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["issues", "summary"],
}

REVIEW_PROMPT = """\
You review a task used to evaluate AI coding systems. The solver sees only the requirement
document below and the repository; the tests below grade the solver's work afterwards.

List every test that checks something the requirement does not state clearly enough for a
careful engineer to get right (exact messages, names, defaults, ordering, edge cases), and every
place where a test contradicts the requirement. Do not list style preferences, and do not ask for
more tests. If the requirement fully covers the tests, return an empty list.

Requirement document:
<requirement>
{instruction}
</requirement>

Tests ({test_file}):
<tests>
{tests}
</tests>

Return JSON only: {{"issues": [{{"test": ..., "kind": "hidden-requirement" | "contradiction" |
"ambiguity", "problem": ..., "fix": ...}}], "summary": ...}}
"""


def static_issues(instruction: str, test_file: str, test_source: str, patch: str) -> list[str]:
    problems = []
    if test_file in instruction or test_file.removesuffix(".py") in instruction:
        problems.append(f"the instruction names the test file {test_file}")
    for name in re.findall(r"^def (test_\w+)", test_source, re.M):
        if name in instruction:
            problems.append(f"the instruction names the test function {name}")
    added = [line[1:].strip() for line in patch.splitlines()
             if line.startswith("+") and not line.startswith("+++")]
    code_lines = [line for line in added if len(line) > 25 and not line.startswith(("#", '"', "'"))]
    leaked = [line for line in code_lines if line in instruction]
    if len(leaked) >= 3:
        problems.append(f"the instruction contains {len(leaked)} lines of the solution's code")
    return problems


def review(llm: ClaudeCode, slug: str, instruction: str, test_file: str, test_source: str,
           cwd) -> dict:
    answer = llm.ask_json(
        f"review:{slug}",
        REVIEW_PROMPT.format(instruction=instruction, test_file=test_file, tests=test_source),
        REVIEW_SCHEMA, cwd=cwd,
    )
    issues = [i for i in answer.get("issues", []) if isinstance(i, dict)]
    return {"issues": issues, "summary": answer.get("summary", "")}


def problems_text(static: list[str], model_issues: list[dict]) -> str:
    lines = [f"- {p}" for p in static]
    for issue in model_issues:
        lines.append(f"- [{issue.get('kind')}] {issue.get('test')}: {issue.get('problem')} "
                     f"Suggested fix: {issue.get('fix')}")
    return ("A reviewer who saw only the requirement document and the tests found these "
            "problems. Make the requirement state what the tests check (or change the tests to "
            "match the requirement), so a careful engineer reading only the requirement passes "
            "every test:\n" + "\n".join(lines))
