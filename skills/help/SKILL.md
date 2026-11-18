---
name: help
description: "University course secretary: checks the state of the student's Courses folder and recommends the next secretary command, and explains how the plugin and its commands work. Use when the student asks what to do next with secretary, which secretary command to run, or how secretary works."
model: haiku
allowed-tools: Read, Glob, Grep, Bash(python3 *scripts/readme_check.py *), Bash(python3 *scripts/dates.py *), Bash(date +%F)
---

# secretary: help

Read-only. This skill never writes anything, never edits a file, never moves a file and never calls Todoist. It reads files and reports.

## Step 0: Today and the two cutoffs

The scripts do the date arithmetic; you compare ISO dates as text (`2026-11-02` sorts before `2026-11-09`) and never count days.

1. `date +%F` is `<today>`.
2. `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py offset --date <today> --days -7` prints `date=<D>`: that `<D>` is `<cutoff7>`, for the README nudge.
3. The same with `--days -14` gives `<cutoff14>`, for the long gap.

When a date matters, report the date, not how many days ago it was.

## Step 1: Check the state (read-only)

Say "not found" rather than guessing. Empty `in/` and `out/` folders and README files that still hold placeholders are normal right after setup: they are not problems.

1. **Root.** The root is the nearest folder, starting at the working directory and walking up to the filesystem root, whose `secretary.yaml` has a top-level `semesters` key. A `secretary.yaml` with a top-level `semester` key is a semester config, not the root. If none is found, say so, treat it as "no config" and go to Step 2.
2. **Config.** Does the root `secretary.yaml` exist? List each `<root>/<semester>/secretary.yaml` (Glob `<root>/*/secretary.yaml`). For each semester, list its units: each course, and for a container its modules. Flag any `MOD*_*` folder that has module subfolders (with `lectures/` or `homework/`) that the config does not list as modules.
3. **README check.** For each unit run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/readme_check.py <unit path>/README.md`, where the unit path is `<semester>/<course folder>` or, for a module, `<semester>/<course folder>/<module folder>`. The first line is `state: missing|template|partial|complete`. `complete`: fine. `partial` or `template`: the unit fails, with its `missing:` lines. `missing` (no README, or an empty one): the unit fails, with no README. A failing unit needs `/secretary:intro <UNIT>`.
4. **Unknown fields (nudge).** `unknown:` lines are not failures. Read the last line `nudged: <value>` of the newest brief in `<semester>/out/daily_briefs/` (the newest by the date in its name). A `<value>` that is a date is the last nudge. With no such line, or a value that is not a date (`none`), there has been no nudge yet. When there has been none, or the last nudge is before `<cutoff7>`, give each unit with unknown fields one line: `<UNIT>: <fields> unknown. Run /secretary:intro <UNIT>.` Otherwise say nothing about them. Help writes nothing; the next brief records the nudge.
5. **Per semester** (every semester, or only the one containing the working directory):
   - **Open run.** Does `<semester>/in/.secretary-run.json` exist? If so, read its `mode`.
   - **Pending file ops.** Grep `"status": "pending"` in `<semester>/out/*.run.json` and `<root>/out/*.run.json`, listing the matching files. The pattern also matches Todoist ops and `leave` items, so read the `file_ops` of each matching file. A file op with `status: pending` (a `move` waiting, or a `leave`) is a pending file op: collect the file names.
   - **Files in `in/`.** The non-dotfiles of `<semester>/in/`. The new ones are those that no pending file op names. Name up to five and say "and more" beyond that.
   - **Onboarded units.** Grep `"mode": "onboard"` in `<semester>/out/*.run.json`, listing the matching files. A run file is named `<run id>.run.json` and the run id ends in the unit code, so a unit is onboarded when a matching file name ends in `_<unit code>.run.json`.
   - **Schedule.** The file named by `schedule` in the semester config: does it exist, and does it have at least one event? A skeleton from setup has none.
   - **Brief.** Is there a file named `<today>.md` in `<semester>/out/daily_briefs/`?
   - **Logs.** The newest log in `<semester>/out/` by the date prefix of its name (`*.md` and `*.run.json`). Note its date.
6. **Root inbox.** The non-dotfiles of `<root>/in/` (the new ones as above, up to five names), and whether `<root>/in/.secretary-run.json` exists; if so, read its `mode`.

## Step 2: Recommend the next step

Use the first matching rule, in this order. The order matters: an open run always has files in `in/`, and every pipeline command stops at the run's lock, so the open run must be handled before the files.

1. No config at all: `/secretary:setup`.
2. An open run (a `.secretary-run.json` in an `in/` folder): resume it with `/secretary:<mode>`, the `mode` of the run file. The command's lock check resumes the run at its recorded phase.
3. Config, but no course content (the schedule file is missing or has no events, or module folders that are not listed as modules): put your schedule JSON in `<semester>/misc/schedule/`, run `/secretary:configure` (its Q7, courses and modules, asks about modules), then drop the introduction document into the unit folder or its `misc/` and run `/secretary:intro <UNIT>` for each unit.
4. New files in `in/` (files that no pending file op names): `/secretary:intro <UNIT>` first, then `/secretary:onboard <UNIT>`, when a unit's README fails the check. Otherwise `/secretary:onboard <UNIT>` (a course or module code) for a unit that has not been onboarded, and `/secretary:process` for ongoing material.
5. Pending or unfiled file ops: `/secretary:file`.
6. No brief for today: `/secretary:review`.
7. Long gap (the newest log is dated before `<cutoff14>`): `/secretary:review`, then `/secretary:process` for anything in `in/`.

If no rule matches, say that nothing needs attention.

## Step 3: Print

1. First the one recommended command, and one sentence on why.
2. Then the state as a short list that holds only what needs attention: failing READMEs, nudges, an open run, new files (by name), pending file ops (by file name), no brief today, a long gap (with the date of the newest log). Say nothing about what is fine.
3. Print Overview, Commands and Routines below only when the student asked how secretary works or which commands exist, or when there is no config yet.

## Overview

Secretary turns course material dropped into `in/` folders (slides, PDFs, screenshots, pasted emails and announcements) into Todoist tasks. It files the material into the course folders, writes a log for every run, and writes a short daily brief.

The workflow: once per unit, run `intro` on its introduction document (it fills the unit README and creates a ticket for each date the introduction states). Then drop files into `<semester>/in/`, run `onboard` or `process`, confirm the plan, and read the brief with `review`.

## Commands

| Command | Use it when |
|---|---|
| `/secretary:setup` | Once per semester: runs configure, creates folders, checks the Todoist project and sections (asks before creating any) |
| `/secretary:configure` | Change a setting: language, detail level, semester dates, schedule file, Todoist project, courses and modules, filing mode |
| `/secretary:intro <UNIT>` | Once per unit, before its first onboard: reads the introduction document or `intro_notes.md` (or `.txt`), fills the unit README and creates a ticket for every date it states |
| `/secretary:onboard <UNIT>` | The first run for one course or module's backlog; one unit per run; a container code lists its modules |
| `/secretary:process [semester or global]` | Ongoing material in `in/`; also resumes or discards an unfinished run |
| `/secretary:review [semester]` | Write today's daily brief (read-only) |
| `/secretary:file` | Move files that a run left pending, ask where unfiled files belong, retry failed moves on request |
| `/secretary:help` | This overview and state check (read-only) |

## Routines

**First time**
1. Create the `Courses/` folder and the semester folder (for example `s1_w2026`), or use your existing structure.
2. Run `/secretary:setup`. It asks the configuration questions, including whether a course has modules (for example SaTS1 with CPC, E&P and UML). It creates the missing folders, a schedule skeleton if needed, and matches the names with Todoist, asking before any creation. If the project already has a section for a course under another name (for example `MOD1-03_DS1` for `DS1`), it offers to use that one.
3. Put your schedule JSON in `<semester>/misc/schedule/` (re-run `/secretary:configure` to pick it up).
4. For one unit, put its introduction document (or `intro_notes.md` / `intro_notes.txt`) in the unit folder or its `misc/`, and run `/secretary:intro <UNIT>`. Read the plan, answer the questions, and approve. This fills the unit README and creates the key-date tickets.
5. Drop material for that unit (a course, or a module) into `<semester>/in/`.
6. Run `/secretary:onboard <UNIT>`. Read the plan table, answer the questions, and approve.
7. Repeat steps 4 to 6 for each unit.
8. Use `/secretary:process` for new material and `/secretary:review` for the brief.

**Back after a break**
1. `/secretary:review` for the state of the semester.
2. `/secretary:process` for anything in `in/`, and to resume an open run.
3. `/secretary:file` if files were left unfiled.
