# QRSPI — Answers to Questions

Date: 2026-12-16
Source: user decisions on `questions.md`. Anything not overridden below takes the **default** stated in `questions.md`.

## User decisions (override defaults)

- **Practicalities (F, Q24–Q25) are out of scope.** This is an exercise and nothing will be committed upstream. No concern for repo hygiene beyond keeping the harness working.
- **The harness runs the whole CI loop itself** (Q1): it triggers `scripts/ci.sh` on branches/worktrees for testing purposes, not just analyses existing artifacts.
- **All outputs are local files** (Q17, Q20): bug reports, evidence packs, agent tasks/outputs, verification results, selections — everything lives on disk in a run directory.
- **Conflict resolution is manual for now** (Q16): when selected candidates conflict on merge, the harness stops and reports the conflict; a human resolves it.

## Defaults accepted

All other questions (Q2–Q15, Q18–Q23, Q26) and assumptions A1–A6 are accepted as written in `questions.md`.

## Decisions from Research review (2026-12-16)

- **Lint scope**: candidate verification lints only the files the candidate changes; the integration branch gets the full lint.
- **Workspace**: `exercises/cpp/self-healing-ci/` is the VS Code workspace; Copilot configuration lives in its `.github/`.

## Decisions from Specify review (2026-12-16)

- **V7 load length**: 60 s per candidate is enough.
- **Flake re-runs**: K defaults to 5 and is configurable.
- **Interactions**: always left to the human; the recommender never drops a candidate on its own.

## Decisions from Design review (2026-12-16)

- Accepted: three domain analysts + triage-lead; separate reproducer with one shared repro per bug; advisory reviewer agent; agent files generated from `harness/agents/`.
- **Agent host changes: Claude Code, not Copilot, for now.** Agents run as Claude Code subagents (`.claude/agents/`), steps are slash commands (`.claude/commands/`), workspace rules in `CLAUDE.md`. Copilot and an LLM API stay possible later through the same agent definitions and file contract.

## Decisions from implementation-design review (2026-12-16)

- Workers share one working tree with exclusive file ownership.
- Reports use Jinja2 templates.
- `dev-verify` and `dev-report` split `pipeline/` by file.

## Decision at wave 1 start (2026-12-16): sandbox repo

- The harness does **not** branch or create worktrees in the exercise repo. `heal sandbox init` imports the tracked files of `url-monitor-service/` into a standalone git repo `sandbox/repo/` (branch `main`, one commit naming the source commit). All `heal/*` branches and worktrees belong to the sandbox; the exercise repo is only read. G1 now covers both the real service tree and the sandbox's `main`.
