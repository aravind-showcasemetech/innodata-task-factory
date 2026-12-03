"""Writes one Harbor task package (instruction, solution, tests, environment, task.toml)."""

import json
import shutil
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from . import __version__
from .profiles import RepoProfile

TEMPLATES = resources.files("taskfactory.templates")


@dataclass
class TaskSpec:
    """Everything needed to write a task folder."""

    slug: str  # short kebab-case id, also the folder name
    title: str
    instruction: str  # markdown shown to the solver
    solution_patch: str  # unified diff against the base commit, code and docs only
    feature_test_file: str  # file name under tests/, e.g. test_feature_path_extensions.py
    feature_test_source: str
    fail_to_pass: list[str]
    pass_to_pass: list[str]
    category: str = "feature"
    difficulty: str = "medium"
    tags: list[str] = field(default_factory=list)
    extra_metadata: dict = field(default_factory=dict)


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return json.dumps(str(value))  # a JSON string is a valid TOML basic string


def task_toml(profile: RepoProfile, base_commit: str, base_ref: str, spec: TaskSpec) -> str:
    if len(base_commit) != 40:
        raise ValueError("base_commit must be the full 40-character hash")
    metadata = {
        "title": spec.title,
        "repository": profile.repo,
        "repository_url": profile.url,
        "base_commit": base_commit,
        "base_ref": base_ref,
        "language": profile.language,
        "test_runner": profile.test_runner,
        "license": profile.license,
        "license_note": (
            f"The environment builds {profile.repo}, which is licensed {profile.license}. "
            "The solution patch and tests are contributed under the same license."
        ),
        "category": spec.category,
        "difficulty": spec.difficulty,
        "tags": spec.tags,
        "feature_test_file": f"tests/{spec.feature_test_file}",
        "fail_to_pass_count": len(spec.fail_to_pass),
        "pass_to_pass_count": len(spec.pass_to_pass),
        "generated_by": f"innodata-task-factory {__version__}",
        **spec.extra_metadata,
    }
    lines = [
        'schema_version = "1.4"',
        "",
        "[metadata]",
        *(f"{k} = {_toml_value(v)}" for k, v in metadata.items()),
        "",
        "[verifier]",
        "timeout_sec = 900.0",
        "",
        "[agent]",
        "timeout_sec = 3600.0",
        "",
        "[environment]",
        "build_timeout_sec = 900.0",
        "",
    ]
    return "\n".join(lines)


def write_task(
    out_dir: Path, profile: RepoProfile, base_commit: str, base_ref: str, spec: TaskSpec
) -> Path:
    """Write the task folder at out_dir/spec.slug, replacing any earlier copy."""
    task_dir = out_dir / spec.slug
    if task_dir.exists():
        shutil.rmtree(task_dir)
    (task_dir / "solution").mkdir(parents=True)
    (task_dir / "tests").mkdir()
    (task_dir / "environment").mkdir()

    (task_dir / "instruction.md").write_text(spec.instruction.rstrip() + "\n", encoding="utf-8", newline="\n")
    (task_dir / "task.toml").write_text(task_toml(profile, base_commit, base_ref, spec), encoding="utf-8", newline="\n")
    (task_dir / "environment" / "Dockerfile").write_text(profile.dockerfile(base_commit), encoding="utf-8", newline="\n")

    patch = spec.solution_patch if spec.solution_patch.endswith("\n") else spec.solution_patch + "\n"
    (task_dir / "solution" / "solution.patch").write_text(patch, encoding="utf-8", newline="\n")
    _copy_template("solve.sh", task_dir / "solution" / "solve.sh", executable=True)

    tests = task_dir / "tests"
    (tests / spec.feature_test_file).write_text(spec.feature_test_source, encoding="utf-8", newline="\n")
    (tests / "fail_to_pass.json").write_text(json.dumps(spec.fail_to_pass, indent=1) + "\n", encoding="utf-8", newline="\n")
    (tests / "pass_to_pass.json").write_text(json.dumps(spec.pass_to_pass, indent=1) + "\n", encoding="utf-8", newline="\n")
    test_sh = TEMPLATES.joinpath("tests/test.sh").read_text(encoding="utf-8")
    (tests / "test.sh").write_text(test_sh.replace("{feature_test_file}", spec.feature_test_file), encoding="utf-8", newline="\n")
    (tests / "test.sh").chmod(0o755)
    _copy_template("tests/grade.py", tests / "grade.py")
    _copy_template("tests/outcomes.py", tests / "outcomes.py")
    return task_dir


def _copy_template(name: str, dest: Path, executable: bool = False) -> None:
    dest.write_text(TEMPLATES.joinpath(name).read_text(encoding="utf-8"), encoding="utf-8",
                    newline="\n")
    if executable:
        dest.chmod(0o755)
