"""The starting repositories the pipeline supports, and how each is built and tested.

The hackathon allows three repositories (pallets/click, colinhacks/zod, open-source-parsers/jsoncpp).
This build implements click; the profile shape is what another repository would need.
"""

from dataclasses import dataclass
from importlib import resources


@dataclass(frozen=True)
class RepoProfile:
    key: str
    repo: str  # owner/name on GitHub
    url: str
    license: str  # SPDX id of the upstream repository
    language: str
    test_runner: str
    dockerfile_template: str  # file in taskfactory/templates
    pytest_version: str
    source_dirs: tuple[str, ...]  # where a solution may change code
    docs_paths: tuple[str, ...]  # files a solution may also change (changelog, docs)
    tests_dir: str
    changelog: str  # upstream changelog file, used by the novelty check

    def dockerfile(self, base_commit: str) -> str:
        template = resources.files("taskfactory.templates").joinpath(self.dockerfile_template)
        return (
            template.read_text(encoding="utf-8")
            .replace("{repo}", self.repo)
            .replace("{repo_url}", self.url)
            .replace("{base_commit}", base_commit)
            .replace("{pytest_version}", self.pytest_version)
        )


CLICK = RepoProfile(
    key="click",
    repo="pallets/click",
    url="https://github.com/pallets/click.git",
    license="BSD-3-Clause",
    language="python",
    test_runner="pytest",
    dockerfile_template="Dockerfile.click",
    pytest_version="9.0.2",
    source_dirs=("src/click",),
    docs_paths=("docs", "CHANGES.md"),
    tests_dir="tests",
    changelog="CHANGES.md",
)

PROFILES = {CLICK.key: CLICK}


def get_profile(key: str) -> RepoProfile:
    try:
        return PROFILES[key]
    except KeyError:
        supported = ", ".join(sorted(PROFILES))
        raise SystemExit(
            f"Repository '{key}' is not supported yet (supported: {supported})."
        ) from None
