---
name: review
description: "University course secretary: writes today's daily brief for a semester from Todoist and the secretary logs, read-only, one line per item. Use when the student asks for today's brief, what is due or overdue in their courses, or a morning overview of the semester."
argument-hint: "[semester id, e.g. s1_w2026]"
model: haiku
allowed-tools: Read, Glob, Grep, Write, Bash(date *), Bash(python3 *scripts/dates.py *), Bash(python3 *scripts/brief_data.py *), Bash(python3 *scripts/readme_check.py *), mcp__plugin_todoist_todoist__find-tasks, mcp__plugin_todoist_todoist__find-projects
---

# secretary: review

Plugin root: `${CLAUDE_PLUGIN_ROOT}`.

Read-only. The files you may write are today's brief and one temporary TSV file in the system temp directory (never under `Courses/`). Never call a Todoist write tool, never edit a file, never move anything and never touch `in/`: the brief only suggests fixes as one-line commands, and the student applies them.

The brief costs seconds to read: one line per item. The scripts do the arithmetic and the grouping (`brief_data.py`, `dates.py`, `readme_check.py`) and you copy their output. The one comparison you make yourself is the text order of ISO dates (`2026-11-02` sorts before `2026-11-09`), and only where a step says so. Do not count, sort or work out days by hand.

## Step 0: Resolve scope

The root is the nearest folder, starting at the working directory and walking up to the filesystem root, whose `secretary.yaml` has a top-level `semesters` key. A `secretary.yaml` with a top-level `semester` key is a semester config, not the root. If no root is found, stop and tell the student to run `/secretary:setup`.

1. Today: `date +%F` is `<today>`. The heading date: `date "+%A %d.%m.%Y"`.
2. Read the global config (`<root>/secretary.yaml`).
3. **Semester.** `$ARGUMENTS` is optional:
   - a semester id: that semester;
   - empty and the working directory is inside a semester folder: that semester;
   - empty otherwise: the semester whose `start` is not after `<today>` and whose `end` is not before it, comparing the ISO dates as text.
   - No semester range contains today: stop and tell the student to run `/secretary:configure`.
4. Read the semester config (`<semester>/secretary.yaml`). Later steps need two things from it: `todoist.project` and the folder path of each unit (a course without modules, or a module): `<semester>/<course folder>`, or `<semester>/<course folder>/<module folder>` for a module.
5. Read `${CLAUDE_PLUGIN_ROOT}/reference/templates/brief.md`: the sections of the brief, in order.
6. If `<semester>/out/daily_briefs/` does not exist, stop and tell the student to run `/secretary:setup`.

## Step 1: Collect (read-only)

1. **Last brief.** List `<semester>/out/daily_briefs/`. Brief names are `YYYY-MM-DD.md`; take the newest one whose date is before `<today>`, comparing as text. Read its last line, `nudged: <value>`. A `<value>` that is a date is the last README nudge. When there is no such line, or the value is not a date (`none`), there has been no nudge yet.
   `<since>` is the date of that brief. When there is no earlier brief, it is the `date=` value of `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py offset --date <today> --days -7`.
2. **Todoist.** `find-projects` with `searchText` set to `todoist.project`, and take the project whose name is exactly that. If none is, stop and tell the student that the project is not in Todoist and to run `/secretary:setup`. Then:
   - `find-tasks` with the project's `projectId` and `limit` 100 lists the open tasks. Follow `cursor` while `hasMore` is true.
   - Write the open tasks to a temporary TSV file, for example `/tmp/secretary-open-tasks.tsv`, one line per task in the order the tool returns them, with the columns `id<TAB>content<TAB>due<TAB>priority<TAB>labels<TAB>section`. Copy the values the tool returns, except `due`. `due` is the task's due date as `YYYY-MM-DD`, or as `YYYY-MM-DDTHH:MM` when it has a time. For a recurring task it is the next due date, never the recurrence text (such as `every week`). It is empty when the task has no due date. `brief_data.py` refuses any other form.
3. **Logs and run files.** Their names begin with the run date (`YYYY-MM-DDTHHMM_…`). In `<semester>/out/` and in `<root>/out/` (in global scope a log may also sit there; keep only the operations of this semester), list `*.run.json` and `*.md`, and keep the names whose first ten characters are `<since>` or later, comparing as text. Read only those. Read each run once, by its run id (the name before `.run.json` or `.md`): the `.run.json` when there is one, the `.md` log otherwise.
   - **Changes**: the create, update and reopen operations of those runs.
   - **Older pending file ops**: Grep `"status": "pending"` in `out/*.run.json` of the semester and of the root, listing the matching files. A match can be a Todoist op, so read only the `file_ops` of the matching files, and count a file only when a `file_ops` item has `status: pending`. `leave` items count as unfiled.
4. **Inboxes.** List the non-dotfiles in `<semester>/in/` and in `<root>/in/`. Check whether `in/.secretary-run.json` exists in either; if it does, read its `mode`, its `phase` and the `questions` items whose `answer` is `null` (the open questions). Its files belong to that run, so list the run, not the files.
5. **README nudge.** When there has been no nudge yet, or the last nudge date is before the `date=` value of `dates.py offset --date <today> --days -7` (comparing as text), run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/readme_check.py <unit path>/README.md` for each unit of the semester. Read its `unknown:` lines whatever the exit code. A nudge is due only when at least one unit has unknown fields; otherwise there is no nudge this time.

## Step 2: Write the sections

1. Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/brief_data.py --today <today> --file <the TSV>`. Exit 0 prints one of three things:
   - groups, in this order, only the non-empty ones: `## Overdue (n)`, `## Today (n)`, `## Next 7 days (n)`, `## Next 14 days (n)`, each with one line per item; then, when some task has a stale priority, a last line `## Stale priorities (n): <ids>`;
   - only the `## Stale priorities` line;
   - the word `none`.

   Paste the groups unchanged, headings and lines, below the brief's title. When the output has no group, write `none` there. Put the `## Stale priorities` line after Needs you. Never change the lines, the counts or the order.

   Exit 2: the message on stderr names the problem. Blank the `due` of the line it names, run the script once more, and if it fails again, show the message and stop.
2. **Changed since last brief** and **Needs you**: one line per item, no counts, `none` under a section with no items.
   - Changed: each create, update or reopen found in Step 1, as `- <what changed> · <title>`.
   - Needs you: each unfiled file or pending file op, an open run and each open question. Each line names the item and the command that deals with it, for example `- Lab_2.pdf is unfiled · /secretary:file`. A file named by a pending or `leave` file op needs `/secretary:file`; a file in `in/` that no op names is new material and needs `/secretary:process`; an open run is resumed with `/secretary:<mode>`.
3. **README nudge**: when Step 1 found unknown fields, one line per unit: the unit, the unknown fields, and `Run /secretary:intro <UNIT>.`, then the last line `nudged: <today>`. Otherwise write `none` under the heading, and make the last line `nudged:` followed by the date of the last nudge, or `none` when there has been no nudge yet.

Keep the sections you write within about 250 words, in plain sentences, with no emojis. The script's output is copied whole and is outside that limit.

## Step 3: Write

Write `<semester>/out/daily_briefs/YYYY-MM-DD.md` with today's date, in the layout of the template with its comment lines removed. If today's brief already exists, replace it: it is regenerated each time. Do not touch any other file. The check is that the file exists and ends with a `nudged:` line.

## Final message

The path of the brief, and nothing else.
