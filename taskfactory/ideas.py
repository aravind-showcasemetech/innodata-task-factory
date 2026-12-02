"""Stage 1: propose feature ideas, drop ones that exist upstream, pick a varied set.

Variation is enforced, not hoped for: every selected idea has a different category, at most two
share a primary file, and no two are similar in wording (token overlap of title, summary and
behaviour rules). The rules each idea lists become the instruction and tests later, so ideas that
differ here differ in behaviour, not just in names.
"""

import json
import logging
import re
from pathlib import Path

from .llm import ClaudeCode

log = logging.getLogger(__name__)

CATEGORIES = [
    "parameter-type",        # a new ParamType or new options on an existing one
    "option-behaviour",      # how options/arguments are parsed, defaulted or validated
    "command-structure",     # groups, subcommands, chaining, aliases, command lookup
    "context-and-state",     # Context, meta, callbacks, resource and state handling
    "output-and-formatting", # echo, styling, help text layout, wrapping
    "help-and-usage",        # help pages, usage lines, documentation of parameters
    "prompts-and-input",     # prompt, confirm, input handling
    "testing-utilities",     # CliRunner and the click.testing helpers
    "environment-and-config",# environment variables, default maps, config sources
    "shell-completion",      # completion items and shells
]

IDEA_SCHEMA = {
    "type": "object",
    "properties": {
        "ideas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "pattern": "^[a-z][a-z0-9-]{2,40}$"},
                    "title": {"type": "string"},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "primary_file": {"type": "string"},
                    "area": {"type": "string"},
                    "summary": {"type": "string"},
                    "behaviours": {"type": "array", "items": {"type": "string"},
                                   "minItems": 4, "maxItems": 10},
                    "user_story": {"type": "string"},
                    "checked_not_present": {"type": "string"},
                    "difficulty": {"type": "string", "enum": ["easy", "medium", "hard"]},
                },
                "required": ["slug", "title", "category", "primary_file", "area", "summary",
                             "behaviours", "user_story", "checked_not_present", "difficulty"],
            },
        }
    },
    "required": ["ideas"],
}

NOVELTY_SCHEMA = {
    "type": "object",
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "exists_upstream": {"type": "boolean"},
                    "evidence": {"type": "string"},
                },
                "required": ["slug", "exists_upstream", "evidence"],
            },
        }
    },
    "required": ["verdicts"],
}

IDEATION_PROMPT = """\
You are designing feature-development tasks for evaluating AI coding systems. The repository in
the current directory is {repo} at commit {commit} (release {base_ref}). Read its code as needed.

Propose {count} feature ideas. Each one becomes a task: a requirement document, a reference
implementation and automated tests. Rules for every idea:

- A new feature or a change to existing behaviour that a real user of {repo} could plausibly ask
  for. Not a bug fix, not a refactor, not documentation only, not a performance change.
- It must NOT already exist in this commit (search the code to confirm), and must not be one of
  the features listed under "Already done upstream" below.
- Self-contained in this repository's code (a few hundred lines at most), using only the Python
  standard library and the repository's existing dependencies. No new dependencies.
- Fully testable offline with pytest, deterministically: no network, no real terminal, no timing,
  no randomness. Click's CliRunner is available for end-to-end tests.
- Specified by concrete, observable rules ("behaviours"): argument names and defaults, return
  values, exact error messages, edge cases. Between 4 and 10 rules. Someone who reads only the
  rules must be able to implement the feature so that tests written from the same rules pass.
- No security-sensitive features (no credential handling, no code execution of user input).
- Ideas must differ from each other in what behaviour they add and where in the code they live.
  Spread them across these categories: {categories}. Use each category at most twice.
- Do not propose anything close to this example task, which already exists: "{seed_title}".

Already done upstream after this commit (do not propose these):
{upstream}

Return JSON only, matching the schema: {{"ideas": [...]}}. `primary_file` is the repository path
of the file the change mostly touches. `checked_not_present` says what you searched for to
confirm the feature is not in the code.
"""

NOVELTY_PROMPT = """\
For each proposed feature below, decide whether it already exists upstream in {repo}: either it
is described in the upstream changelog below, or one of the later commit subjects below adds it
(or something so close that the task would duplicate it). Be strict: only say true when the
changelog or a commit clearly covers the same behaviour.

Proposed features:
{ideas}

Upstream changelog (default branch):
{changelog}

Commit subjects after the base commit:
{subjects}

Return JSON only: {{"verdicts": [{{"slug": ..., "exists_upstream": true|false, "evidence": ...}}]}}
"""


