"""Builds a task environment image and runs the repository's tests inside it.

Every check the pipeline makes before Harbor (does the feature test fail at the base commit, pass
with the solution, catch a broken solution) runs in the same image the task ships, so it sees the
same Python, dependencies and test runner the judges' Harbor run will see.
"""

import hashlib
import json
import logging
import subprocess
import tempfile
from importlib import resources
from pathlib import Path

from .profiles import RepoProfile

log = logging.getLogger(__name__)
TEMPLATE_TESTS = resources.files("taskfactory.templates").joinpath("tests")


def image_tag(profile: RepoProfile, base_commit: str) -> str:
    digest = hashlib.sha256(profile.dockerfile(base_commit).encode()).hexdigest()[:12]
    return f"taskfactory-{profile.key}:{base_commit[:12]}-{digest}"


def build_image(profile: RepoProfile, base_commit: str) -> str:
    """Build (or reuse) the environment image for this repository and commit."""
    tag = image_tag(profile, base_commit)
    exists = subprocess.run(["docker", "image", "inspect", tag], capture_output=True)
    if exists.returncode == 0:
        return tag
    with tempfile.TemporaryDirectory() as ctx:
        (Path(ctx) / "Dockerfile").write_text(profile.dockerfile(base_commit), encoding="utf-8", newline="\n")
        log.info("building environment image %s", tag)
        subprocess.run(["docker", "build", "-q", "-t", tag, ctx], check=True,
                       stdout=subprocess.DEVNULL)
    return tag


def run_tests(
    image: str,
    *,
    patch: str | None = None,
    feature_test: tuple[str, str] | None = None,
    test_paths: list[str] | None = None,
    timeout: int = 900,
) -> tuple[dict[str, str], str]:
    """Run tests in a fresh container. Returns ({test id: outcome}, pytest output tail).

    patch: unified diff applied with git apply first (None for the base commit).
    feature_test: (file name, source) copied into tests/ before running.
    test_paths: what to run, relative to the repository (default: the whole tests/ folder).
    A patch that does not apply returns ({"<patch>": "error"}, message).
    """
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        plugin_dir = work / "plugin"
        plugin_dir.mkdir()
        plugin = TEMPLATE_TESTS.joinpath("outcomes.py").read_text(encoding="utf-8")
        (plugin_dir / "outcomes.py").write_text(plugin, encoding="utf-8", newline="\n")
        script = ["set -u", "cd /app"]
        if patch is not None:
            (work / "solution.patch").write_text(patch if patch.endswith("\n") else patch + "\n", encoding="utf-8", newline="\n")
            script.append(
                "git apply --whitespace=nowarn /work/solution.patch "
                "|| { echo PATCH_DID_NOT_APPLY; exit 97; }"
            )
        if feature_test is not None:
            name, source = feature_test
            (work / name).write_text(source, encoding="utf-8", newline="\n")
            script.append(f"cp /work/{name} tests/{name}")
        paths = " ".join(test_paths or ["tests/"])
        script.append(
            "OUTCOMES_PATH=/work/outcomes.json PYTHONPATH=/work/plugin python -m pytest -p outcomes "
            f"--continue-on-collection-errors -q -p no:cacheprovider {paths} > /work/pytest.log 2>&1"
            "; true"
        )
        # The container runs as root; let the host user read and delete what it writes.
        script.append("chmod -R a+rwX /work")
        proc = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "-v", f"{work}:/work", image,
             "bash", "-c", "\n".join(script)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        )
        if proc.returncode == 97:
            return {"<patch>": "error"}, "patch did not apply: " + proc.stderr[-2000:]
        log_text = (work / "pytest.log").read_text(encoding="utf-8") if (work / "pytest.log").exists() else ""
        outcomes_file = work / "outcomes.json"
        outcomes = json.loads(outcomes_file.read_text(encoding="utf-8")) if outcomes_file.exists() else {}
        tail = "\n".join(log_text.splitlines()[-40:]) or proc.stderr[-2000:]
        return outcomes, tail


def passing(outcomes: dict[str, str]) -> set[str]:
    return {test_id for test_id, outcome in outcomes.items() if outcome == "passed"}
