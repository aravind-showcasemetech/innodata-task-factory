"""Build the prototype web app's data from a recorded run.

Reads a run folder (default runs/click-8.5.1) and writes site/data.json: every task's
requirement, reference patch, feature tests, test lists and task files; the validation evidence
(Harbor nop/oracle, mutation testing, clarity review, revalidation); the ideas and variation;
the AI solve test; and model usage. site/index.html renders it. A CI run can add live results
with --ci (see .github/workflows/prototype.yml).

    python scripts/build_site.py [--run runs/click-8.5.1] [--ci ci-results.json] [--out site]
"""

import argparse
import json
import re
import statistics
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO_URL = "https://github.com/aravind-showcasemetech/innodata-task-factory"
VIDEO_URL = "https://drive.google.com/file/d/1PxjX_c67e3msBd0oCxzPXDvcm9S9OrmQ/view"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load(path: Path, default=None):
    return json.loads(read(path)) if path.exists() else default


def blob(path: Path) -> str:
    return f"{REPO_URL}/blob/main/{path.relative_to(ROOT).as_posix()}"


def tree(path: Path) -> str:
    return f"{REPO_URL}/tree/main/{path.relative_to(ROOT).as_posix()}"


def task_data(run: Path, row: dict, solve: list[dict], reval: dict) -> dict:
    slug = row["slug"]
    tdir = run / "tasks" / slug
    ev = load(run / "evidence" / f"{slug}.json", {})
    test_file = next((tdir / "tests").glob("test_feature_*.py"))
    f2p = load(tdir / "tests" / "fail_to_pass.json", [])
    harbor = ev.get("harbor") or {}

    def harbor_run(name):
        r = harbor.get(name) or {}
        g = r.get("grading") or {}
        return {"reward": r.get("reward"), "seconds": r.get("seconds"),
                "command": re.sub(r"^\S*/harbor run", "harbor run",
                                  r.get("command", "").replace(str(ROOT) + "/", "")),
                "feature": [g.get("fail_to_pass", {}).get("passed"),
                            g.get("fail_to_pass", {}).get("total")],
                "regression": [g.get("pass_to_pass", {}).get("passed"),
                               g.get("pass_to_pass", {}).get("total")]}

    attempts = []
    for r in sorted((x for x in solve if x["task"] == slug),
                    key=lambda x: (x["model"], x["attempt"])):
        g = r.get("grading") or {}
        attempts.append({
            "model": r.get("served_model") or r["model"], "attempt": r["attempt"],
            "reward": r.get("reward"),
            "feature": [g.get("fail_to_pass", {}).get("passed"),
                        g.get("fail_to_pass", {}).get("total")],
            "regressions": len(g.get("pass_to_pass", {}).get("failing", [])),
            "seconds": r.get("agent_seconds"), "cost": r.get("cost_usd"),
            "turns": r.get("turns"), "patch_lines": r.get("patch_lines"),
            "files": r.get("files_changed", []),
            "patch_url": blob(run / "ai-solve" / "patches"
                              / f"{slug}__{r['model']}__a{r['attempt']}.patch"),
        })
    toml = read(tdir / "task.toml")
    return {
        "slug": slug, "title": row["title"], "category": row["category"],
        "primary_file": row["primary_file"], "minutes": row.get("minutes"),
        "idea": ev.get("idea", {}),
        "instruction": read(tdir / "instruction.md"),
        "patch": read(tdir / "solution" / "solution.patch"),
        "test_file": test_file.name, "tests": read(test_file),
        "fail_to_pass": f2p, "pass_to_pass_count": len(load(tdir / "tests" / "pass_to_pass.json", [])),
        "task_toml": toml, "base_commit": tomllib.loads(toml)["metadata"]["base_commit"],
        "dockerfile": read(tdir / "environment" / "Dockerfile"),
        "test_sh": read(tdir / "tests" / "test.sh"),
        "mutation": ev.get("mutation", {}), "review": ev.get("review", {}),
        "rounds": ev.get("rounds", []),
        "lint_findings": len((ev.get("lint") or {}).get("findings", [])),
        "harbor": {"nop": harbor_run("nop"), "oracle": harbor_run("oracle")},
        "revalidation": reval.get(slug),
        "ai_solve": attempts,
        "links": {"folder": tree(tdir), "instruction": blob(tdir / "instruction.md"),
                  "patch": blob(tdir / "solution" / "solution.patch"),
                  "tests": blob(test_file), "evidence": blob(run / "evidence" / f"{slug}.json")},
    }