def propose(llm: ClaudeCode, worktree: Path, repo: str, commit: str, base_ref: str,
            history: dict, seed_title: str, count: int) -> list[dict]:
    upstream = "\n".join(f"- {s}" for s in history["later_commit_subjects"][:120]) or "- (none)"
    prompt = IDEATION_PROMPT.format(
        repo=repo, commit=commit, base_ref=base_ref, count=count,
        categories=", ".join(CATEGORIES), seed_title=seed_title, upstream=upstream,
    )
    answer = llm.ask_json("ideas", prompt, IDEA_SCHEMA, cwd=worktree, read_repo=True,
                          timeout=1800)
    ideas = [i for i in answer.get("ideas", []) if valid_idea(i)]
    seen, unique = set(), []
    for idea in ideas:
        if idea["slug"] not in seen:
            seen.add(idea["slug"])
            unique.append(idea)
    return unique


def valid_idea(idea: dict) -> bool:
    return (isinstance(idea, dict) and re.fullmatch(r"[a-z][a-z0-9-]{2,40}", idea.get("slug", ""))
            and idea.get("category") in CATEGORIES and len(idea.get("behaviours", [])) >= 4)


def check_novelty(llm: ClaudeCode, ideas: list[dict], repo: str, history: dict,
                  cwd: Path) -> dict[str, dict]:
    listing = json.dumps([{k: i[k] for k in ("slug", "title", "summary", "behaviours")}
                          for i in ideas], indent=1)
    prompt = NOVELTY_PROMPT.format(
        repo=repo, ideas=listing, changelog=history["changelog"][:20000] or "(not available)",
        subjects="\n".join(history["later_commit_subjects"]) or "(none)",
    )
    answer = llm.ask_json("novelty", prompt, NOVELTY_SCHEMA, cwd=cwd)
    return {v["slug"]: v for v in answer.get("verdicts", []) if isinstance(v, dict)}


_WORD = re.compile(r"[a-z][a-z0-9_]{2,}")
_STOP = {"the", "and", "for", "with", "that", "this", "when", "from", "are", "not", "into", "its",
         "has", "have", "new", "add", "adds", "value", "values", "option", "options", "click",
         "should", "must", "will", "given", "which", "each", "any", "can", "use", "used"}


def tokens(idea: dict) -> set[str]:
    text = " ".join([idea["title"], idea["summary"], *idea["behaviours"]]).lower()
    return {w for w in _WORD.findall(text) if w not in _STOP}


def similarity(a: dict, b: dict) -> float:
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


def select(ideas: list[dict], k: int, max_similarity: float = 0.3,
           max_per_file: int = 2) -> tuple[list[dict], list[dict], list[dict]]:
    """Greedy pick in the model's order. Returns (selected, spares, skipped-with-reason).

    Spares replace a selected idea that fails validation; they keep the same variation rules
    against everything selected so far.
    """
    selected: list[dict] = []
    skipped: list[dict] = []
    for relax_category in (False, True):
        for idea in ideas:
            if idea in selected or len(selected) >= k:
                continue
            reason = rejection_reason(idea, selected, max_similarity, max_per_file,
                                      relax_category)
            if reason is None:
                selected.append(idea)
            elif relax_category:
                skipped.append({"slug": idea["slug"], "reason": reason})
    spares = [i for i in ideas if i not in selected
              and rejection_reason(i, selected, max_similarity, max_per_file, True) is None]
    return selected, spares, skipped


def rejection_reason(idea: dict, chosen: list[dict], max_similarity: float, max_per_file: int,
                     relax_category: bool) -> str | None:
    if not relax_category and any(c["category"] == idea["category"] for c in chosen):
        return f"category {idea['category']} already used"
    if sum(c["primary_file"] == idea["primary_file"] for c in chosen) >= max_per_file:
        return f"{max_per_file} tasks already change {idea['primary_file']}"
    for c in chosen:
        sim = similarity(idea, c)
        if sim > max_similarity:
            return f"too similar to {c['slug']} ({sim:.2f})"
    return None


def variation_matrix(ideas: list[dict]) -> dict:
    """Pairwise similarity and the spread of categories and files, for the report."""
    pairs = []
    for i, a in enumerate(ideas):
        for b in ideas[i + 1:]:
            pairs.append({"a": a["slug"], "b": b["slug"], "similarity": round(similarity(a, b), 3)})
    return {
        "categories": sorted({i["category"] for i in ideas}),
        "primary_files": sorted({i["primary_file"] for i in ideas}),
        "max_pair_similarity": max((p["similarity"] for p in pairs), default=0.0),
        "pairs": pairs,
    }
