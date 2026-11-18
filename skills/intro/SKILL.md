---
name: intro
description: Reads the introduction of a course or module (or your own notes), fills the unit README and creates Todoist tickets for the dates it states, after a plan you approve. Run it first for a new unit, before /secretary:onboard.
argument-hint: <unit code, e.g. IDSE or CPC>
disable-model-invocation: true
model: sonnet
allowed-tools: Read, Write, Edit, Glob, Agent, Bash(mkdir -p *), Bash(uuidgen), Bash(mv *), Bash(wc -c *), Bash(*scripts/to_text.sh *), Bash(python3 *scripts/scan.py *), Bash(python3 *scripts/batch_inputs.py *), Bash(python3 *scripts/digest_check.py *), Bash(python3 *scripts/readme_check.py *), Bash(python3 *scripts/keydates.py *), Bash(python3 *scripts/dates.py *), Bash(python3 *scripts/schedule_lookup.py *), Bash(python3 *scripts/render_description.py *), Bash(python3 *scripts/priority.py *), Bash(python3 *scripts/plan_summary.py *), Bash(python3 *scripts/run_status.py *), Bash(python3 *scripts/validate_config.py *), mcp__plugin_todoist_todoist__find-tasks, mcp__plugin_todoist_todoist__find-completed-tasks, mcp__plugin_todoist_todoist__find-projects, mcp__plugin_todoist_todoist__find-sections, mcp__plugin_todoist_todoist__fetch
---

# secretary: intro

Turns the introduction of one unit (a course without modules, or one module) into two things: the unit README (`<unit path>/README.md`), the course context that later runs read, and Todoist tickets for the dates and obligations the introduction states.

Plugin root: `${CLAUDE_PLUGIN_ROOT}`. The rulebooks under `reference/` contain the placeholder as literal text; wherever it appears in a command or path there, use this path.

**Principle:** every date that is still ahead becomes a ticket; the README is context, not the only place a deadline lives. A date already in the past is recorded in `past[]` and gets no ticket (phase 2 **Past filter**).

**Argument (required):** `$ARGUMENTS`, the code of one unit, for example `IDSE` or `CPC`. Phase 0 of the pipeline resolves it to a unit and its semester.

## What to do

Read `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md` in full, then do Steps 0 to 9 below in order. They run the pipeline's phases in mode `intro`, as the `intro` column of its Mode differences table says, and add what only this command does.

## What matters most

- Nothing is written to Todoist before the student approves the plan, and only the applier writes: it records each op's status before and after every call, which is what lets a crashed run resume without creating a ticket twice.
- Script output is shown or copied unchanged: the scripts do the counting, the dates and the tables, so the numbers the student sees can be trusted.
- A step that cannot be completed stops the run with the run file left in place: a run file can always be resumed, and a run that carries on past a broken step can create wrong tickets.
- The student's files are moved only by `move_files.py`, and nothing is ever deleted: the material cannot be recreated.

## Step 0: Scope

Run phase 0 in mode `intro`, including the schedule (relative dates need it). The README gate is skipped: this command writes the README.

Done when phase 0 has found the root, the unit and its semester `<S>`, loaded and validated the configs, and the **Lock check** found no open run (or the student chose to resume or discard), and the unit's Todoist section exists under the name in the config (phase 0, step 5). A resumed run continues at the step of its recorded phase: `awaiting_confirmation` at the plan in Step 5, `applying` at Step 6, `logging` at Step 8.

## Step 1: Find the sources

Look in `<unit path>/` and in `<unit path>/misc/`. Match file names case-insensitively.

1. **Introduction document.** A `.pdf`, `.pptx` or `.docx` whose name contains one of these words: `intro`, `introduction`, `Einführung` (or `einfuehrung`), `orga`, `organisation` (or `organization`), `syllabus`, `modulhandbuch`, `kickoff`.
   - Exactly one: use it.
   - Several: ask which ones to use (a numbered list; more than one is allowed).
   - None: ask for a path, or ask whether to continue with the notes only.
