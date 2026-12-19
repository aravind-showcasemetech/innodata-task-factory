// Coding Task Factory: prototype explorer. Renders site/data.json (built by
// scripts/build_site.py from a recorded run, plus live CI results when present).
"use strict";

let D = null;
const app = document.getElementById("app");

// ---------- small DOM helpers (text is always inserted as text, never as HTML) ----------
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const ext = (href, text, cls) => h("a", { href, target: "_blank", rel: "noopener", class: cls }, text);
const chip = (text, cls = "") => h("span", { class: `chip ${cls}` }, text);
const fmt = (n, d = 2) => (n === null || n === undefined ? "n/a" : Number(n).toFixed(d));
const money = (n) => (n === null || n === undefined ? "n/a" : `$${Number(n).toFixed(2)}`);
const pct = (x) => `${Math.round(x * 100)}%`;
const short = (sha) => (sha || "").slice(0, 12);
const rewardChip = (r) => (r === 1 ? chip("1.0", "ok") : r === 0 ? chip("0.0", "zero") : chip(r === null ? "n/a" : fmt(r, 2), "bad"));

function code(text, lang) {
  const c = h("code", { class: lang ? `language-${lang}` : "" }, text);
  if (window.hljs && lang) { try { hljs.highlightElement(c); } catch (e) { /* plain text is fine */ } }
  return h("pre", { class: "code" }, c);
}
function markdown(text) {
  const div = h("div", { class: "md" });
  if (window.marked && window.DOMPurify) {
    div.innerHTML = DOMPurify.sanitize(marked.parse(text));
    if (window.hljs) div.querySelectorAll("pre code").forEach((c) => { try { hljs.highlightElement(c); } catch (e) {} });
  } else {
    div.append(h("pre", { class: "code" }, h("code", {}, text)));
  }
  return div;
}
function inlineMd(text, block = false) {
  const el = h(block ? "div" : "span", { class: block ? "md-inline" : "" });
  if (window.marked && window.DOMPurify) el.innerHTML = DOMPurify.sanitize(block ? marked.parse(text || "") : marked.parseInline(text || ""));
  else el.textContent = text || "";
  return el;
}
function command(text) {
  const btn = h("button", { class: "copy", type: "button" }, "Copy");
  btn.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(text); btn.textContent = "Copied"; }
    catch (e) { btn.textContent = "Select and copy"; }
    setTimeout(() => (btn.textContent = "Copy"), 1600);
  });
  return h("div", { class: "cmd" }, h("pre", {}, h("code", {}, text)), btn);
}
function table(headers, rows) {
  return h("div", { class: "table-wrap" },
    h("table", {}, h("thead", {}, h("tr", {}, headers.map((x) => h("th", {}, x)))),
      h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c) => (c instanceof Node && c.tagName === "TD" ? c : h("td", {}, c))))))));
}
const num = (x) => h("td", { class: "num" }, x);

