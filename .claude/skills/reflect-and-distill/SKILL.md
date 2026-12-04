---
name: reflect-and-distill
description: A routine for making lessons last. It has two modes. (1) incident-driven, started on the spot (a problem solved only at the second attempt, a correction from the user, a claim of mine that proved false, a structural defect found by an audit); (2) milestone-driven (distilling at the end of a week or after a large piece of work). A lesson is pushed up the persistence ladder (code contract > skill > memory). Also start it when the user asks you to sum up today's lessons, to look back and make them last, or to reflect and record. It carries a high threshold, so that quantity does not win over quality.
---

# Self-distillation routine (reflect → distill → persist)

Purpose: keep the know-how the work produces, and **grow wiser with compounding**. But **skill bloat (making a skill every time) backfires: it dilutes the triggers and blunts them**, so a strong quality gate is set.

## ★ The within-session working set: against memory fragmentation in long conversations (the professor's remark, 2026-07-09)
Persistence, the subject of this skill, is memory across conversations. This is a separate layer: the live management of the points made, the designs decided and the constraints to keep in this conversation, now. It prevents a failure mode in which, over a long conversation and its compaction, the points thin out, part of a multi-step plan gets dropped, or I contradict myself.
**Principle: a passive file is not a reminder (written and never read, it is nothing). Only a mechanism that re-injects the state into the active context works.**
- **The main line is the task list (TaskCreate/TaskUpdate)**: an active mechanism that the harness surfaces again and again. Pending work always goes here. Update it as you go: started = in_progress, finished = completed. ★ Forgetting to use it is the biggest hole, so use it deliberately.
- **A decision ledger (scratchpad)**: design decisions and caliber constraints that do not fit on the todo list (for example "22 kV = extra-high-voltage layer, decoupled from calibration") get one line each in a decision-ledger in the scratchpad.
- **The discipline of reading back (the crux)**: the ledger **is worth something only once it is read**. **At every chapter change (mark_chapter), and just before reporting to the user, read the standing constraints back once** before writing or answering.
- **Do not make it a skill**: this is a lasting habit, not a triggered procedure, and a new skill dilutes the triggers and backfires. Keep it as one section of this skill (alongside the persistence it already holds).
- **Its boundary**: it fixes dropped commitments, unfinished multi-step plans and self-contradiction. **It does not fix fabrication or unchecked claims** (that is the other remedy, verification-discipline). Two illnesses, two remedies; do not expect one mechanism to cure everything.

## ★ The persistence ladder (the most important principle: push each lesson up to a higher layer)
```
L3 executable contract … an assertion / a shared function / a build-time check / a chain gate. Depends on nobody's memory. The strongest.
L2 skill               … procedural knowledge that is loaded by force when the task type matches.
L1 memory (prose)      … recall is probabilistic. Only single facts and weak lessons.
```
The test question: **"Can this lesson be written in code?"** If it can, do not settle for writing it in memory.
Proof (2026-07-08): the SQL that measures drift had been copied into three files. Two were fixed, and the third (the platform tab) went on showing a false drift of 653.
Writing "remember the exclusion" in L1 was the wrong answer; the right answer was a shared module (= L3). The same day, the trap of unpacking psql's trailing empty field
recurred for the third time (CSRC) although it was already in memory. Prose does not prevent recurrence.

## Incident-driven mode (problem → reflection → persistence; started on the spot)
**Triggers** (these, not everything, to avoid reflection theatre):
a problem solved only at the second attempt / a conclusion corrected by the user / a claim of mine that contradicted the facts / a structural defect found by an audit.
**Procedure** (within five minutes):
1. A light root cause: dig one level down, to which assumption in which step was wrong (a full five whys is not needed).
2. Classify it: a factual pit (data, an API's specification) / a process pit (steps, order) / a cognitive pit (an assumption, too little checking).
3. **Decide its rung**: can it be L3? If so, implement it at once (or open a backlog item). If not, L2 (append to an existing skill), then L1.
4. Deduplicate: look at MEMORY.md, and **prefer updating an existing entry to creating a new one**. When three lessons of one family have built up, promote them to the layer above.
5. Write it as a prescription: not a narrative but **"IF situation THEN action, plus one example"** (recall works by pattern matching).

## Ground rules (break them and the routine degrades)
1. **The default output is memory (feedback or reference), not a skill.** A skill is rare, and goes through the project lead's review. But **anything that can be L3 (a code contract) takes precedence over memory**.
2. **On many days the right answer is to persist nothing.** Do not force one out. "Nothing worth persisting this time" is a good conclusion.
3. **The cadence is weekly, or after a large piece of work** (incident-driven mode is the exception, on the spot). Making skills every day is forbidden.
4. **Do not duplicate what exists.** If updating an existing memory or skill will do, do not create a new one.
5. **Re-verify a recalled memory before using it.** A memory is what was true when it was written (example: an auditor still pointed at old files, and two of its items went stale).

## Procedure
1. **Take stock**: look over the recent work (commits, conversations, pits stepped into) and list the candidate lessons.
2. **Put them through three sieves.** Keep only those that pass all three:
   - **Is it non-obvious?** (not common sense, not already written down)
   - **Will it be reused?** (a situation that will come up again)
   - **Is it unrecorded?** (not in an existing memory or skill)
3. **Choose the form of persistence** (rarer further down):
   - **feedback memory**: a correction or confirmation of how I work (why, and how to apply it). ← the most common.
   - **reference/project memory**: facts, findings, external sources.
   - **An update to an existing skill**: in the same domain, append rather than create.
   - **A "proposal" for a new skill**: only when a pattern **has recurred ≥3 times** and can clearly be written as a procedure. **Do not create it automatically; propose it to the project lead** (something that changes behaviour is not fixed in place without review).
4. **Prune**: merge duplicate memories, correct stale ones, tidy the MEMORY.md index (with [[anthropic-skills:consolidate-memory]]).
5. **Report**: what was persisted, which skills were proposed and what was pruned, in one paragraph to the project lead.

## What makes a good skill (repeated here, as the check for a proposal)
A sharp trigger + non-obvious know-how + recurrence + no overlap with what exists. Anything short of this stays in memory.

## Origin and precedent
This routine is itself an extension of loop engineering (the loop operation in [[project-dt-backlog]]). A good skill in this project: [[validation-under-imperfect-truth]] (methodology). It met "recurred several times or more + non-obvious" and were promoted.