def solve_summary(solve: list[dict]) -> list[dict]:
    out = []
    for model in sorted({r["model"] for r in solve},
                        key=lambda m: ["default", "sonnet", "haiku"].index(m)
                        if m in ("default", "sonnet", "haiku") else 9):
        rs = [r for r in solve if r["model"] == model]
        served = sorted({r.get("served_model") for r in rs if r.get("served_model")})
        out.append({
            "model": ", ".join(served) or model,
            "attempts": len(rs),
            "solved": sum(1 for r in rs if r.get("reward") == 1.0),
            "mean_reward": round(sum(r.get("reward") or 0 for r in rs) / len(rs), 3),
            "median_turns": statistics.median(r.get("turns") or 0 for r in rs),
            "minutes": round(sum(r.get("agent_seconds") or 0 for r in rs) / 60, 1),
            "cost": round(sum(r.get("cost_usd") or 0 for r in rs), 2),
        })
    return out


def build(run: Path, ci: dict | None) -> dict:
    report = load(run / "report.json")
    meta = load(run / "run.json")
    ideas = load(run / "ideas.json")
    solve = load(run / "ai-solve" / "solve-results.json", [])
    reval = {r["slug"]: r for r in load(run / "revalidation" / "revalidation.json", [])}
    tasks = [task_data(run, row, solve, reval) for row in report["tasks"]]

    status = {}
    for slug in ideas["selected"]:
        status[slug] = "selected"
    for slug in ideas["spares"]:
        status[slug] = "spare"
    for slug in ideas.get("dropped_as_upstream", []):
        status[slug] = "already upstream"
    idea_rows = [{**{k: i[k] for k in ("slug", "title", "category", "primary_file", "summary",
                                         "behaviours", "difficulty")},
                  "status": status.get(i["slug"], "not selected (variation rules)"),
                  "novelty": (ideas["novelty"].get(i["slug"]) or {}).get("evidence", "")}
                 for i in ideas["proposed"]]

    usage = report["model_usage"]
    stages = {}
    for call in usage["by_stage"]:
        name = call["stage"].split(":")[0]
        s = stages.setdefault(name, {"stage": name, "calls": 0, "seconds": 0.0, "cost": 0.0})
        s["calls"] += 1
        s["seconds"] += call["seconds"] or 0
        s["cost"] += call["cost_usd"] or 0
    scores = [t["mutation"].get("score") for t in tasks if t["mutation"].get("score") is not None]
    solve_rows = solve_summary(solve)
    audit_calls = sum((r.get("audit") or {}).get("tool_calls", 0) for r in solve)
    audit_flagged = sum(len((r.get("audit") or {}).get("flagged", [])) for r in solve)
    return {
        "meta": {"repo_url": REPO_URL, "video_url": VIDEO_URL,
                 "codespaces_url": "https://codespaces.new/aravind-showcasemetech/innodata-task-factory",
                 "repository": report["repository"], "base_ref": report["base_ref"],
                 "base_commit": report["base_commit"],
                 "regression_tests": meta["existing_tests_passing_at_base"],
                 "built": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())},
        "summary": {"accepted": report["accepted"], "requested": report["requested"],
                    "dropped": report["dropped"], "cost": usage["cost_usd"],
                    "calls": usage["calls"], "model_minutes": round(usage["seconds"] / 60, 1),
                    "models_served": usage.get("models_served", []),
                    "mutation_min": min(scores), "mutation_max": max(scores),
                    "ideas_proposed": len(ideas["proposed"]),
                    "solve_attempts": len(solve),
                    "solve_solved": sum(1 for r in solve if r.get("reward") == 1.0),
                    "solve_cost": round(sum(r.get("cost_usd") or 0 for r in solve), 2),
                    "revalidation_ok": sum(1 for r in reval.values() if r.get("ok")),
                    "audit_calls": audit_calls, "audit_flagged": audit_flagged},
        "tasks": tasks,
        "ideas": idea_rows,
        "variation": report["variation"],
        "stages": [{**s, "seconds": round(s["seconds"], 1), "cost": round(s["cost"], 2)}
                   for s in stages.values()],
        "ai_solve": solve_rows,
        "ci": ci,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, default=ROOT / "runs" / "click-8.5.1")
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    ap.add_argument("--ci", type=Path, default=None, help="live verification results (JSON)")
    args = ap.parse_args()
    ci = load(args.ci) if args.ci else None
    data = build(args.run.resolve(), ci)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8",
                                        newline="\n")
    print(f"wrote {args.out / 'data.json'}: {len(data['tasks'])} tasks, "
          f"{len(data['ideas'])} ideas, ci={'yes' if ci else 'no'}")


if __name__ == "__main__":
    main()
