# `docs/knowledge/`: knowledge for handover (an export of working memory)

What is here is **the memory of the conversations that built this pipeline, exported as documents** (2026-07-31, 24 notes).

## Why it lives in the repository

An agent's memory is **stored under a key derived from the path**. Moving the folder, creating a git worktree or going to another host **changes the key, and the memory does not follow**. In one measured case the main checkout had 27 memory notes and the worktree created inside it had **0**.

Files inside the repository, by contrast, travel wherever the code goes. Hence:

> **Knowledge needed for a handover goes into documents in the repository, not into memory.**

## Reading order and precedence

| order | what | nature |
|---|---|---|
| 1 | `CLAUDE.md` | **the current instructions. This wins first** |
| 2 | `docs/ARCHITECTURE.md` `docs/DATA_CONTRACT.md` `docs/REJECTED.md` | the current structure, disciplines and rejection ledger |
| 3 | **this `knowledge/`** | **a record of its time**: where the history and the reasons live |

**Where they disagree, 1 and 2 win.** What is here is "what was true when it was written", not a guarantee about now.

## Rules for using it (ignoring them does harm)

1. **Check every `file:line` claim against the actual file before using it.** For example, one note said a firewall violation at `analysis/unified/engine.py:51-52` was "still live", but that file had disappeared in the clean-room migration. **Trust it and go to fix it, and you chase something that does not exist.**
2. **`docs/key_numbers.json` wins on figures.** The figures here are the values of their time.
3. **Do not edit these notes directly.** When the present changes, fix `CLAUDE.md` or the relevant document under `docs/`, and if needed add the history here as an addendum.
4. **No personal content is included.** Two notes about the user's career were deliberately left out of the export, because the repository may be handed to companies or reviewers.

## What is in it

| kind | count | content |
|---|---|---|
| `feedback_*` | 10 | **disciplines** and where they came from: why each prohibition exists (isolating validation data, the ban on leave-one-out, verification discipline, visual proofing, method uniformity, global UX consistency, language). These now live in the private repository `pgdt-ops` (see `INDEX.md`) |
| `project_*` | 12 | **decisions and history**: the migration, portability, modernisation, the canonical accuracy figures, the macro constraint, methodology, database operations, the product roadmap, front-end modernisation, national unification |
| `reference_*` | 2 | design guidance (the explorer) and the national public data sources |

The discipline notes are valuable because they record **why each rule exists**. Seen alone, the prohibitions look restrictive, but each was earned by a failure.
