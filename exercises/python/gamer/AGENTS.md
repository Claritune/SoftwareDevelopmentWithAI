# Agent Rules

- Always work only within the current project directory. Do not read, modify, or execute commands in parent, sibling, or external directories.

## Project memory

This project keeps shared long-term memory in `.memory/`.

Recall (start of every task):
- Read `.memory/index.md`.
- Load only memories whose `scope` matches the files you will touch, or whose tags match the task. Load at most 5.
- Tell the user which memories you loaded.
- If a memory conflicts with what you see in the code, trust the code and tell the user. The memory may be stale.

Capture (end of every task):
- Follow the `memory-auto-capture` skill (`.cursor/skills/memory-auto-capture/SKILL.md`). It decides whether anything is worth saving and writes candidates to `.memory/inbox/` only.

Writing:
- Never edit `.memory/memories/` or `.memory/index.md` directly. Use `.memory/skills/capture.md`, then `.memory/skills/consolidate.md`.
- Only store facts that are useful to other developers on this project and that will still be true next month.
- Never store secrets, credentials, personal data, personal preferences, or guesses you have not verified.
