---
name: onboard
description: Backlog run of the secretary pipeline for one unit (a course or a module). Turns the material in the semester in/ folder for that unit into Todoist tasks, after a plan the user confirms. Use to onboard a course or module, or catch up on its earlier material, e.g. "onboard IDSE" or "onboard CPC".
argument-hint: <unit code, e.g. IDSE or CPC>
disable-model-invocation: true
allowed-tools: Read, Write, Edit, Glob, Grep, Agent, Bash(python3 *scripts/validate_config.py *), Bash(python3 *scripts/move_files.py *), Bash(python3 *scripts/priority.py *), Bash(python3 *scripts/plan_summary.py *), Bash(python3 *scripts/run_status.py *), Bash(*scripts/to_text.sh *), Bash(python3 *scripts/scan.py *), Bash(python3 *scripts/digest_check.py *), Bash(python3 *scripts/readme_check.py *), Bash(python3 *scripts/render_description.py *), Bash(python3 *scripts/append_summaries.py *), Bash(python3 *scripts/dates.py *), Bash(python3 *scripts/keydates.py *), Bash(python3 *scripts/schedule_lookup.py *), Bash(python3 *scripts/batch_inputs.py *), Bash(mkdir -p *), Bash(uuidgen), Bash(mv *), Bash(date *), mcp__plugin_todoist_todoist__find-tasks, mcp__plugin_todoist_todoist__find-completed-tasks, mcp__plugin_todoist_todoist__find-projects, mcp__plugin_todoist_todoist__find-sections, mcp__plugin_todoist_todoist__fetch
---

# secretary: onboard

Runs the shared pipeline in mode `onboard`. One unit per run, so each plan table stays readable. A unit is a course without modules, or a module.

**Argument (required):** `$ARGUMENTS`, a unit code. Match it, case-insensitively, against the `code` of every leaf course, every module and every container in the semester configs.

- **Leaf course or module:** that unit runs.
- **Container:** do not run anything. List its modules (code and folder) and ask which one to onboard.
- **Empty, no match, or several matches:** stop and list the units.

## Step 0: Resolve scope

**Root rule.** The root is the nearest folder, walking up from the working directory, whose `secretary.yaml` has a top-level `semesters` key. The semester config is a `secretary.yaml` in a semester folder with a top-level `semester` key. If no root is found, ask the user for the path to `Courses/` and use that. Never create config in a guessed place.

1. **Semester.** Find the semester whose `secretary.yaml` lists the unit code (course or module).
   - Exactly one match: that is the semester.
   - Several: if the working directory is inside one of them, use that one. Otherwise ask.
   - None: ask the user. Do not guess.
2. Read the global config and the semester config explicitly.
3. Read the unit's README (for a module, `<container>/<module>/README.md`) and the schedule JSON named by `schedule` in the semester config. Then run the **README gate** (`pipeline.md` phase 0, step 3.4): `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/readme_check.py <unit path>/README.md`. If it exits 1 or 2, STOP, show the `missing:` lines (or say that there is no README) and tell the user to run `/secretary:intro <UNIT>` first. Create nothing.
4. Read `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md`: phase 0 and phases 1 to 10.
5. Phase 0 (lock check): if `<semester>/in/.secretary-run.json` exists, do not start a new run. Follow phase 0 of pipeline.md (resume or discard) and ask the user first.

## Steps

Follow `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md` for phases 1 to 10 with `mode: onboard`. Phase details live in that file. This skill adds only the following rules:

1. **Scope of inputs.** Process the material in `in/` that belongs to the unit. If an input clearly belongs to another unit, leave it out and list it in the plan under "not in this run". For a module, course-wide material of its container is listed the same way.
2. **Order.** Chronological, oldest first. This is mandatory in onboard mode.
3. **Past items.** Items whose due date is before today go to the run file's `past[]` (phase 2, step 12), not to tickets. The plan shows them on one line. There is no question for them.
4. **Priorities.** Every task gets a priority from the rule in pipeline.md and task-policy.md, computed by `scripts/priority.py`. The plan shows the reprioritize rows, and approval covers them.
5. **Confirm.** Show the plan table (phase 6) and ask all batched questions in one message. Wait for explicit approval. Without approval, stop; the run file stays in `in/` and can be resumed later.
6. **Apply.** Launch the `secretary:applier` agent with `effort: low`. Its prompt is exactly the three labelled lines of `pipeline.md` phase 7, step 1 (`Run file:`, `Validator:` and `Today:`), with absolute paths and the run date. Do not call any Todoist write tool yourself.
7. **Log, files, close.** Continue with phases 8 to 10 once the applier has finished. If the applier reports failed ops, inputs with a failed op are not moved.
8. **End of run.** Stop when phases 8 to 10 are done. Do not start another unit, even if more material is in `in/`.

## Report

- The `plan_summary.py` output for the run file, which prints the counts. Do not count by hand.
- Files filed, moved to `misc/random_notes/`, and left unfiled.
- Open questions and failed ops, with their errors.
- The path of the run log in `<semester>/out/`.
