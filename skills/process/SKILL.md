---
name: process
description: Turns new course material and messages in a semester in/ folder, or in the global Courses/in/ inbox, into Todoist tickets and files the material, after a plan you approve. Run it whenever new material has arrived.
argument-hint: "[semester id, e.g. s1_w2026, or global]"
disable-model-invocation: true
model: sonnet
allowed-tools: Read, Write, Edit, Glob, Agent, Bash(python3 *scripts/validate_config.py *), Bash(python3 *scripts/move_files.py *), Bash(python3 *scripts/priority.py *), Bash(python3 *scripts/plan_summary.py *), Bash(python3 *scripts/run_status.py *), Bash(*scripts/to_text.sh *), Bash(python3 *scripts/scan.py *), Bash(python3 *scripts/digest_check.py *), Bash(python3 *scripts/readme_check.py *), Bash(python3 *scripts/render_description.py *), Bash(python3 *scripts/append_summaries.py *), Bash(python3 *scripts/dates.py *), Bash(python3 *scripts/schedule_lookup.py *), Bash(python3 *scripts/batch_inputs.py *), Bash(mkdir -p *), Bash(uuidgen), Bash(mv *), Bash(wc -c *), mcp__plugin_todoist_todoist__find-tasks, mcp__plugin_todoist_todoist__find-completed-tasks, mcp__plugin_todoist_todoist__find-projects, mcp__plugin_todoist_todoist__find-sections, mcp__plugin_todoist_todoist__fetch
---

# secretary: process

Turns the material in a semester `in/` folder, or in the global `Courses/in/` inbox, into Todoist tickets, then files the material. Any courses and modules of the scope may appear in one run.

Plugin root: `${CLAUDE_PLUGIN_ROOT}`. The rulebooks under `reference/` contain the placeholder as literal text; wherever it appears in a command or path there, use this path.

**Argument (optional):** `$ARGUMENTS`, a semester id such as `s1_w2026`, or `global`. Without it, phase 0 of the pipeline derives the scope from the working directory.

## What to do

Read `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md` in full, then run phases 0 to 10 in order in mode `process`. Its opening section says when to read the other rulebooks.

## What matters most

- Nothing is written to Todoist before the student approves the plan, and only the applier writes: it records each op's status before and after every call, which is what lets a crashed run resume without creating a ticket twice.
- Script output is shown or copied unchanged: the scripts do the counting, the dates and the tables, so the numbers the student sees can be trusted.
- A step that cannot be completed stops the run with the run file left in place: a run file can always be resumed, and a run that carries on past a broken step can create wrong tickets.
- The student's files are moved only by `move_files.py`, and nothing is ever deleted: the material cannot be recreated.

## Final message

The report of phase 10.
