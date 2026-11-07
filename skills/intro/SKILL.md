---
name: intro
description: Introduce one course or module to the secretary plugin. Reads its introduction document (or intro_notes.md) from the unit folder or its misc/, fills the unit README (including group work and submission), and creates a Todoist ticket for every date and obligation the introduction states, after a plan the user confirms. Use before the first onboard of a unit, e.g. "intro IDSE" or "introduce CPC".
argument-hint: <unit code, e.g. IDSE or CPC>
disable-model-invocation: true
allowed-tools: Read, Write, Edit, Glob, Grep, Agent, Bash(mkdir -p *), Bash(uuidgen), Bash(date *), Bash(mv *), Bash(*scripts/to_text.sh *), Bash(python3 *scripts/scan.py *), Bash(python3 *scripts/batch_inputs.py *), Bash(python3 *scripts/digest_check.py *), Bash(python3 *scripts/readme_check.py *), Bash(python3 *scripts/keydates.py *), Bash(python3 *scripts/dates.py *), Bash(python3 *scripts/schedule_lookup.py *), Bash(python3 *scripts/render_description.py *), Bash(python3 *scripts/priority.py *), Bash(python3 *scripts/plan_summary.py *), Bash(python3 *scripts/run_status.py *), Bash(python3 *scripts/validate_config.py *), mcp__plugin_todoist_todoist__find-tasks, mcp__plugin_todoist_todoist__find-completed-tasks, mcp__plugin_todoist_todoist__find-projects, mcp__plugin_todoist_todoist__find-sections, mcp__plugin_todoist_todoist__fetch
---

# secretary: intro

Runs the shared pipeline in mode `intro` for one unit. It turns the course introduction into two things:

- the unit README (`<unit path>/README.md`), the course context the later runs read;
- one Todoist ticket for every date and obligation the introduction states.

**Principle:** every date becomes a ticket. The README is context, not the only place a deadline lives.

**Argument (required):** `$ARGUMENTS`, a unit code. A container's code is never introduced as a whole: list its modules with their codes and folders and ask which one to introduce. An empty argument, no match or several matches: stop and list the units.

## Step 0: Resolve scope

**Root rule.** The root is the nearest folder, walking up from the working directory, whose `secretary.yaml` has a top-level `semesters` key. If no root is found, ask the user for the path to `Courses/`. Never create config in a guessed place.

1. **Semester and unit.** Find the semester whose `secretary.yaml` lists the unit code (course or module). Exactly one: that is the semester. Several: use the one that contains the working directory, otherwise ask. None: ask. The unit path is `<S>/<course-folder>` or `<S>/<course-folder>/<module-folder>`.
2. Read the global config and the semester config explicitly (`pipeline.md` phase 0, step 3), and the unit's `README.md`. Read the schedule JSON too: later steps need it for relative dates.
3. Read `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md`, phase 0 to phase 10, and `${CLAUDE_PLUGIN_ROOT}/reference/task-policy.md`.
4. **No README gate.** This skill writes the README; it does not check it first (`pipeline.md` phase 0, step 3.4 is skipped for `intro`).
5. **Lock check** (`pipeline.md` phase 0, step 4). If `<S>/in/.secretary-run.json` exists, do not start. Show the run with `plan_summary.py` and follow the resume or discard rules there.

## Step 1: Find the sources

Look at the unit folder `<unit path>/` and its `misc/` folder (`<unit path>/misc/`). List the files, and match names case-insensitively.

1. **Introduction document.** A `.pdf`, `.pptx` or `.docx` whose name contains one of these words: `intro`, `introduction`, `Einführung` (or `einfuehrung`), `orga`, `organisation` (or `organization`), `syllabus`, `modulhandbuch`, `kickoff`.
   - Exactly one: use it.
   - Several: ask the user which ones to use (a numbered list; more than one is allowed).
   - None: ask the user for a path, or ask whether to continue with the notes only.
2. **Notes.** `<unit path>/intro_notes.md`. A copy in `<unit path>/misc/intro_notes.md` also counts. Use it if present.
3. **Neither the document nor the notes:** STOP. Say what to add: an introduction document (name it with one of the words above) or an `intro_notes.md` in the unit folder or its `misc/`, then run this command again.

The sources are the inputs of this run. Their `kind` comes from the extension (`routing.md` section 2.2): `.pdf`, `.pptx`, `.docx` are `document`; `intro_notes.md` is `message`. Neither is moved or renamed: intro never files anything.

## Step 2: Interpret the sources

