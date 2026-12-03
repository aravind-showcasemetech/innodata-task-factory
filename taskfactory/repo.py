"""The starting repository: base commit, clean working copies, a survey for the model, and
upstream history for the novelty check."""

import ast
import logging
import shutil
import subprocess
from pathlib import Path

from .profiles import RepoProfile

log = logging.getLogger(__name__)


def git(repo: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def resolve_base(repo: Path, ref: str) -> str:
    """Full 40-character hash of a tag, branch or hash in the local clone."""
    commit = git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()
    if len(commit) != 40:
        raise RuntimeError(f"could not resolve {ref} to a full commit hash")
    return commit


def add_worktree(repo: Path, path: Path, commit: str) -> Path:
    """A clean detached working copy of the base commit (replaces an earlier one at path)."""
    # git -C <repo> would read a relative path from the repository, not the current directory.
    path = path.resolve()
    if path.exists():
        git(repo, "worktree", "remove", "--force", str(path), check=False)
        shutil.rmtree(path, ignore_errors=True)
    git(repo, "worktree", "prune")
    path.parent.mkdir(parents=True, exist_ok=True)
    git(repo, "worktree", "add", "--detach", str(path), commit)
    return path


def remove_worktree(repo: Path, path: Path) -> None:
    path = path.resolve()
    git(repo, "worktree", "remove", "--force", str(path), check=False)
    shutil.rmtree(path, ignore_errors=True)


def diff_against_base(worktree: Path, commit: str, paths: list[str]) -> str:
    """Unified diff of the working copy against the base commit, new files included."""
    git(worktree, "add", "-A", "--intent-to-add", *paths, check=False)
    return git(worktree, "diff", "--no-color", "--no-ext-diff", commit, "--", *paths)


def changed_files(worktree: Path, commit: str) -> list[str]:
    git(worktree, "add", "-A", "--intent-to-add", check=False)
    out = git(worktree, "diff", "--name-only", commit)
    return [line for line in out.splitlines() if line]


def upstream_history(repo: Path, profile: RepoProfile, commit: str, remote_ref: str) -> dict:
    """What landed upstream after the base commit: the changelog on the remote's default branch
    and the commit subjects after base. Used to reject features that already exist upstream."""
    changelog = git(repo, "show", f"{remote_ref}:{profile.changelog}", check=False)
    subjects = git(repo, "log", "--format=%s", f"{commit}..{remote_ref}", check=False)
    return {
        "remote_ref": remote_ref,
        "changelog": changelog[:30000],
        "later_commit_subjects": [s for s in subjects.splitlines() if s][:400],
    }


def survey(worktree: Path, profile: RepoProfile) -> dict:
    """A compact map of the code for the ideation prompt: modules, public classes and functions
    with their docstring first lines, and test files with their test counts."""
    modules = []
    for src in profile.source_dirs:
        for path in sorted((worktree / src).rglob("*.py")):
            rel = path.relative_to(worktree).as_posix()
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except SyntaxError:
                continue
            items = []
            for node in tree.body:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and not node.name.startswith("_"):
                    doc = (ast.get_docstring(node) or "").strip().splitlines()
                    entry = {"name": node.name, "kind": "class" if isinstance(node, ast.ClassDef)
                             else "function", "doc": doc[0][:120] if doc else ""}
                    if isinstance(node, ast.ClassDef):
                        entry["methods"] = [
                            n.name for n in node.body
                            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")
                        ][:25]
                    items.append(entry)
            modules.append({"path": rel, "lines": len(path.read_text(encoding="utf-8").splitlines()),
                            "public": items})
    tests = []
    for path in sorted((worktree / profile.tests_dir).rglob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        tests.append({"path": path.relative_to(worktree).as_posix(),
                      "tests": text.count("\ndef test_")})
    return {"modules": modules, "test_files": tests}
