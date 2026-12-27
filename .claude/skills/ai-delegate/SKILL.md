---
name: ai-delegate
description: Delegate implementation to Codex while Claude only plans and reviews. Use for any code change that is more than trivial (more than about 20 lines or more than one file).
---
# Claude plans, Codex builds, Claude reviews

Goal: spend as few Claude tokens as possible. Every AI finds the state in files.

## When not to delegate
Do the work yourself if any of these is true:
- tiny change (one file, about 20 lines)
- plan mode or read-only task
- secrets, authentication, production data or deployment are involved
- `codex login status` fails (say in one line that Codex is not available)

## 1. Prepare
- Read `STATUS.md`. Note `git status --short`; do not mix in foreign uncommitted changes.
- Add `.ai/` to `.git/info/exclude` if it is not there.

## 2. Plan
Read only what you need. Write `.ai/plan.md`, at most 40 lines:
Goal / Files / Steps / Acceptance criteria / Test command / Out of scope.

## 3. Implement
Sandbox is `workspace-write`, unless the environment variable `AI_DELEGATE_SANDBOX`
names another one. In bash append `< /dev/null`. Allow a long timeout.

    codex exec --sandbox workspace-write --ephemeral -o .ai/result.md "Implement .ai/plan.md exactly. Follow AGENTS.md, but do not commit or push. Finish with at most 10 lines: what changed, what is open." > .ai/codex.log 2>&1

Read only `.ai/result.md`. On failure read the last 30 lines of the log, never all of it.
If Codex reports a usage limit, finish the work yourself or ask the user.

## 4. Test and review
Run the test command; show only failing lines. Then `git diff --stat` and `git diff`,
plus new files. Check against the acceptance criteria only.

## 5. Rework
At most 2 rounds (update the plan, run step 3 again). Then fix it yourself.

## 6. Hand over
Update `STATUS.md` (state, next step, open problems), then commit as the project rules say.
Tell the user in a few lines what Codex did, the test result and what is open.

## Without Claude
If Claude is out of quota, any AI can continue: read `AGENTS.md`, `STATUS.md`
and `.ai/plan.md` (local only, so write the next step into `STATUS.md`).