Follow `pipeline.md` phase 1 (steps 1, 2, 5, 6 and 7 with `Mode: intro`), phase 2, phase 3 and phase 4, with these rules:

- **Run id and run date** come from `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py run-id --unit <unit code> --semester <semester>`. Use the printed `run_id` and `today`; never type them.
- **Out-dir** per source: `${TMPDIR:-/tmp}/secretary/<run_id>/<file name with extension>/`, for example `IDSE_intro.pdf/`.
- **Reading.** Scan every source, then `batch_inputs.py` on the scan.json files (`pipeline.md` phase 1, step 7). Spawn one reader per batch with the Agent `effort` the script printed, and the prompt of phase 1, step 7, sub-step 5, with `Mode: intro`. `digest_check.py` gets `--mode intro`. The reader writes `fact` lines and candidates.
- If a source fails the digest check twice, its items are not created; ask the user as `pipeline.md` phase 1, step 7 says.
- **Candidates** are read from `digest.json` only (phase 2, step 3). Every candidate becomes an item, dated or not. Do and Submit dates follow phase 2, step 4. Keys are assigned (phase 2, step 8) and duplicates merged (step 9).
- **The detail filter (phase 2, step 6) is not applied in intro:** every item becomes a ticket, whatever the unit's detail level. `resource` items are still not tasks; they go to `filtered[]` with reason "resource is not a task".
- **Lecture reviews do not apply.** Skip phase 2, step 3's lecture-review rule even if a deck is a lecture deck.
- **Relative dates** are resolved as in phase 2, step 10 (`schedule_lookup.py`). An unresolved one is a question.
- **Past items** (phase 2, step 12) go to `past[]`. There is no question for them.
- **Phase 3** reconciles with Todoist, read-only, as usual.
- **Phase 4 (files)** is skipped: `file_ops` is `[]`.

**Facts** come from the `facts` list of each digest. The README needs them (step 3).

## Step 3: Build the README

Start from `${CLAUDE_PLUGIN_ROOT}/reference/templates/course-README.md`. Keep its headings and field labels. Write the draft to `<out-dir of the introduction>/README.draft.md`, not into the unit folder yet.

1. **Header fields.** From the config: the code, the Todoist section (`todoist_section`), the folder. For a module, keep the `Module of` line with the container folder. For a leaf course, delete that line.
2. **Facts.** Map each digest fact to its README field:

   | Fact field | README field |
   |---|---|
   | `full_name` | Facts: Full name |
   | `professor` | Facts: Professor(s) (several values joined with `; `) |
   | `contact` | Facts: Contact / office hours |
   | `platform` | Facts: Platform |
   | `assessment` | Facts: Assessment |
   | `exam_format` | Facts: Exam format |
   | `exam_registration` | Facts: Exam registration |
   | `admission` | Facts: Admission requirements |
   | `attendance` | Facts: Attendance |
   | `deliverable_rule` | Recurring rules: Deliverables |
   | `acceptance_procedure` | Recurring rules: Acceptance |
   | `tools` | Recurring rules: Tools to install |
   | `group_work` | Recurring rules: Group work (its first word is the work value: group, individual, split or unknown) |
   | `submission` | Recurring rules: Submission |
   | `team` | Recurring rules: Team |
   | `late_policy` | Recurring rules: Late policy |
   | `terminology` | Terminology (one bullet per fact) |

   - The `value` is copied as it is. Add no fact the digest does not have.
   - Facts from the introduction document come first. A fact from `intro_notes.md` is written after them, labelled `(from your notes)`.
   - **Group work** and **Submission** are required fields under Recurring rules. Fill them from the `group_work` and `submission` facts when the introduction states them. Otherwise leave them for step 4.
   - A field with no fact stays as the template placeholder. `readme_check.py` then reports it (step 6).
   - **Optional fields** (Exam format, Exam registration, Team, Late policy) are never asked. With no fact, write `unknown`; the user can fill them in by hand.
3. **Key dates.** Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/keydates.py <run file>` once the run file exists (step 5). It prints the Key dates table: one row per dated item, with the date, the title, the key and the source. Paste its output as written. The `Key` column is the Todoist key, so the rows match the tickets exactly. Items with no date are not in the table.
4. **What I know so far.** The notes input's digest `summary` as one bullet, followed by its `fact` lines, copied as they are (`field: value`). If there is no notes file, write `none`. Do not write a summary of your own.
5. **Open questions.** `- none` unless step 6 leaves a field open.
6. **Check the draft.** Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/readme_check.py <draft path>`. Its first line is `state: missing|template|partial|complete`. `missing:` lines name fields that are empty; `unknown:` lines name fields that are marked `unknown`. Both are asked in step 4. `complete` with no lines means nothing is asked.