2. **Notes.** A file named `intro_notes.md` or `intro_notes.txt`, in `<unit path>/` or `<unit path>/misc/`. Use every one that is present.
3. **Neither the document nor the notes:** stop. Say what to add: an introduction document (named with one of the words above) or an `intro_notes.md` (or `.txt`) in the unit folder or its `misc/`, then run this command again.

The sources are the inputs of this run and replace phase 1 **Inventory** and **Awaiting-filing check** of `in/`. Their kind comes from the extension (phase 1 **Kind**): `.pdf`, `.pptx` and `.docx` are `document`, the notes file is `message`. Record `size_bytes` of every source as phase 1 **Size** says. The sources are never moved or renamed: intro files nothing.

Done when every source is named by its absolute path and has its `size_bytes`.

## Step 2: Read and interpret

Get `<run_id>`, `<today>` and `<work>` first (`dates.py run-id`, as Conventions says). Then run phase 1 from **Kind** on, then phases 2 and 3, with the `intro` column of the Mode differences table. Every input and every item belongs to the unit being introduced. Phase 4 does not run: `file_ops` is `[]`.

Done when every source has a valid digest, or is a question ("could not read <file> reliably"), and phases 2 and 3 are complete.

## Step 3: Draft the README

Start from `${CLAUDE_PLUGIN_ROOT}/reference/templates/course-README.md` and keep its headings and field labels. Write the draft to `<work>/README.draft.md`, one fixed place for the whole run, not into the unit folder.

1. **Header fields.** From the config: the code, the Todoist section (`todoist_section`) and the folder. For a module keep the `Module of` line with the container folder; for a leaf course delete that line.
2. **Facts.** Each `digest.json` has a `facts` list of `{"field", "value", "pages", "quote"}` entries. Map each entry to its README field by `field`:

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

   - Copy each `value` as it is and add no fact the digests do not have.
   - Facts from the introduction document come first. A fact from the notes file is written after them, labelled `(from your notes)`.
   - A field with no fact keeps the template placeholder; `readme_check.py` reports the required ones, and Step 4 asks for them.
   - The optional fields (Exam format, Exam registration, Team, Late policy) are never asked. With no fact, write `unknown`; the student can fill them in by hand.
