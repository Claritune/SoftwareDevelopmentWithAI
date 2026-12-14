# Skill: consolidate

Goal: merge inbox candidates into shared memory without duplicates or contradictions.

For each candidate in `.memory/inbox/`:

1. Find related memories in `.memory/memories/` (same or overlapping scope, shared tags, similar title).
2. Decide one action and state the reason in one line:
   - ADD: new information. Create a new memory file.
   - UPDATE: same fact, now more precise or complete. Edit the existing file, update `last_verified`.
   - SUPERSEDE: the old memory is no longer true. Create the new memory with `supersedes: <old-id>`,
     move the old file to `.memory/archive/` and add `superseded_by: <new-id>` to it.
   - NOOP: already covered. Do nothing.
3. Memory file format, `.memory/memories/<id>.md`, where id is `<type>-<short-slug>`:

   ---
   id: gotcha-billing-retry
   type: gotcha
   scope: [src/billing/**]
   tags: [retry, idempotency]
   confidence: confirmed
   source: <inbox file name>
   created: YYYY-MM-DD
   last_verified: YYYY-MM-DD
   supersedes:
   ---
   <1-3 sentences>

4. Delete the processed inbox files.
5. Regenerate `.memory/index.md` from all files in `.memory/memories/`, one line each:
   `- [<id>](memories/<id>.md) | <type> | <scope> | <tags> | <one-line summary>`
6. Show the user a table: candidate, action, reason.