## Step 4: Ask the README questions

The README questions are written into the run file's `questions[]`, not only shown in chat, so a resumed run still has them.

- One question per `missing:` field: `id` `readme-<field>` (for example `readme-professor`), `text` with the field and what is needed (for example "Professor(s)? Names, as the course uses them."), `options` `["skip"]`, `answer` `null`.
- **Group work** and **Submission** are always asked when they are missing or `unknown`, in the same list, with a short hint each:
  - `readme-group-work`: "Group work, in the form `<group | individual | split | unknown> — <details>`: who does the work, who submits, and how members are graded? Example: 'split — everyone does the lab alone, one group upload, all members get the same grade'. Say 'unknown' if you do not know yet."
  - `readme-submission`: "Submission: where and how do you hand in? Example: 'one PDF per group on ILIAS, by the deadline'. Say 'unknown' if you do not know yet."
  The work value of the README (the first word of `Group work`) sets the work labels of the tickets. Those labels are written once the answers are in (phase 6, step 2), so `unknown` adds no label and the plan says so.
  An answer of `unknown` is accepted and the README keeps `unknown`.
- They are asked in one numbered list together with the plan questions (step 5).
- The user answers in the same message as the plan. Write each answer into `questions[].answer` and into the draft. Run `readme_check.py` again.
- Still `missing:` after the answers: ask again once, in one batch. A `skip` leaves the placeholder, and the field is listed under `Open questions` in the README.

## Step 5: Show the plan and ask

1. Write the run file as `pipeline.md` phase 5 says, with `mode: intro`, `file_ops: []`, `phase: awaiting_confirmation`, `projects` and `lookup_since` as usual. `inputs` are the sources of step 1. Add the README questions of step 4 to `questions[]`.
2. Validate it (`validate_config.py --kind run`).
3. Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/plan_summary.py <S>/in/.secretary-run.json` and show its output **verbatim** (`pipeline.md` phase 6, step 1). It is one line per ticket. Use `--details` only when the user asks.
4. Ask **all** questions in one numbered list at the end: the plan questions (phase 6, step 2), the lecture deck date if asked, the README questions (step 4), and the overwrite question of step 5 below when it applies.
5. **Existing README.** Run `readme_check.py` on `<unit path>/README.md` if it exists, and use its `state`:
   - `missing` (no README, or an empty one) or `template` (the untouched template): write the README without a question.
   - `partial` or `complete`: the README holds content. Do not replace it silently. Show what would change, in one line per field that differs, and ask: "replace the README? yes / no". Store the question in `questions[]` as `id` `readme-overwrite`, `options` `["yes", "no"]`. On no, keep the file and write the final draft to `<out-dir>/README.draft.md` only.
6. Wait for the answers. Apply them (write answers into the draft and into `questions[].answer`, update ops the answers affect, validate, run `plan_summary.py` again if any op changed). Approval is an explicit "yes", "apply" or "go" (phase 6, step 4). Anything else is a change request.

## Step 6: Apply, write the README, log and close

1. On approval, set `phase: applying` and write the file (phase 6, step 5).
2. Spawn the applier with the Agent tool, `subagent_type: secretary:applier`, and `effort: low`. Its prompt is exactly the three labelled lines of `pipeline.md` phase 7, step 1 (`Run file:`, `Validator:` and `Today:`), with absolute paths. Do not call any Todoist write tool yourself.
3. When it returns: any `failed` op stops the run (phase 7, step 4). Otherwise run `plan_summary.py` on the run file and show its output (it prints the counts, so do not count by hand).
4. **Write the README** after the applier has finished, so the Key dates rows reflect the ticket statuses. Run `keydates.py` on the run file again for the table (it leaves out failed ops). Write the final draft to `<unit path>/README.md`, or keep the existing one if the user said no.
5. Phase 8: write the log `<S>/out/<run_id>.md` with `reference/templates/log.md`, mode `intro`. The Notes say where the README went (written, kept, or draft path) and list open README fields.
6. **Phase 9 does not run** (no files).
7. Phase 10: set `phase: closed`, validate, and move the run file to `<S>/out/<run_id>.run.json`.

## Step 7: Report

- The README path, and whether it was written, kept or left as a draft. Its open fields, if any.
- The `plan_summary.py` output for the run, which gives the tickets created, the past items, and any failed ones with their errors.
- Open questions and their answers.
- The log path.
- **Next step:** `/secretary:onboard <UNIT>` for the material in `<S>/in/`. Put that material in `in/` before onboarding.