3. **Key dates.** Keep the template's empty table until Step 7: `keydates.py` can only fill it once the tickets exist.
4. **What I know so far.** The digest `summary` of the notes input as one bullet, then its `facts` entries, one line each, as `field: value`. Without a notes file, write `none`. Write no summary of your own.
5. **Open questions.** `- none` for now; Step 5 changes it when a field stays open.
6. **Check the draft.** Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/readme_check.py <work>/README.draft.md`. Its output is `state: missing|template|partial|complete`, then `work: <group|individual|split|unknown>`, then one `missing: <field>` line for each required field that is empty or still a placeholder, one `unknown: <field>` line for each required field marked `unknown`, and `ok` when the state is `complete`. It exits 0 only when `complete`; exit 1 with `missing:` lines is the normal case here.

Done when the draft file exists and `readme_check.py` has printed its `state:` line.

## Step 4: README questions

Build every question now, so that Step 5 writes all of them into `questions[]`: a resumed run still has them. Each has `id`, `text`, `options` and `answer: null`.

- One question for each `missing:` line of the check, with `options` `["skip"]`: `skip` is the one fixed reply, and any other reply is the value itself. The `id` is `readme-full-name`, `readme-professor`, `readme-platform`, `readme-assessment`, `readme-deliverables`, `readme-group-work` or `readme-submission`. The `text` names the field and what is needed, for example "Professor(s)? Names, as the course uses them."
- Group work and Submission are also asked when they are listed under `unknown:`. Use these `text` values for them:
  - `readme-group-work`: "Group work, in the form `<group | individual | split | unknown> — <details>`: who does the work, who submits, and how members are graded? Example: 'split — everyone does the lab alone, one group upload, all members get the same grade'. Say 'unknown' if you do not know yet."
  - `readme-submission`: "Submission: where and how do you hand in? Example: 'one PDF per group on ILIAS, by the deadline'. Say 'unknown' if you do not know yet."
- No other `unknown:` field and no optional field is asked. An answer of `unknown` is accepted and the README keeps `unknown`.
- **Existing README.** Run `readme_check.py` on `<unit path>/README.md` and read its `state`:
  - `missing` (no file, or an empty one) or `template` (the untouched template): the README is written without a question.
  - `partial` or `complete`: the README holds content, so it is not replaced silently. List the fields whose values would change, one line each, and add the question `readme-overwrite`: "Replace the README? yes / no", with `options` `["yes", "no"]`.

The work value of the README (the first word of `Group work`) sets the work labels of the tickets; `unknown` adds no label.

Done when the list of questions is complete.

## Step 5: Run file and plan

1. Write the run file as phase 5 says, with `mode: intro`, `file_ops: []`, the sources of Step 1 as `inputs`, and every question of Step 4 in `questions[]` besides those phase 5 lists. Pass the draft to the descriptions: `render_description.py <run file> --readme <section>=<work>/README.draft.md`. Validate the run file.
2. Phase 6: show the plan verbatim and ask every question in one numbered list (the plan questions and the README questions). Wait for the answers and an explicit approval (phase 6 **Approval.**).
3. When the answers arrive:
   - write each answer into `questions[].answer` and each README answer into the draft, run `readme_check.py` on the draft again, and write the work labels as phase 6 **Ask the questions** says;
   - run `render_description.py` again with the same `--readme`, then validate: it rebuilds the `Upload …` text of the Submit tickets from the draft, so a Submission or Late policy answer reaches them;
   - a required field that is still `missing:` and was not answered `skip` is asked once more, in one batch with the approval request. After that, or after a `skip`, it stays a placeholder and is listed under Open questions in the draft, replacing `- none`.

Done when the run file validates, the student has approved explicitly, and the run file is in phase `applying` (phase 6 sets it).

## Step 6: Apply

Run phase 7 as written, including the stop on failed ops. One difference: where phase 7 says to set `phase: logging` (**No failures:**, or option (b) of the failed-op stop), do not set it yet; Step 7 does.

Done when the applier has returned and no op is `failed`, or the student chose to continue past the failed ones.

## Step 7: Write the README

The README is written only now, so that the Key dates match the tickets that exist, and before `phase: logging`, so that a run interrupted here resumes in `applying` and comes back through this step.

1. Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/keydates.py <run file>` and paste its table, unchanged, into the draft in place of the template's empty Key dates table. It prints one row for each create or update op with a due date that is `done`; with no such op it prints the header alone.
2. Write the draft to `<unit path>/README.md`. If the student answered `no` to `readme-overwrite`, leave the draft at `<work>/README.draft.md` and tell the student where it is. If the draft cannot be found (the temp folder was cleared since the run started), skip the README, say so in the log Notes and in the final message, and mention that `/secretary:intro <UNIT>` can be run again.
3. Check that the README (or the draft) exists and is not empty. Only then set `phase: logging` in the run file.

`keydates.py` lists the tickets this run created or updated, so on a repeat intro, dates that already had tickets are not in the new table.

## Step 8: Log and close

Run phase 8: the log, with mode `intro`. Notes: where the README went (written to its path, or left as a draft at its path) and which fields are still `missing:`. Files: `none`. Phase 9 does not run. Then run phase 10.

Done when the log exists and is not empty, and the run file is in `<S>/out/` as `<run_id>.run.json`.

## Step 9: Final message

The report of phase 10, with these additions: the README path and whether it was written, kept (draft left) or skipped, with its open fields; and the next step, `/secretary:onboard <UNIT>`, once the unit's material is in `<S>/in/`. The plan counts and the failed ops are what `plan_summary.py` printed; do not say them again in other words.
