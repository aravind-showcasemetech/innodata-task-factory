"""The run report: report.md for people, report.json for tools."""

import json
from dataclasses import asdict
from pathlib import Path

from .ideas import variation_matrix


def write_report(out: Path, accepted: list, dropped: list, usage: dict) -> dict:
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    ideas_file = out / "ideas.json"
    ideas = json.loads(ideas_file.read_text(encoding="utf-8")) if ideas_file.exists() else {}
    variation = variation_matrix([o.idea for o in accepted]) if accepted else {}
    summary = {
        "repository": run["repository"],
        "base_ref": run["base_ref"],
        "base_commit": run["base_commit"],
        "accepted": len(accepted),
        "requested": run["settings"]["count"],
        "dropped": len(dropped),
        "tasks": [_row(o) for o in accepted],
        "dropped_tasks": [{"slug": o.slug, "reason": o.reason.splitlines()[0] if o.reason else ""}
                          for o in dropped],
        "variation": variation,
        "ideas": {k: ideas.get(k) for k in ("selected", "spares", "dropped_as_upstream",
                                            "skipped")},
        "model_usage": usage,
        "outcomes": [asdict(o) for o in accepted + dropped],
    }
    (out / "report.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8", newline="\n")
    (out / "report.md").write_text(_markdown(summary, run), encoding="utf-8", newline="\n")
    return summary


def _row(o) -> dict:
    harbor = o.harbor or {}
    return {
        "slug": o.slug,
        "title": o.idea.get("title"),
        "category": o.idea.get("category"),
        "primary_file": o.idea.get("primary_file"),
        "feature_tests": o.fail_to_pass,
        "regression_tests": o.pass_to_pass,
        "mutation_score": o.mutation.get("score"),
        "mutants": f"{o.mutation.get('killed')}/{o.mutation.get('total')}",
        "review_issues_left": len(o.review.get("issues", [])),
        "repair_rounds": max(len(o.rounds) - 1, 0),
        "nop_reward": (harbor.get("nop") or {}).get("reward"),
        "oracle_reward": (harbor.get("oracle") or {}).get("reward"),
        "lint_findings": len((o.lint or {}).get("findings", [])),
        "minutes": round(o.seconds / 60, 1),
    }


def _markdown(s: dict, run: dict) -> str:
    lines = [
        f"# Task factory run: {s['repository']} at {s['base_ref']}",
        "",
        f"Base commit `{s['base_commit']}`. {s['accepted']} of {s['requested']} tasks accepted, "
        f"{s['dropped']} dropped. Existing tests passing at base: "
        f"{run['existing_tests_passing_at_base']}.",
        "",
        "## Tasks",
        "",
        "| Task | Category | Main file | Feature tests | Mutants killed | Harbor nop | "
        "Harbor oracle | Repairs | Review issues left |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for t in s["tasks"]:
        lines.append(
            f"| `{t['slug']}` | {t['category']} | `{t['primary_file']}` | {t['feature_tests']} | "
            f"{t['mutants']} ({t['mutation_score']}) | {t['nop_reward']} | {t['oracle_reward']} | "
            f"{t['repair_rounds']} | {t['review_issues_left']} |")
    v = s.get("variation") or {}
    if v:
        lines += [
            "",
            "## Variation",
            "",
            f"Categories: {', '.join(v['categories'])}. Main files: "
            f"{', '.join('`' + f + '`' for f in v['primary_files'])}. Highest wording overlap "
            f"between two tasks: {v['max_pair_similarity']} (selection limit 0.3).",
        ]
    if s["dropped_tasks"]:
        lines += ["", "## Dropped", ""]
        lines += [f"- `{d['slug']}`: {d['reason']}" for d in s["dropped_tasks"]]
    u = s["model_usage"]
    lines += [
        "",
        "## Model usage",
        "",
        f"Model: {u['model']} (served: {', '.join(u.get('models_served') or []) or 'n/a'}). "
        f"Calls: {u['calls']} ({u['failed_calls']} failed). "
        f"Time in model calls: {round(u['seconds'] / 60, 1)} min. Cost: "
        f"{'$' + str(u['cost_usd']) if u['cost_usd'] is not None else 'not reported'}.",
        "",
        "Per-task evidence (test lists, mutation survivors, review, Harbor output) is in "
        "`evidence/<task>.json`; Harbor job folders are in `harbor-jobs/<task>/`.",
        "",
    ]
    return "\n".join(lines)
