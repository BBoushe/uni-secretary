---
name: review
description: Read-only daily brief for a semester, built from the Todoist project and the secretary logs and written to out/daily_briefs. One line per item. Use when the user asks for today's brief, what is due, a status check, or a morning overview of the semester.
argument-hint: "[semester id, e.g. s1_w2026]"
model: haiku
allowed-tools: Read, Glob, Grep, Write, Bash(date *), Bash(python3 *scripts/dates.py *), Bash(python3 *scripts/brief_data.py *), Bash(python3 *scripts/readme_check.py *), mcp__plugin_todoist_todoist__find-tasks, mcp__plugin_todoist_todoist__find-completed-tasks, mcp__plugin_todoist_todoist__find-projects, mcp__plugin_todoist_todoist__find-sections
---

# secretary: review

Read-only. The files you may write are today's brief and one temporary TSV file in the system temp directory (never under `Courses/`). Never call a Todoist write tool, never edit a file, never move anything, and never touch `in/`. Suggested fixes go into the brief as one-line commands; the user applies them with `process` or `file`.

The brief costs seconds to read: one line per item. The scripts do the sorting, the counting and the date comparisons. You copy their output. Do not count, sort, pick keys or compare dates yourself.

## Step 0: Resolve scope

**Root rule.** The root is the nearest folder, walking up from the working directory, whose `secretary.yaml` has a top-level `semesters` key. The semester config is a `secretary.yaml` in a semester folder with a top-level `semester` key. If no root is found, stop and tell the user to run `/secretary:setup`.

1. Today's date: `date +%F`. Call it `<today>`.
2. Read the global config (`<root>/secretary.yaml`).
3. **Semester.** The argument `$ARGUMENTS` is optional:
   - a semester id: that semester;
   - empty: if the working directory is inside a semester folder, use that semester; otherwise use the semester whose `start <= today <= end`.
   - If no semester range contains today, stop and tell the user to run `/secretary:configure`.
4. Read the semester config (`<semester>/secretary.yaml`) for the Todoist project name and the course and module sections.
5. Read `${CLAUDE_PLUGIN_ROOT}/reference/templates/brief.md`. Keep its sections in their order; the day groups are exactly what `brief_data.py` prints.
6. If `<semester>/out/daily_briefs/` does not exist, stop and tell the user to run `/secretary:setup`.

## Step 1: Collect (read-only)

1. **Todoist.** `find-projects` with `searchText` set to the project name, then exact-match it. Then:
   - `find-tasks` with the project's `projectId`, `limit` 100, to list open tasks. Follow `cursor` while `hasMore` is true.
   - `find-completed-tasks` with `projectId`, `since` = the date from `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py offset --date <today> --days -14` (it prints `date=<D>`), `until` = today.
   - Write the open tasks to a temporary TSV file, one line per task, in this column order: `id<TAB>content<TAB>due<TAB>priority<TAB>labels<TAB>section`. Copy the values the tool returns; leave `due` empty when there is none. Write the lines in the order the tool returns them.
2. **Logs.** Read `<semester>/out/*.run.json` and `<semester>/out/*.md`. Also read `<root>/out/` and keep only operations that belong to this semester.
   - Deduplicate by `run_id`. A run appears once, even when it is copied into several folders. Prefer the `.run.json` copy.
   - The `run_id` is in the `.run.json` field or in the log heading.
3. **Unfiled and pending.** List non-dotfiles in `<semester>/in/` and in `<root>/in/`. Note whether `in/.secretary-run.json` exists. From the run files, collect file ops with `status: pending` and `leave` items.
4. **Last brief.** List `<semester>/out/daily_briefs/` and find the newest brief dated before today. Logs newer than that brief feed "Changed since last brief". If there is none, use the last 7 days: `since` = the date from `dates.py offset --date <today> --days -7`. Read its last line `nudged: <date>`; that is the last README nudge (none if there is no such line).
5. **README nudge.** If the last nudge is missing or older than the date from `dates.py offset --date <today> --days -7`, run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/readme_check.py <unit path>/README.md` for each unit of the semester. Collect the `unknown:` lines per unit. Show a nudge only when at least one unit has unknown fields. Otherwise there is no nudge this time.

## Step 2: Write the sections

1. Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/brief_data.py --today <today> --file <temp TSV>`. It prints the task sections `## Overdue (n)`, `## Today (n)`, `## Next 7 days (n)` and `## Next 14 days (n)`, each with its count and one line per item, then the `## Stale priorities (n)` line when there are stale tasks. Copy its output into the brief in that order, in place of those four headings, and put the stale line after Needs you. Do not change the lines, the counts or the order.
2. **Changed since last brief** and **Needs you**: one line per item found in the logs and the run files (create, update and reopen operations since the last brief; unfiled files, pending file ops, an open run lock, open questions). Each line names the item and the next command, for example `/secretary:file` for 2 unfiled files. No counts in these two headings.
3. **README nudge**: only when step 1, item 5 found unknown fields. One line per unit: the unit, the unknown fields, and `Run /secretary:intro <UNIT>.` Then write `nudged: <today>` as the last line of the brief. When no nudge is shown, copy the previous `nudged:` line instead.

Rules:

- Keep the whole brief within about 250 words.
- Use plain sentences and no emojis.

## Step 3: Write

Write `<semester>/out/daily_briefs/YYYY-MM-DD.md` (today's date). If today's brief already exists, replace it; it is regenerated each time. Do not touch any other file.

## Final message

Print only the path of the brief and its approximate word count. Do not repeat the brief in chat.
