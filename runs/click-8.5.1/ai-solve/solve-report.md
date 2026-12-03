# AI solve test

A Claude Code agent got only each task's `instruction.md` and a clean copy of the repository at the base commit (no history, no tests or solution of the task). Its changes were graded by the task's own Harbor verifier, so each score is the Harbor reward for that agent's patch.

| Task | default | haiku | sonnet |
|---|---|---|---|
| `duration-param-type` | 1.0 (30/30 feature), 1.0 (30/30 feature) | 1.0 (30/30 feature), 1.0 (30/30 feature) | 1.0 (30/30 feature), 1.0 (30/30 feature) |
| `format-table-helper` | 1.0 (19/19 feature), 1.0 (19/19 feature) | 1.0 (19/19 feature), 1.0 (19/19 feature) | 1.0 (19/19 feature), 1.0 (19/19 feature) |
| `group-command-aliases` | 1.0 (19/19 feature), 1.0 (19/19 feature) | 1.0 (19/19 feature), 1.0 (19/19 feature) | 1.0 (19/19 feature), 1.0 (19/19 feature) |
| `option-conflicts-with` | 1.0 (17/17 feature), 1.0 (17/17 feature) | 1.0 (17/17 feature), 1.0 (17/17 feature) | 1.0 (17/17 feature), 1.0 (17/17 feature) |
| `prompt-max-attempts` | 1.0 (17/17 feature), 1.0 (17/17 feature) | 1.0 (17/17 feature), 1.0 (17/17 feature) | 1.0 (17/17 feature), 1.0 (17/17 feature) |

| Model | Served as | Tasks fully solved | Mean reward | Agent time | Cost |
|---|---|---|---|---|---|
| default | claude-opus-5-5 | 10/10 | 1.00 | 8.3 min | $1.85 |
| haiku | claude-haiku-5-5 | 10/10 | 1.00 | 11.2 min | $0.09 |
| sonnet | claude-sonnet-5-5 | 10/10 | 1.00 | 4.0 min | $0.56 |

Audit: 194 tool calls checked. Attempts with a call that named the factory's tasks or candidates, the task's folder, the original clone, or a task-only file (solution.patch, fail_to_pass, pass_to_pass, grading.json): none.

Per attempt: `solve-results.json` (grading detail), `patches/`, `verifier/` (Harbor verifier logs), `transcripts/` (full agent sessions).
