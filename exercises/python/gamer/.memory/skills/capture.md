# Skill: capture

Goal: extract candidate memories from the current session.

1. Review this session. Find facts that a teammate starting tomorrow would need:
   - decision: something chosen, with the reason
   - convention: how things are done in this project
   - gotcha: a trap, non-obvious behaviour, hidden dependency
   - context: where things live, how parts connect
2. Skip: things obvious from the code, temporary state ("currently debugging X"),
   personal preferences, secrets, anything not confirmed by the user or the code.
3. Write 3 to 7 candidates to `.memory/inbox/<YYYY-MM-DD>-<author>-<short-topic>.md`:

   ## <short title>
   - type: decision | convention | gotcha | context
   - scope: <path globs, e.g. src/billing/**>
   - tags: <2-4 keywords>
   - confidence: confirmed | observed
   - evidence: <what in this session supports it: file, user statement, test>
   - text: <1-3 sentences, specific and self-contained>

4. Show the user the list. Remove any candidate they reject.
