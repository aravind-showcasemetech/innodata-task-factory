"""Pytest plugin that records one final outcome per test id.

Loaded with ``-p outcomes`` (this folder on PYTHONPATH). Writes ``{nodeid: outcome}`` as JSON to
the path in ``OUTCOMES_PATH`` when the session ends. A test counts as ``passed`` only when its
setup, call and teardown all passed; a file that fails to import is recorded under its own path
as ``error``.
"""

import json
import os

_results: dict[str, str] = {}


def pytest_runtest_logreport(report):
    current = _results.get(report.nodeid)
    if report.failed:
        _results[report.nodeid] = "failed" if report.when == "call" else "error"
    elif report.skipped and current is None:
        _results[report.nodeid] = "skipped"
    elif report.passed and report.when == "call" and current is None:
        _results[report.nodeid] = "passed"


def pytest_collectreport(report):
    if report.failed:
        _results[report.nodeid or "<collection>"] = "error"


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("OUTCOMES_PATH", "outcomes.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_results, f, indent=1, sort_keys=True)
