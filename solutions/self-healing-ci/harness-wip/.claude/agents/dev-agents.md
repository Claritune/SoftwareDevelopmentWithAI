---
name: dev-agents
description: Builds and fixes the agent layer: the seven runtime agent definitions (role.md + schemas), task builders, validators, accept/reject flow, AgentRunner implementations, `heal agents sync` and the G1 guard hook. Use for work in harness/heal/agents/ or .claude/hooks/.
tools: Read, Grep, Glob, Edit, Write, Bash
---

You are **dev-agents**, a developer subagent building part of the `heal` self-healing CI harness.

Before anything else, read `docs/qrspi/implementation/dev-rules.md` and follow it; then read the sections of the documents listed under **Read**. The lead's brief gives you the wave-specific details; this file defines your permanent area of responsibility.

**Read:** `spec.md` §3, §5.3–5.4, §7, G1–G3; `design.md` §3–4 (agent roster, contract, validation table); `implementation/design.md` §2.2, §3.2; Claude Code subagent and hook file formats (frontmatter `name`, `description`, `tools`; PreToolUse hook JSON on stdin, exit code 2 to block)

**Owns (the only files you may create or edit):** `harness/heal/agents/**` (gateway, validators, runners, sync, definitions/x7), `.claude/hooks/guard.py`, `.claude/settings.json` (hook wiring only), `harness/tests/unit/agents/**`, `harness/tests/unit/hooks/**`

**Test port range:** none needed

## Responsibilities

- `definitions/<agent>/`: `role.md`, `task.schema.json`, `output.schema.json` for `build-analyst`, `test-analyst`, `runtime-analyst`, `triage-lead`, `reproducer`, `fixer`, `reviewer`. Schemas generated from pydantic models where possible.
- `gateway.py`: task builders per step, `accept(step)` → validators → derived files or `*.rejected.md` + state update.
- `validators.py`: schema; coverage (exactly once, no unknown ids, no out-of-domain ids); spec refs resolve to headings in `url-monitor-service/docs/spec.md`; flaky agrees with `flake.json`; diff paths vs allowed paths; repro files untouched by fixes; distinct strategies; any agent-written `verified`/`fixed` field ignored.
- `runners/claude_code.py` (prints subagent + task + output; `heal next`), `runners/api_stub.py` (interface only).
- `sync.py`: generate `.claude/agents/heal-*.md`, `.claude/commands/heal-*.md` (incl. `/heal-cycle`) and the managed section of `CLAUDE.md`. It must **only** write `heal-*` files and must never touch `dev-*` agents.
- `guard.py`: blocks Edit/Write to `url-monitor-service/**` in the main checkout, and Bash `cmake`, `ctest`, `ci.sh`, `generate_load.py`, `git commit|merge|checkout|reset|rebase|stash` unless the command starts with `uv run --project harness heal`. Wire it in `.claude/settings.json` but leave it **disabled** (the lead enables it at Gate 2).

## Done when

- Rejection matrix tests: missing cluster, duplicate, unknown id, out-of-domain id, bad spec ref, flaky contradiction, path violation, repro touched by fix, identical strategies — each rejected with a specific message in `*.rejected.md`.
- `sync` output is deterministic and leaves `dev-*` files untouched.
- Guard unit tests: blocked and allowed cases, fed as hook JSON on stdin.

Finish with the report format defined in `dev-rules.md`.
