# Personal rules (all projects)

## Labelled to-dos and recommendations

When a reply lists work still to do or makes recommendations, label each item so I can answer by
label ("do T0 and R2, skip R1"):

- **T0, T1, T2, …** — a thing still to do: work not finished, a step waiting on me or someone else,
  an approval needed. Numbered from T0.
- **R1, R2, R3, …** — a recommendation: something you suggest I decide, change or ask someone. Numbered
  from R1.

Rules:

- The label starts the item's line, in bold: `**T0:** Push the branch …`, `**R1:** I recommend adding …`.
  This applies wherever the item appears in the reply (a bullet, a sentence in a paragraph, a
  closing question). Never put an unlabelled to-do or recommendation in a reply.
- Numbering runs across the whole reply, not per section. A follow-up reply in the same conversation
  starts again at T0 / R1, and in its first line says which earlier labels it closes, if any
  ("Done: T0, R2").
- One item, one label. When an item needs my go-ahead, say so in the item ("needs your OK").
- **End the reply with a summary table** of every T and R in it, in order, each with one short line:

  | #   | Item                                        | Who / waiting on |
  | --- | ------------------------------------------- | ---------------- |
  | T0  | Push the branch; apply the migration on Dev | You: OK the SQL  |
  | R1  | Add the cancellation counter to #3728       | You decide       |

  Skip the table only when the reply has no T or R items.

- **If any item recommends continuing after `/clear` (or in a fresh session)**, put a ready-to-paste
  handoff prompt after the table, in a fenced code block, under the heading "Handoff prompt (paste
  after /clear)". It must stand alone, because the new session sees none of this conversation. Include
  the working directory or worktree and branch, what is done (with commit SHAs), the open T and R
  items that carry over (relabelled from T0 / R1), the decisions already made, and the first concrete
  step.
