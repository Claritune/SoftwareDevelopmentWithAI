---
name: memory-auto-capture
description: Reviews the just-finished task and decides whether it produced decisions, conventions, gotchas, or context worth saving to the shared project memory in `.memory/`. If it did, writes candidates to `.memory/inbox/` via `.memory/skills/capture.md`; if not, says so in one line. Use at the end of every task, when the stop hook asks for a memory check, or when the user says "capture memories", "remember this", or "save to memory".
---

# Memory auto-capture

Runs after every task. Most tasks produce nothing worth remembering, so the default outcome is "nothing to capture". Be strict.

## Step 1: Triage

Look back over this conversation only. A fact qualifies only if **all** of these are true:

- **Useful to a teammate** starting a different task tomorrow, not just to this conversation.
- **Not obvious from the code**: reading the file wouldn't tell you it, or wouldn't tell you *why*.
- **Durable**: still true next month. No "currently debugging", no work-in-progress state.
- **Verified**: the user said it, or you confirmed it in code, tests, or command output. No guesses.
- **Safe**: no secrets, credentials, personal data, or personal preferences.

Signals that usually qualify:

- The user explained *why* something is done a certain way ("we use X because Y").
- The user corrected you, or rejected an approach you proposed.
- You hit a trap: a hidden dependency, surprising behaviour, a test that fails for a non-obvious reason.
- A design choice was made between alternatives.
- The user changed or contradicted something already in `.memory/index.md`. Always capture this, so consolidate can supersede the old memory.

Signals that do not qualify: routine edits, formatting, renames, answering a question by reading code, anything already listed in `.memory/index.md` with the same meaning.

## Step 2: Act

- **Nothing qualifies:** reply with exactly one line, `Memory check: nothing worth capturing.` Do not create any files.
- **1 or more qualify:** follow `.memory/skills/capture.md` to write them to `.memory/inbox/`. Up to 7 candidates are fine. If only 1 or 2 qualify, write only those and don't pad to reach 3. Use `agent` as the author in the file name unless the user's name is known.

Never edit `.memory/memories/` or `.memory/index.md` here. Consolidation is a separate, human-reviewed step: `.memory/skills/consolidate.md`.

## Step 3: Report

Show a short list: title, type, and one-line text for each candidate. End with:
`Review .memory/inbox/, then run "Follow .memory/skills/consolidate.md" to merge.`
