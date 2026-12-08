"""Summarise a CI verification run for the prototype site.

Reads the logs of the unit tests, `taskfactory check` (Harbor nop/oracle on every task) and the
pipeline dry run, and writes the JSON that scripts/build_site.py shows as the live check.

    python scripts/ci_results.py --unit unit.log --harbor harbor.log --dry dry.log --out ci.json
"""

import argparse
import json
import os
import re
import time
from pathlib import Path


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--unit", type=Path, required=True)
    ap.add_argument("--harbor", type=Path, required=True)
    ap.add_argument("--dry", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    unit = text(args.unit)
    passed = re.search(r"(\d+) passed", unit)
    failed = re.search(r"(\d+) failed", unit)
    unit_ok = bool(passed) and not failed
    unit_summary = (f"{passed.group(1)} passed" if passed else "did not run") + \
        (f", {failed.group(1)} failed" if failed else "")

    harbor = []
    for line in text(args.harbor).splitlines():
        line = line.strip()
        if line.startswith("{") and '"task"' in line:
            try:
                harbor.append(json.loads(line))
            except ValueError:
                pass
    harbor_ok = bool(harbor) and all(r.get("nop") == 0.0 and r.get("oracle") == 1.0 for r in harbor)

    dry = re.search(r"accepted (\d+)/(\d+)", text(args.dry))
    dry_ok = bool(dry) and dry.group(1) == dry.group(2)
    dry_summary = f"accepted {dry.group(1)}/{dry.group(2)}" if dry else "did not finish"

    server, repo, run_id = (os.environ.get("GITHUB_SERVER_URL"), os.environ.get("GITHUB_REPOSITORY"),
                            os.environ.get("GITHUB_RUN_ID"))
    result = {
        "ok": unit_ok and harbor_ok and dry_ok,
        "finished": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
        "run_url": f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else None,
        "commit": (os.environ.get("GITHUB_SHA") or "")[:12],
        "unit_tests": unit_summary,
        "harbor": harbor,
        "dry_run": dry_summary,
    }
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
