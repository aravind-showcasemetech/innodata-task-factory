"""Command line: `taskfactory run | revalidate | check | seed`."""

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from .profiles import get_profile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="taskfactory", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="generate and validate tasks from a repository")
    run.add_argument("--repo-path", type=Path, required=True,
                     help="local clone of the starting repository")
    run.add_argument("--base", required=True, help="tag, branch or commit to start from")
    run.add_argument("--profile", default="click", help="repository profile (default: click)")
    run.add_argument("--count", type=int, default=5, help="tasks to produce (default 5)")
    run.add_argument("--ideas", type=int, default=12, help="ideas to propose (default 12)")
    run.add_argument("--jobs", type=int, default=3, help="tasks built in parallel (default 3)")
    run.add_argument("--max-repairs", type=int, default=2, help="repair rounds per task")
    run.add_argument("--out", type=Path, default=None, help="run folder (default runs/<time>)")
    run.add_argument("--skip-harbor", action="store_true",
                     help="skip the Harbor nop/oracle runs (faster, for development)")
    run.add_argument("--no-fetch", action="store_true",
                     help="do not fetch the remote for the upstream novelty check")

    reval = sub.add_parser("revalidate",
                           help="redo every check of a finished run without calling a model")
    reval.add_argument("run_dir", type=Path)
    reval.add_argument("--repo-path", type=Path, required=True)
    reval.add_argument("--skip-harbor", action="store_true")

    check = sub.add_parser("check", help="run the Harbor matrix (nop 0.0, oracle 1.0) on tasks")
    check.add_argument("task_dirs", type=Path, nargs="+")
    check.add_argument("--out", type=Path, default=Path("harbor-jobs"))

    solve = sub.add_parser("solve", help="AI solve test: an agent solves tasks from their "
                           "instruction alone; Harbor grades its patch")
    solve.add_argument("task_dirs", type=Path, nargs="+")
    solve.add_argument("--repo-path", type=Path, required=True)
    solve.add_argument("--profile", default="click")
    solve.add_argument("--model", action="append", default=None,
                       help="Claude Code model to solve with (repeatable; 'default' = "
                       "Claude Code's default)")
    solve.add_argument("--attempts", type=int, default=1)
    solve.add_argument("--jobs", type=int, default=3)
    solve.add_argument("--out", type=Path, default=Path("ai-solve"))
    solve.add_argument("--reaudit", action="store_true",
                       help="only re-check the session logs of the run in --out and rewrite "
                       "its report")

    seed = sub.add_parser("seed", help="package a hand-written candidate folder as a task")
    seed.add_argument("candidate", type=Path)
    seed.add_argument("--repo-path", type=Path, required=True)
    seed.add_argument("--base", required=True)
    seed.add_argument("--profile", default="click")
    seed.add_argument("--out", type=Path, default=Path("tasks"))

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")

    if args.command == "run":
        from .pipeline import Run, Settings

        out = args.out or Path("runs") / time.strftime("%Y%m%d-%H%M%S")
        out.mkdir(parents=True, exist_ok=True)
        logging.getLogger().addHandler(_file_handler(out / "pipeline.log"))
        settings = Settings(count=args.count, ideas=args.ideas, jobs=args.jobs,
                            max_repairs=args.max_repairs, run_harbor=not args.skip_harbor,
                            fetch=not args.no_fetch)
        summary = Run(args.repo_path, args.base, get_profile(args.profile), out,
                      settings).execute()
        print(f"\n{summary['accepted']}/{summary['requested']} tasks accepted. "
              f"Report: {out / 'report.md'}")
        return 0 if summary["accepted"] >= args.count else 1

    if args.command == "revalidate":
        from .revalidate import revalidate

        ok = revalidate(args.run_dir, args.repo_path, run_harbor=not args.skip_harbor)
        return 0 if ok else 1

    if args.command == "check":
        from .validate import harbor_check

        all_ok = True
        for task_dir in args.task_dirs:
            result = harbor_check(task_dir, args.out / task_dir.name)
            all_ok &= result["passed"]
            print(json.dumps({"task": task_dir.name, "passed": result["passed"],
                              "nop": result["nop"]["reward"],
                              "oracle": result["oracle"]["reward"]}))
        return 0 if all_ok else 1

    if args.command == "solve":
        from .solve import reaudit, run_solve

        models = [None if m == "default" else m for m in (args.model or ["default"])]
        out = args.out.resolve()
        if args.reaudit:
            reaudit(out, args.repo_path.resolve(), args.task_dirs[0].resolve().parent)
            print((out / "solve-report.md").read_text(encoding="utf-8"))
            return 0
        out.mkdir(parents=True, exist_ok=True)
        logging.getLogger().addHandler(_file_handler(out / "solve.log"))
        results = run_solve([t.resolve() for t in args.task_dirs], args.repo_path.resolve(),
                            get_profile(args.profile), models, args.attempts, out, args.jobs)
        print((out / "solve-report.md").read_text(encoding="utf-8"))
        return 0 if all(r.get("reward") is not None for r in results) else 1

    if args.command == "seed":
        from .seed import package_candidate

        task_dir = package_candidate(args.candidate, args.repo_path, args.base,
                                     get_profile(args.profile), args.out)
        print(f"wrote {task_dir}")
        return 0
    return 2


def _file_handler(path: Path) -> logging.Handler:
    handler = logging.FileHandler(path)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    return handler


if __name__ == "__main__":
    sys.exit(main())
