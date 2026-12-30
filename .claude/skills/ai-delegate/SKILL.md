---
name: ai-delegate
description: Delegate implementation to Codex or Antigravity (Gemini) while Claude only plans and reviews. Use for any code change that is more than trivial (more than about 20 lines or more than one file).
---
# Claude plans, Codex or Antigravity builds, Claude reviews

Goal: spend as few Claude tokens as possible. Every AI finds the state in files.

## When not to delegate
Do the work yourself if any of these is true:
- tiny change (one file, about 20 lines)
- plan mode or read-only task
- secrets, authentication, production data or deployment are involved
- neither builder is available (say so in one line)

## Builders
- **Codex** (check: `codex login status`): normal code changes.
- **Antigravity** (check: `command -v agy`): documentation, tests, mechanical edits, and
  whenever Codex is missing or at its usage limit. If the user names a builder, use it.

## 1. Prepare
- Read `STATUS.md`. Note `git status --short`; do not mix in foreign uncommitted changes.
- Add `.ai/` to `.git/info/exclude` if it is not there.

## 2. Plan
Read only what you need. Write `.ai/plan.md`, at most 40 lines:
Goal / Files / Steps / Acceptance criteria / Test command / Out of scope.

## 3a. Implement with Codex
Sandbox is `workspace-write`, unless the environment variable `AI_DELEGATE_SANDBOX`
names another one. In bash append `< /dev/null`. Allow a long timeout.

    codex exec --sandbox workspace-write --ephemeral -o .ai/result.md "Implement .ai/plan.md exactly. Follow AGENTS.md, but do not commit or push. Finish with at most 10 lines: what changed, what is open." > .ai/codex.log 2>&1

Read only `.ai/result.md`. On failure read the last 30 lines of the log, never all of it.
If Codex reports a usage limit, use Antigravity.

## 3b. Implement with Antigravity

    agy --add-dir "$PWD" --print-timeout 20m -p "Implement .ai/plan.md exactly. Follow AGENTS.md. Edit files only: do not run commands, commit or push." > .ai/agy.log 2>&1 < /dev/null

Its output can be empty, so judge the result by `git status` and `git diff`, never by the
log alone. If nothing changed or a permission was denied, read the last 30 lines of the
log, then use the other builder or do it yourself. Never add
`--dangerously-skip-permissions` unless the user asks for it.

## 4. Test and review
Run the test command; show only failing lines. Then `git diff --stat` and `git diff`,
plus new files. Check against the acceptance criteria only.

## 5. Rework
At most 2 rounds (update the plan, run the builder again). Then fix it yourself.

## 6. Hand over
Update `STATUS.md` (state only, no to-do lists), file open tasks and problems as GitHub issues,
then commit as the project rules say.
Tell the user in a few lines which builder did what, the test result and what is open.

## Without Claude
If Claude is out of quota, any AI can continue: read `AGENTS.md`, `STATUS.md`
and `.ai/plan.md` (local only, so put the next step into the GitHub issue).
