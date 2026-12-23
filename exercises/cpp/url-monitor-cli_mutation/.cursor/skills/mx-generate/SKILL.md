---
name: mx-generate
description: "MutantX Phase 2 — Generate realistic code mutants as unified diff patches."
user_invocable: true
arguments:
  - name: files
    description: "Glob pattern(s) for source files to mutate. If omitted, reads from .mutants/detect.json."
    required: false
  - name: count
    description: "Maximum number of mutants to generate per source file. Default: 5."
    required: false
  - name: regen
    description: "Set to \"true\" to force regeneration of mutants, ignoring cached patches."
    required: false
---

# MutantX — Phase 2: Mutant Generation

Read source files and generate realistic code mutations as unified diff patches.

**Key principle:** Generate realistic bugs a developer might actually introduce — off-by-one errors, wrong operator choices, forgotten edge cases, swapped arguments, missing null checks. Avoid trivial or equivalent mutations.

## Input

Read `.mutants/detect.json` for project configuration (language, test command, source files). If it does not exist and `files` is not provided, tell the user to run `/mx-detect` first.

## Check for Cached Mutants

Look for `.mutants/manifest.json` in the project root.

If the manifest does not exist or `regen` is `"true"`, proceed with full generation. Otherwise:

1. Read the manifest's `file_hashes` map.
2. For each source file in scope, compute its current SHA-256 hash with `shasum -a 256 <file>`.
3. Keep mutants for unchanged files; delete and regenerate mutants for changed files; generate mutants for new files; remove mutants and patches for deleted files.
4. Run `patch --dry-run -p1 -i .mutants/patches/NNN.patch` on every kept patch. Discard and regenerate patches that no longer apply.

Report cache status to the user.

## Generating Mutants

For each source file, read the full file and generate up to `count` (default 5) mutants. Each mutant must:

- Change exactly one thing (a single fault).
- Be syntactically valid and compile/parse.
- Be semantically different from the original, not an equivalent mutant.
- Represent a realistic bug.

Apply a mix of these categories:

| Category | Description |
|---|---|
| Arithmetic operator | Change `+` to `-`, `*` to `/`, etc. |
| Relational boundary | Introduce an off-by-one comparison |
| Logical operator | Swap `&&`/`||` or flip boolean logic |
| Negated conditional | Invert a condition |
| Return value | Change what a function returns |
| Removed call | Remove a function call, especially one with side effects |
| Constant mutation | Change numeric or string constants |
| Argument swap | Swap arguments of similar type |
| Exception/error handling | Remove or weaken error handling |
| Collection operation | Change a collection method |
| Early return | Add or remove an early return |
| Null injection | Return or assign null/nil/None/undefined |

Do not mutate type declarations or annotations, imports/exports, comments/docs, logging/debug statements that do not affect control flow, startup-only configuration constants, or dead code.

Before finalizing each mutant, verify it is not equivalent, does not merely cause a compile/type error, and represents behavior a plausible test could catch. If the mutated code is not exercised by tests, note that as a coverage gap.

## Saving Mutants

Create or update:

```text
.mutants/
├── manifest.json
└── patches/
    ├── 001.patch
    └── ...
```

Each patch is a unified diff applicable with `patch -p1`, with correct line numbers and three lines of context. Verify each patch with `patch --dry-run -p1 -i .mutants/patches/NNN.patch`.

Write `.mutants/manifest.json` with version, generation timestamp, configuration, per-file hashes, mutant metadata, and statuses initialized to `pending`. Each mutant should include an ID, file, line, category, description, patch filename, and status.

After saving all patches and the manifest, report how many mutants were generated and in which files.

## .gitignore

After creating `.mutants/`, check whether it is in `.gitignore`. If not, ask the user whether they want to add it.
