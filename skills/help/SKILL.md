---
name: help
description: Explain what the secretary plugin does, check the current state of the Courses folder and recommend the next step. Use when the user asks for help, what to do next, how secretary works, or which command to run.
allowed-tools: Read, Glob, Grep, Bash(python3 *scripts/readme_check.py *)
---

# secretary: help

Read-only. This skill never writes anything, never edits a file, never moves a file and never calls Todoist. It only reads files and reports.

## 1. Overview

Secretary turns course material dropped into `in/` folders (slides, PDFs, screenshots, pasted emails and announcements) into Todoist tasks. It files the material into the course folders, writes a log for every run, and writes a short daily brief.

The workflow: once per unit, run `intro` on its introduction document (it fills the unit README and creates a ticket for each date the introduction states). Then drop files into `<semester>/in/`, run `onboard` or `process`, confirm the plan, and read the brief with `review`.

## 2. Check the current state (read-only)

1. **Root.** Find the root: the nearest folder, walking up from the working directory, whose `secretary.yaml` has a top-level `semesters` key. If none is found, say so and go to step 3 with "no config".
2. **Config.** Report whether the root `secretary.yaml` exists, and list each `<root>/<semester>/secretary.yaml` found (Glob `<root>/*/secretary.yaml`). For each semester, list its units: each course, and for a container its modules. Flag any `MOD*_*` folder that has module subfolders (with `lectures/` or `homework/`) the config does not list as modules.
   **README check (read-only).** For each unit, run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/readme_check.py <unit path>/README.md`. Read the first line, `state: missing|template|partial|complete`. `complete`: the README is complete. `partial` or `template`: list the unit with its `missing:` fields. `missing` (no README, or an empty one): list the unit as having no README. Report the units that fail, by name; these need `/secretary:intro <UNIT>`.
   **Unknown fields (nudge).** `unknown:` lines are not failures. Read the last line `nudged: <date>` of the newest brief in `<semester>/out/daily_briefs/`. If there is no such line, or it is more than 7 days old, print one line per unit with unknown fields: `<UNIT>: <fields> unknown. Run /secretary:intro <UNIT>.` Otherwise print nothing about them. Help writes nothing; the next brief records the nudge.
3. **Per semester** (all of them, or only the one containing the working directory):
   - number of files in `<semester>/in/` (non-dotfiles);
   - whether `<semester>/in/.secretary-run.json` exists (an unfinished run);
   - the schedule file named by `schedule` in the semester config: whether it exists, and whether it has at least one event (a skeleton from setup has none);
   - the README check result for each unit (step 2), so the user sees which units still need `intro`.
4. **Root inbox.** Count files in `<root>/in/`, and check for `<root>/in/.secretary-run.json`.
5. **Pending file ops.** Grep `"status": "pending"` in `<semester>/out/*.run.json`. Count the runs that have any, and note any `leave` items.
6. **Brief.** The newest file in `<semester>/out/daily_briefs/` by its date in the name. Say whether there is a brief for today's date.
7. **Logs.** The newest log in `<semester>/out/` by the date prefix of its name (`*.md` and `*.run.json`). Report the date and how many days ago it was.

Report the findings as a short list. Say "not found" rather than guessing. Empty `in/` and `out/` folders and README files that still hold placeholders are normal right after setup: report them as such, not as errors.

## 3. Recommend the next step

Use the first matching rule, in this order:

1. No config at all → run `/secretary:setup`.
2. Config, but no course content (the schedule file is missing or has no events, or module folders not listed as modules) → put your schedule JSON in `<semester>/misc/schedule/`, re-run `/secretary:configure` (its Q7 asks about modules), then drop the introduction document into the unit folder or its `misc/` and run `/secretary:intro <UNIT>` for each unit.
3. Files in `in/` for a unit whose README fails the check → `/secretary:intro <UNIT>` first, then `/secretary:onboard <UNIT>`. Otherwise `/secretary:onboard <UNIT>` (a course or module code) for the first run of a unit; `/secretary:process` for ongoing material.
4. Unfinished run (lock file present) → resume it with the skill named by the run file's `mode`: `onboard`, `process` or `intro`. That skill's lock check resumes the run at its recorded phase.
5. Unfiled files or pending file ops → `/secretary:file`.
6. No brief for today → `/secretary:review`.
7. Long gap (newest log more than 14 days old) → `/secretary:review`, then `/secretary:process` for anything in `in/`.

Name the single recommended command first, then one sentence on why.

## 4. Commands

| Command | Use it when |
|---|---|
| `/secretary:setup` | Once per semester: runs configure, creates folders, checks the Todoist project and sections (asks before creating any) |
| `/secretary:configure` | Change a setting: language, detail level, semester dates, schedule file, Todoist project, courses and modules, filing mode |
| `/secretary:intro <UNIT>` | Once per unit, before its first onboard: reads the introduction document or `intro_notes.md`, fills the unit README and creates a ticket for every date it states |
| `/secretary:onboard <UNIT>` | The first run for one course or module's backlog; one unit per run; a container code lists its modules |
| `/secretary:process [semester or global]` | Ongoing material in `in/`; also resumes or discards an unfinished run |
| `/secretary:review [semester]` | Write today's daily brief (read-only) |
| `/secretary:file` | Move files that a run left pending, ask where unfiled files belong, retry failed moves on request |
| `/secretary:help` | This overview and state check (read-only) |

## 5. Routines

**First time**
1. Create the `Courses/` folder and the semester folder (for example `s1_w2026`), or use your existing structure.
2. Run `/secretary:setup`. It asks the configuration questions, including whether a course has modules (for example SaTS1 with CPC, E&P and UML), and whether the Todoist project and sections already exist. It creates the missing folders, a schedule skeleton if needed, and reconciles Todoist, asking before any creation.
3. Put your schedule JSON in `<semester>/misc/schedule/` (re-run `/secretary:configure` to pick it up).
4. For one unit, put its introduction document (or `intro_notes.md`) in the unit folder or its `misc/`, and run `/secretary:intro <UNIT>`. Read the plan, answer the questions, and approve. This fills the unit README and creates the key-date tickets.
5. Drop material for that unit (a course, or a module) into `<semester>/in/`.
6. Run `/secretary:onboard <UNIT>`. Read the plan table, answer the questions, and approve.
7. Repeat steps 4 to 6 for each unit.
8. Use `/secretary:process` for new material and `/secretary:review` for the brief.

**Back after a break**
1. `/secretary:review` for the state of the semester.
2. `/secretary:process` for anything in `in/`, and to resume an open run.
3. `/secretary:file` if files were left unfiled.