// ---------- routing ----------
function route() {
  const hash = location.hash.replace(/^#/, "") || "/";
  const [path, query] = hash.split("?");
  const parts = path.split("/").filter(Boolean);
  document.querySelectorAll("[data-nav]").forEach((a) => a.classList.remove("active"));
  app.replaceChildren();
  let view;
  if (parts[0] === "task" && parts[1]) view = taskView(decodeURIComponent(parts[1]), new URLSearchParams(query).get("tab"));
  else if (parts[0] === "ideas") { view = ideasView(); nav("ideas"); }
  else if (parts[0] === "verification") { view = verificationView(); nav("verification"); }
  else if (parts[0] === "run") { view = runView(); nav("run"); }
  else { view = homeView(); nav("home"); }
  app.append(view);
  if (!parts[0] || parts[0] !== "task") window.scrollTo(0, 0);
}
function nav(name) { const a = document.querySelector(`[data-nav="${name}"]`); if (a) a.classList.add("active"); }

// ---------- live CI banner ----------
function ciBanner() {
  const ci = D.ci;
  if (!ci) {
    return h("div", { class: "banner pending" }, h("span", { class: "dot" }),
      h("div", {}, h("b", {}, "Showing the recorded run"),
        h("span", { class: "small muted" }, "Every number below comes from the committed run in the repository. A live re-check on GitHub Actions appears here once it has run.")));
  }
  const tasks = ci.harbor || [];
  const passed = tasks.filter((t) => t.nop === 0 && t.oracle === 1).length;
  const ok = ci.ok && passed === tasks.length;
  return h("div", { class: `banner ${ok ? "" : "fail"}` }, h("span", { class: "dot" }),
    h("div", {},
      h("b", {}, ok ? `Live check passed on GitHub Actions, ${ci.finished}` : `Live check on GitHub Actions, ${ci.finished}: needs attention`),
      h("span", { class: "small" },
        `Unit tests: ${ci.unit_tests}. Harbor on a fresh runner: ${passed} of ${tasks.length} tasks score nop 0.0 and oracle 1.0. Full pipeline dry run: ${ci.dry_run}. `,
        ci.run_url ? ext(ci.run_url, "Open the run and its logs") : null)));
}

// ---------- overview ----------
function homeView() {
  const s = D.summary, m = D.meta;
  const stats = [
    [`${s.accepted} / ${s.requested}`, "tasks accepted, five different kinds of change"],
    ["0.0 → 1.0", "Harbor score without, then with the reference solution, every task"],
    [`${Math.round(s.mutation_min * 100)}–${pct(s.mutation_max)}`, "of deliberately broken solutions caught by the tests"],
    [`${s.solve_solved} / ${s.solve_attempts}`, "blind AI solve attempts passed (Opus, Sonnet, Haiku)"],
    [m.regression_tests.toLocaleString("en-US"), "existing click tests kept green by every solution"],
    [money(s.cost), `model usage for the whole run (${s.calls} calls)`],
  ];
  return h("div", {},
    h("section", { class: "hero" },
      h("span", { class: "eyebrow" }, "Innodata AI Hackathon 2026 · Track 1"),
      h("h1", {}, "Coding Task Factory"),
      h("p", { class: "lead" }, `An automated pipeline that reads a real repository release (${m.repository} ${m.base_ref}), invents features that don't exist yet, and turns each one into a validated Harbor task: a requirement, a reference solution and tests, each proven by code before it is kept.`),
      h("div", { class: "actions" },
        h("a", { class: "btn primary", href: "#tasks" }, "Explore the 5 tasks"),
        ext(m.repo_url, "GitHub repository", "btn"),
        ext(m.video_url, "Demo video (7:50)", "btn"),
        h("a", { class: "btn", href: "#/run" }, "Run it yourself"))),
    ciBanner(),
    h("div", { class: "stats" }, stats.map(([n, l]) => h("div", { class: "stat" }, h("div", { class: "n" }, n), h("div", { class: "l" }, l)))),
    h("section", { class: "section", id: "tasks" },
      h("div", { class: "section-head" }, h("h2", {}, "The 5 generated tasks"),
        h("span", { class: "muted small" }, "Click a task to see what the AI being evaluated gets, the reference solution, the tests and the evidence.")),
      h("div", { class: "grid" }, D.tasks.map(taskCard))),
    h("section", { class: "section" },
      h("h2", {}, "How it works"),
      h("p", { class: "muted" }, "AI steps propose and write; code checks decide. A model can never mark its own work as passing."),
      h("div", { class: "diagram" }, h("img", { src: "img/flow.png", alt: "Pipeline: plan (repository, base and survey, ideas, novelty check, select 5), build and prove each task (author, checks in Docker, mutation test, clarity review, package, Harbor matrix) with a repair loop, then outputs (task packages, evidence, report, AI solve test)", loading: "lazy" })),
      h("div", { class: "steps" },
        h("div", { class: "card" }, h("h3", {}, "1. Plan"), h("p", { class: "small muted" }, `An AI reads the code and proposes ${s.ideas_proposed} features with concrete rules. Anything already upstream is dropped; 5 are picked so they differ in kind, file and wording.`)),
        h("div", { class: "card" }, h("h3", {}, "2. Build and prove"), h("p", { class: "small muted" }, "A coding agent writes the requirement, code and tests. In Docker the new tests must fail without the solution and pass with it, mutants must be caught, and a second model checks the requirement. Failures are repaired automatically.")),
        h("div", { class: "card" }, h("h3", {}, "3. Ship"), h("p", { class: "small muted" }, "Each task is packaged for Harbor 0.25 and must score nop 0.0 and oracle 1.0. Every check can be re-run later without any AI.")))),
    h("section", { class: "section" },
      h("h2", {}, "Architecture"),
      h("div", { class: "diagram" }, h("img", { src: "img/arch.png", alt: "Architecture: inputs, the taskfactory Python package and its modules, external tools (Claude Code, Docker, Harbor), and the run folder outputs", loading: "lazy" }))));
}
function taskCard(t) {
  const solved = t.ai_solve.filter((a) => a.reward === 1).length;
  return h("a", { class: "card", href: `#/task/${encodeURIComponent(t.slug)}` },
    h("h3", {}, t.title),
    h("div", { class: "chips" }, chip(t.category, "blue"), chip(t.primary_file)),
    h("dl", { class: "kv" },
      h("dt", {}, "Feature tests"), h("dd", {}, `${t.fail_to_pass.length}`),
      h("dt", {}, "Mutants caught"), h("dd", {}, `${t.mutation.killed}/${t.mutation.total}`),
      h("dt", {}, "Harbor"), h("dd", {}, rewardChip(t.harbor.nop.reward), " → ", rewardChip(t.harbor.oracle.reward)),
      h("dt", {}, "AI solve test"), h("dd", {}, `${solved} of ${t.ai_solve.length} attempts`)));
}

// ---------- task page ----------
const TABS = [["requirement", "Requirement"], ["solution", "Reference solution"], ["tests", "Feature tests"],
  ["validation", "Validation"], ["solve", "AI solve test"], ["files", "Task files"]];
function taskView(slug, tab) {
  const t = D.tasks.find((x) => x.slug === slug);
  if (!t) return h("div", {}, h("h2", {}, "Task not found"), h("a", { href: "#/" }, "Back to the overview"));
  const active = TABS.some(([k]) => k === tab) ? tab : "requirement";
  const solved = t.ai_solve.filter((a) => a.reward === 1).length;
  const panel = h("div", {});
  const tabs = h("div", { class: "tabs", role: "tablist" }, TABS.map(([k, label]) =>
    h("button", { class: `tab ${k === active ? "active" : ""}`, role: "tab", "aria-selected": String(k === active), type: "button",
      onclick: () => { history.replaceState(null, "", `#/task/${encodeURIComponent(slug)}?tab=${k}`); show(k); } }, label)));
  function show(k) {
    tabs.querySelectorAll(".tab").forEach((b, i) => { const on = TABS[i][0] === k; b.classList.toggle("active", on); b.setAttribute("aria-selected", String(on)); });
    panel.replaceChildren(PANELS[k](t));
  }
  const view = h("div", {},
    h("div", { class: "crumbs" }, h("a", { href: "#/" }, "Overview"), " / ", h("a", { href: "#tasks", onclick: (e) => { e.preventDefault(); location.hash = "#/"; setTimeout(() => document.getElementById("tasks")?.scrollIntoView(), 50); } }, "Tasks"), " / ", t.slug),
    h("h1", { style: "font-size:30px" }, t.title),
    h("div", { class: "chips" }, chip(t.category, "blue"), chip(t.primary_file), chip(`base ${short(t.base_commit)}`), chip(`${D.meta.repository} ${D.meta.base_ref}`)),
    h("div", { class: "result-strip" },
      strip(rewardChip(t.harbor.nop.reward), "Harbor nop (no solution)"),
      strip(rewardChip(t.harbor.oracle.reward), "Harbor oracle (reference)"),
      strip(`${t.fail_to_pass.length}`, "feature tests (fail → pass)"),
      strip(`${t.mutation.killed}/${t.mutation.total}`, "mutants caught"),
      strip(`${(t.review.issues || []).length}`, "clarity issues left"),
      strip(`${solved}/${t.ai_solve.length}`, "AI solve attempts passed")),
    tabs, panel);
  show(active);
  return view;
}
function strip(n, l) { return h("div", { class: "card" }, h("div", { class: "n" }, n), h("div", { class: "l" }, l)); }

const PANELS = {
  requirement: (t) => h("div", {},
    h("div", { class: "panel-note" }, "This instruction.md is the only thing the AI system being evaluated sees, together with the repository at the base commit. ", ext(t.links.instruction, "View on GitHub")),
    markdown(t.instruction)),
  solution: (t) => h("div", {},
    h("div", { class: "panel-note" }, "The reference implementation as a patch against the base commit (code, changelog and docs). Harbor's oracle agent applies it; it must score 1.0. ", ext(t.links.patch, "View on GitHub")),
    code(t.patch, "diff")),
  tests: (t) => h("div", {},
    h("div", { class: "panel-note" }, `The feature tests (${t.test_file}). They are copied in only at grading time; the solver never sees them. `, ext(t.links.tests, "View on GitHub")),
    code(t.tests, "python"),
    h("div", { class: "code-head" }, h("h3", { style: "margin:0" }, `fail_to_pass: ${t.fail_to_pass.length} tests`),
      h("span", { class: "small muted" }, `plus ${t.pass_to_pass_count.toLocaleString("en-US")} existing tests in pass_to_pass that must keep passing`)),
    h("div", { class: "list-scroll" }, t.fail_to_pass.map((x) => h("div", {}, x)))),
  validation: (t) => {
    const hb = (name, r) => h("div", { class: "card" },
      h("h3", {}, name === "nop" ? "Harbor nop (no solution)" : "Harbor oracle (reference solution)"),
      h("dl", { class: "kv" },
        h("dt", {}, "Reward"), h("dd", {}, rewardChip(r.reward)),
        h("dt", {}, "Feature tests"), h("dd", {}, `${r.feature[0]} of ${r.feature[1]} pass`),
        h("dt", {}, "Existing tests"), h("dd", {}, `${(r.regression[0] ?? 0).toLocaleString("en-US")} of ${(r.regression[1] ?? 0).toLocaleString("en-US")} pass`),
        h("dt", {}, "Time"), h("dd", {}, `${fmt(r.seconds, 1)} s`)),
      h("p", { class: "small muted", style: "margin-top:10px" }, "Command:"), command(r.command));
    const m = t.mutation;
    const rv = t.revalidation;
    return h("div", {},
      h("div", { class: "two" }, hb("nop", t.harbor.nop), hb("oracle", t.harbor.oracle)),
      h("h3", { style: "margin-top:26px" }, `Mutation testing: ${m.killed} of ${m.total} caught (${pct(m.score)})`),
      h("p", { class: "small muted" }, "Each mutant is the reference solution with one deliberate bug on a line it adds (flipped comparison, removed raise, changed constant or message). A mutant is caught when a feature test fails."),
      (m.survived || []).length
        ? table(["Survived", "Line", "Change"], m.survived.map((x) => [x.operator, num(`${x.file}:${x.line}`), h("span", { class: "t" }, `${x.original}  →  ${x.mutated}`)]))
        : h("p", {}, chip("none survived", "ok")),
      h("h3", { style: "margin-top:26px" }, "Clarity review"),
      h("p", { class: "small muted" }, "A separate model sees only the requirement and the tests, and lists any test that checks something the requirement does not state."),
      h("div", { class: "card small" }, inlineMd((t.review.summary || "No summary recorded.").replace(/ - /g, "\n- ").replace(/:\n- /, ":\n\n- "), true)),
      h("h3", { style: "margin-top:26px" }, "Re-checked without any AI"),
      rv ? h("div", { class: "chips" }, chip(rv.fail_to_pass_identical ? "fail_to_pass identical" : "fail_to_pass changed", rv.fail_to_pass_identical ? "ok" : "bad"),
        chip(rv.pass_to_pass_identical ? "pass_to_pass identical" : "pass_to_pass changed", rv.pass_to_pass_identical ? "ok" : "bad"),
        chip(`mutation ${pct(rv.mutation_score)}`, "blue"), chip(`nop ${fmt(rv.nop, 1)} · oracle ${fmt(rv.oracle, 1)}`, rv.ok ? "ok" : "bad"))
        : h("p", { class: "muted" }, "Not re-checked."),
      h("h3", { style: "margin-top:26px" }, "The idea it came from"),
      h("div", { class: "card" }, h("p", { class: "small" }, inlineMd(t.idea.summary)), h("p", { class: "small muted" }, inlineMd(t.idea.user_story)),
        h("ul", { class: "small" }, (t.idea.behaviours || []).map((b) => h("li", {}, inlineMd(b))))),
      h("p", { class: "small muted", style: "margin-top:14px" }, `Authoring rounds: ${t.rounds.length} (repairs: ${Math.max(t.rounds.length - 1, 0)}). Harbor lint findings: ${t.lint_findings}. `, ext(t.links.evidence, "Full evidence JSON")));
  },
  solve: (t) => h("div", {},
    h("div", { class: "panel-note" }, "A Claude Code agent got only instruction.md and a clean copy of click at the base commit (no history, no tests, no solution). Its patch was graded by this task's own Harbor verifier. Session logs were audited: no attempt looked at the task's tests or solution."),
    table(["Model", "Attempt", "Reward", "Feature tests", "Regressions", "Turns", "Time", "Cost", "Patch"],
      t.ai_solve.map((a) => [a.model, num(a.attempt), h("td", {}, rewardChip(a.reward)), num(`${a.feature[0]}/${a.feature[1]}`), num(a.regressions),
        num(a.turns), num(`${fmt(a.seconds, 0)} s`), num(money(a.cost)), h("td", {}, ext(a.patch_url, `${a.patch_lines} lines`))]))),
  files: (t) => h("div", {},
    h("div", { class: "panel-note" }, "The rest of the Harbor task package. ", ext(t.links.folder, "Open the task folder on GitHub")),
    h("div", { class: "code-head" }, h("h3", { style: "margin:0" }, "task.toml")), code(t.task_toml, "ini"),
    h("div", { class: "code-head" }, h("h3", { style: "margin:0" }, "environment/Dockerfile")), code(t.dockerfile, "dockerfile"),
    h("div", { class: "code-head" }, h("h3", { style: "margin:0" }, "tests/test.sh")), code(t.test_sh, "bash")),
};

// ---------- run report ----------
function ideasView() {
  const s = D.summary, v = D.variation;
  const statusChip = (st) => chip(st, st === "selected" ? "ok" : st === "spare" ? "blue" : st === "already upstream" ? "bad" : "");
  return h("div", {},
    h("h1", {}, "Run report"),
    h("p", { class: "lead" }, `One run of the pipeline on ${D.meta.repository} ${D.meta.base_ref}: ${s.ideas_proposed} ideas proposed, ${s.accepted} tasks accepted, ${s.dropped} dropped, ${s.calls} model calls, ${money(s.cost)}.`),
    h("section", { class: "section" },
      h("h2", {}, "All ideas the AI proposed"),
      h("p", { class: "small muted" }, "A novelty check compares each idea with the upstream changelog and later commits. The selection keeps categories distinct, at most two tasks per file, and no two ideas with more than 0.3 wording overlap."),
      table(["Idea", "Category", "Main file", "Status", "Novelty check"], D.ideas.map((i) => [
        h("details", {}, h("summary", {}, inlineMd(i.title)), h("ul", { class: "small" }, i.behaviours.map((b) => h("li", {}, inlineMd(b))))),
        i.category, h("span", { class: "t" }, i.primary_file), h("td", {}, statusChip(i.status)), h("span", { class: "small muted" }, i.novelty)]))),
    h("section", { class: "section" },
      h("h2", {}, "Variation of the selected tasks"),
      h("div", { class: "chips" }, v.categories.map((c) => chip(c, "blue"))),
      h("p", { class: "small muted" }, `Main files: ${v.primary_files.join(", ")}. Highest wording overlap between two tasks: ${v.max_pair_similarity} (limit 0.3).`),
      table(["Task A", "Task B", "Wording overlap"], v.pairs.map((p) => [h("span", { class: "t" }, p.a), h("span", { class: "t" }, p.b), num(p.similarity)]))),
    h("section", { class: "section" },
      h("h2", {}, "Model usage"),
      table(["Stage", "Calls", "Time", "Cost"], D.stages.map((st) => [st.stage, num(st.calls), num(`${fmt(st.seconds / 60, 1)} min`), num(money(st.cost))])),
      h("p", { class: "small muted", style: "margin-top:8px" }, `Served by ${(s.models_served || []).join(", ")}. Total ${money(s.cost)} in ${s.model_minutes} minutes of model time; the whole run took about 10 minutes with 3 tasks built in parallel.`)));
}

// ---------- verification ----------
function verificationView() {
  const s = D.summary, ci = D.ci;
  const models = D.ai_solve.map((x) => x.model);
  return h("div", {},
    h("h1", {}, "Verification"),
    h("p", { class: "lead" }, "Every claim on this site is backed by a check you can repeat. Recorded results come from the committed run; the live check re-runs Harbor on a fresh GitHub Actions runner."),
    ciBanner(),
    ci && ci.harbor ? h("section", { class: "section" }, h("h2", {}, "Live Harbor check on GitHub Actions"),
      table(["Task", "nop", "oracle", "Passed"], ci.harbor.map((x) => [h("span", { class: "t" }, x.task), h("td", {}, rewardChip(x.nop)), h("td", {}, rewardChip(x.oracle)), h("td", {}, x.nop === 0 && x.oracle === 1 ? chip("yes", "ok") : chip("no", "bad"))]))) : null,
    h("section", { class: "section" },
      h("h2", {}, "Harbor matrix (recorded)"),
      table(["Task", "nop", "oracle", "Feature tests with solution", "Existing tests"], D.tasks.map((t) => [
        h("a", { href: `#/task/${t.slug}?tab=validation` }, t.slug), h("td", {}, rewardChip(t.harbor.nop.reward)), h("td", {}, rewardChip(t.harbor.oracle.reward)),
        num(`${t.harbor.oracle.feature[0]}/${t.harbor.oracle.feature[1]}`), num(`${t.harbor.oracle.regression[0].toLocaleString("en-US")}/${t.harbor.oracle.regression[1].toLocaleString("en-US")}`)]))),
    h("section", { class: "section" },
      h("h2", {}, "Re-checked without any AI"),
      h("p", { class: "small muted" }, "taskfactory revalidate rebuilt the environment, re-derived the test lists, re-ran mutation testing and the Harbor matrix from the recorded candidates."),
      table(["Task", "fail_to_pass", "pass_to_pass", "Mutation", "Harbor"], D.tasks.map((t) => { const r = t.revalidation || {}; return [
        h("span", { class: "t" }, t.slug), h("td", {}, chip(r.fail_to_pass_identical ? "identical" : "changed", r.fail_to_pass_identical ? "ok" : "bad")),
        h("td", {}, chip(r.pass_to_pass_identical ? "identical" : "changed", r.pass_to_pass_identical ? "ok" : "bad")), num(pct(r.mutation_score || 0)),
        h("td", {}, chip(`nop ${fmt(r.nop, 1)} · oracle ${fmt(r.oracle, 1)}`, r.ok ? "ok" : "bad"))]; }))),
    h("section", { class: "section" },
      h("h2", {}, "AI solve test"),
      h("p", { class: "small muted" }, `Three Claude models, two attempts per task, each given only the requirement and a history-free copy of click. Graded by each task's own Harbor verifier. Audit: ${s.audit_calls} tool calls checked, ${s.audit_flagged ? s.audit_flagged + " flagged" : "none"} looked at a task's tests or solution.`),
      table(["Task", ...models], D.tasks.map((t) => [h("a", { href: `#/task/${t.slug}?tab=solve` }, t.slug),
        ...models.map((m) => h("td", {}, t.ai_solve.filter((a) => a.model === m).map((a) => rewardChip(a.reward)).reduce((acc, el) => (acc.length ? [...acc, " ", el] : [el]), [])))])),
      h("div", { style: "height:14px" }),
      table(["Model", "Fully solved", "Mean reward", "Median turns", "Agent time", "Cost"], D.ai_solve.map((x) => [x.model, num(`${x.solved}/${x.attempts}`), num(fmt(x.mean_reward, 2)), num(x.median_turns), num(`${x.minutes} min`), num(money(x.cost))])),
      h("div", { class: "card", style: "margin-top:14px" }, h("h3", {}, "What this shows"),
        h("p", { class: "small" }, "Every requirement is complete: all three models reached 1.0 from the requirement alone, so nothing the tests check is missing from it."),
        h("p", { class: "small", style: "margin:0" }, "These five tasks are easy for current models: they do not separate a small model from a large one. The solve test is built to serve as the filter for harder tasks (keep the ones a small model fails and a large one passes)."))));
}

// ---------- run it yourself ----------
function runView() {
  const m = D.meta;
  return h("div", {},
    h("h1", {}, "Run it yourself"),
    h("p", { class: "lead" }, "The prototype is a command-line pipeline. Three ways to see it work, from fastest to the full run."),
    h("section", { class: "section" },
      h("h2", {}, "1. In your browser, with GitHub Codespaces"),
      h("p", { class: "muted" }, "Opens a ready environment with Docker, Python 3.12, Harbor 0.25 and a clone of click. Free GitHub accounts include Codespaces hours."),
      h("div", { class: "actions", style: "margin:12px 0 16px" }, ext(m.codespaces_url, "Open in GitHub Codespaces", "btn primary")),
      h("p", { class: "small muted" }, "When it has started, run Harbor on all 5 tasks (nop 0.0 and oracle 1.0 expected, about a minute per task):"),
      command("taskfactory check runs/click-8.5.1/tasks/*"),
      h("p", { class: "small muted", style: "margin-top:12px" }, "Or the whole pipeline end to end, with a stand-in for the AI (about 2 minutes):"),
      command("python scripts/dry_run.py --repo-path ../click --out runs/dry-run")),
    h("section", { class: "section" },
      h("h2", {}, "2. On your machine"),
      h("p", { class: "muted" }, "Needs Docker, Git and Python 3.12 or later. On Windows use PowerShell (see the README for the two differences) or WSL."),
      command(`git clone ${m.repo_url}.git\ncd innodata-task-factory\ngit clone https://github.com/pallets/click.git ../click\npython3 -m venv .venv && . .venv/bin/activate\npip install -e . pytest\npytest tests\ntaskfactory check runs/click-8.5.1/tasks/*`)),
    h("section", { class: "section" },
      h("h2", {}, "3. The full run, with AI"),
      h("p", { class: "muted" }, "Needs Claude Code logged in (or ANTHROPIC_API_KEY). About 10 minutes and $3.50 for 5 new tasks; the AI invents different features each time, and every one must pass the same checks."),
      command("taskfactory run --repo-path ../click --base 8.5.1 --count 5 --out runs/my-run")),
    h("section", { class: "section" },
      h("h2", {}, "For judges: Harbor directly"),
      command("harbor run -p runs/click-8.5.1/tasks/prompt-max-attempts -a nop -k 1 -o jobs --no-delete -y\nharbor run -p runs/click-8.5.1/tasks/prompt-max-attempts -a oracle -k 1 -o jobs --no-delete -y")));
}

// ---------- boot ----------
fetch("data.json", { cache: "no-cache" }).then((r) => r.json()).then((data) => {
  D = data;
  document.getElementById("foot").replaceChildren(
    h("div", {}, `Data from the committed run: ${D.meta.repository} at ${D.meta.base_ref} (${short(D.meta.base_commit)}). Site built ${D.meta.built}. `,
      ext(D.meta.repo_url, "Source on GitHub"), " · ", ext(D.meta.video_url, "Demo video")));
  window.addEventListener("hashchange", () => { if (location.hash !== "#tasks") route(); });
  route();
}).catch((e) => {
  app.replaceChildren(h("p", {}, "Could not load the run data. ", h("a", { href: "https://github.com/aravind-showcasemetech/innodata-task-factory" }, "See the repository instead.")));
  console.error(e);
});
