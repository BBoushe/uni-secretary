---
name: process
description: Ongoing run of the secretary pipeline over a semester in/ folder or the global Courses/in/ inbox. Turns new course material and messages into Todoist tasks after a plan the user confirms, then files the material. Use for weekly or as-needed processing of new material, e.g. "process my inbox".
argument-hint: "[semester id, e.g. s1_w2026, or global]"
disable-model-invocation: true
allowed-tools: Read, Write, Edit, Glob, Grep, Agent, Bash(python3 *scripts/validate_config.py *), Bash(python3 *scripts/move_files.py *), Bash(python3 *scripts/priority.py *), Bash(python3 *scripts/plan_summary.py *), Bash(python3 *scripts/run_status.py *), Bash(*scripts/to_text.sh *), Bash(python3 *scripts/scan.py *), Bash(python3 *scripts/digest_check.py *), Bash(python3 *scripts/readme_check.py *), Bash(python3 *scripts/render_description.py *), Bash(python3 *scripts/append_summaries.py *), Bash(python3 *scripts/dates.py *), Bash(python3 *scripts/keydates.py *), Bash(python3 *scripts/schedule_lookup.py *), Bash(python3 *scripts/batch_inputs.py *), Bash(mkdir -p *), Bash(uuidgen), Bash(mv *), Bash(date *), mcp__plugin_todoist_todoist__find-tasks, mcp__plugin_todoist_todoist__find-completed-tasks, mcp__plugin_todoist_todoist__find-projects, mcp__plugin_todoist_todoist__find-sections, mcp__plugin_todoist_todoist__fetch
---

# secretary: process

Runs the shared pipeline in mode `process`. Any courses and modules in the scope may appear in one run. Every row of the plan names its unit (course or module).

## Step 0: Resolve scope

**Root rule.** The root is the nearest folder, walking up from the working directory, whose `secretary.yaml` has a top-level `semesters` key. The semester config is a `secretary.yaml` in a semester folder with a top-level `semester` key. If no root is found, ask the user for the path to `Courses/` and use that. Never create config in a guessed place.

1. **Scope.** The argument `$ARGUMENTS` is optional:
   - a semester id (for example `s1_w2026`): semester scope, that semester's `in/`;
   - `global`: global scope, the root's `in/`;
   - empty: derive from the working directory. Inside a semester folder means semester scope. At the root or in its `in/` means global scope. Otherwise ask.
2. Read the global config (`<root>/secretary.yaml`) explicitly, and the semester config of every semester involved.
3. Read the README of every unit (course, or module under its container) in the semesters involved, and the schedule JSON named by `schedule` in each of their semester configs. Run the **README gate** on each README (`pipeline.md` phase 0, step 3.4): `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/readme_check.py <unit path>/README.md`. An incomplete or missing README (exit 1 or 2) does not stop the run. It adds one question for that unit, id `readme-<CODE>`, options `["ok"]`, which tells the user to run `/secretary:intro <CODE>`.
4. Read `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md`: phase 0 and phases 1 to 10. For global scope, also read `${CLAUDE_PLUGIN_ROOT}/reference/routing.md` section 4 (Semester resolution, global scope only).
5. Phase 0 (lock check): if `in/.secretary-run.json` exists in the scope, stop. Tell the user which run is open (its `run_id`, `phase`, and how many ops are `done`). Ask: resume or discard. Follow phase 0 of pipeline.md for the chosen option. Do not start a new run until the lock is gone.

## Steps

Follow `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md` for phases 1 to 10 with `mode: process`. Phase details live in that file. This skill adds only the following rules:

1. **Order and priorities.** Chronological, oldest first, so newer information overrides older. Priorities are refreshed for every open task in the semester projects, not only the tasks this run touches, using the rule in task-policy.md and `scripts/priority.py` on the project's task list; the plan shows the reprioritize rows.
2. **Confirm.** Show the plan table (phase 6) and ask all batched questions in one message. Wait for explicit approval. Without approval, stop; the run file stays in `in/` and can be resumed later.
3. **Apply.** Launch the `secretary:applier` agent with `effort: low`. Its prompt is exactly the three labelled lines of `pipeline.md` phase 7, step 1 (`Run file:`, `Validator:` and `Today:`), with absolute paths and the run date. Do not call any Todoist write tool yourself.
4. **Log, files, close.** Continue with phases 8 to 10 once the applier has finished. Inputs with a failed op are not moved.
5. **Filing mode.** Follow `filing.mode` as pipeline.md describes. With `off`, leave the file ops pending for `/secretary:file`.

## Report

Finish with a short summary:

- The `plan_summary.py` output for the run file, which prints the counts. Do not count by hand.
- Files filed, moved to `misc/random_notes/`, and left unfiled, and any pending for `/secretary:file`.
- Open questions and failed ops, with their errors.
- The path of the run log in `out/`.
