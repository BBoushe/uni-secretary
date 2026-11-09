---
name: onboard
description: Turns the backlog of one course or module in the semester in/ folder into Todoist tickets and files the material, after a plan you approve. Run it once per unit, after /secretary:intro.
argument-hint: <unit code, e.g. IDSE or CPC>
disable-model-invocation: true
model: sonnet
allowed-tools: Read, Write, Edit, Glob, Agent, Bash(python3 *scripts/validate_config.py *), Bash(python3 *scripts/move_files.py *), Bash(python3 *scripts/priority.py *), Bash(python3 *scripts/plan_summary.py *), Bash(python3 *scripts/run_status.py *), Bash(*scripts/to_text.sh *), Bash(python3 *scripts/scan.py *), Bash(python3 *scripts/digest_check.py *), Bash(python3 *scripts/readme_check.py *), Bash(python3 *scripts/render_description.py *), Bash(python3 *scripts/append_summaries.py *), Bash(python3 *scripts/dates.py *), Bash(python3 *scripts/schedule_lookup.py *), Bash(python3 *scripts/batch_inputs.py *), Bash(mkdir -p *), Bash(uuidgen), Bash(mv *), Bash(wc -c *), mcp__plugin_todoist_todoist__find-tasks, mcp__plugin_todoist_todoist__find-completed-tasks, mcp__plugin_todoist_todoist__find-projects, mcp__plugin_todoist_todoist__find-sections, mcp__plugin_todoist_todoist__fetch
---

# secretary: onboard

Turns the material of one unit (a course without modules, or one module) that is waiting in the semester `in/` folder into Todoist tickets, then files the material. One unit per run keeps the plan short enough to check.

Plugin root: `${CLAUDE_PLUGIN_ROOT}`. The rulebooks under `reference/` contain the placeholder as literal text; wherever it appears in a command or path there, use this path.

**Argument (required):** `$ARGUMENTS`, the code of one unit, for example `IDSE` or `CPC`. Phase 0 of the pipeline resolves it to a unit and its semester.

## What to do

Read `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md` in full, then run phases 0 to 10 in order in mode `onboard`. Its opening section says when to read the other rulebooks.

## What matters most

- Nothing is written to Todoist before the student approves the plan, and only the applier writes: it records each op's status before and after every call, which is what lets a crashed run resume without creating a ticket twice.
- Script output is shown or copied unchanged: the scripts do the counting, the dates and the tables, so the numbers the student sees can be trusted.
- A step that cannot be completed stops the run with the run file left in place: a run file can always be resumed, and a run that carries on past a broken step can create wrong tickets.
- The student's files are moved only by `move_files.py`, and nothing is ever deleted: the material cannot be recreated.

## Specific to this command

- The README gate stops the run when the unit's README is missing or incomplete: tickets take their group-work and submission details from the README, and `/secretary:intro <UNIT>` fills it.
- The run ends after phase 10. Do not start another unit, even when more material is left in `in/`.

## Final message

The report of phase 10.
