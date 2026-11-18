# Secretary pipeline

This is the shared pipeline for `onboard`, `process` and `intro`. `intro` is driven by `skills/intro/SKILL.md`; its differences are in the mode table at the end. `review` and `file` read only the parts they name. Follow the phases in order. **STOP** means: end your turn, show the user what you need, and continue only after the user answers.

What the orchestrator reads, and when:

- This file, in full, before phase 0: Tools, Conventions, all phases and the Mode differences table at the end.
- `task-policy.md`, in full, before phase 2.
- `routing.md`: before phase 2, section 4 in global scope and section 2.1 in `process` (phase 2 **Semester** and **Unit** use them); before phase 4, sections 1 and 2. `intro` skips phase 4; the only part of `routing.md` it uses is section 2.2 (the kind of an input), which phase 1 **Kind** already states.
- `reading.md`: not read. It is the contract for the scripts and the reader agent. Phase 1 repeats what the orchestrator needs: the formats come from `scan.py --formats`, and the scan summary line, the batch output and the retry rule are written out there. The `reading.md` sections that phase 1 names are the source of those lines, not extra rules.

Every output is short: one line per ticket in the plan, and details only when the user asks (`plan_summary.py --details`).

## Tools

Todoist tools are plugin-prefixed MCP tools. Use these exact names.

| Purpose | Tool |
|---------|------|
| List projects | `mcp__plugin_todoist_todoist__find-projects` |
| List sections of a project | `mcp__plugin_todoist_todoist__find-sections` |
| List open tasks | `mcp__plugin_todoist_todoist__find-tasks` |
| List completed tasks | `mcp__plugin_todoist_todoist__find-completed-tasks` |
| Read one task (`id: "task:<id>"`) | `mcp__plugin_todoist_todoist__fetch` |
| Write (applier only) | `mcp__plugin_todoist_todoist__add-tasks`, `update-tasks`, `complete-tasks`, `uncomplete-tasks` |

Phases 0 to 6 never write to Todoist. Only the applier writes, in phase 7.

## Conventions

- `${CLAUDE_PLUGIN_ROOT}` is the plugin root (the folder that contains `reference/`, `scripts/` and `agents/`). If the literal text appears in a path or command, replace it with the real plugin root path.
- `<C>` = the **Courses root**. It is the nearest folder, walking up from the current working directory (the directory itself included), whose `secretary.yaml` has a top-level `semesters` key. Stop at the filesystem root. Use this rule and nothing else.
- `<S>` = a semester folder, for example `<C>/s1_w2026`.
- `<scope>` = `<S>` in semester scope, `<C>` in global scope. The inbox is `<scope>/in/`; the logs go to `<scope>/out/`.
- A **unit** is a leaf course or a module. `<unit path>` is the folder of the unit: `<S>/<course-folder>` for a leaf, `<S>/<course-folder>/<module-folder>` for a module.
- Dates in files are ISO `YYYY-MM-DD`. Times are `HH:MM`, 24-hour. `<today>` is the run date.
- `<run_id>`, `<today>` and `<work>` come from one call of `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py run-id --unit <unit code or global> --semester <semester>`, which prints `run_id=… today=… work=…`. Copy the three values from that output; the model never composes them. `<work>` is the absolute path of the run's temp folder, printed as `work=` (the script does not create it). Use it literally in every later command, file path and agent prompt. On a resumed run, keep the `run_id` of the run file and get its folder with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py work --run-id <run_id>`, which prints `work=…`.
- Write only inside `<C>` and the run's temp folder `<work>`. Never touch `finished/` folders, `Archive/` or `Resources/`.
- Validate the run file after every write that changes its structure.

## Phase 0: Resolve root, scope, unit, config and lock

1. **Find `<C>`** with the root rule above. If none is found, STOP and ask for the path of `Courses/`. Create nothing.
2. **Determine the scope and unit** from `$ARGUMENTS`:
   - `onboard <unit-code>`: one unit per run. The code is required. Match it case-insensitively against the `code` of every leaf course and every module, in every semester config under `<C>`. A container's own `code` also matches.
     - No match: STOP and ask.
     - A leaf course or a module matches: that is the unit, and its semester is the one whose config lists it. Several semesters match: use the one that contains the working directory, if any; otherwise STOP and ask.
     - A container matches: list its modules with their codes and folders, then STOP and ask which one to onboard. Never onboard a container as a whole.
   - `intro <unit-code>`: resolved exactly as `onboard`.
   - `process`: a semester id (for example `s1_w2026`) gives semester scope; `global` gives global scope. (`review` has its own scope rule in its skill file.)
   - No argument (`process`): if the working directory is inside `<C>/<semester>/`, use semester scope; if it is `<C>` itself or `<C>/in/`, use global scope; otherwise STOP and ask which semester to use.
3. **Load the configuration explicitly**, in this order:
   1. Read `<C>/secretary.yaml`. If it is missing, STOP and tell the user to run `/secretary:setup`.
   2. Validate it: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind global <C>/secretary.yaml`. If it fails, STOP and show the message.
   3. Read `<S>/secretary.yaml` for semester scope; in global scope, read the semester file of every semester listed in the global config. Validate each: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind semester <S>/secretary.yaml`. If it fails, STOP and show the message.
   4. Read the `README.md` of the unit (`<unit path>/README.md`) for `onboard`, or of every unit in scope for `process`. Then load the schedule of each semester in scope: take the `schedule` field of `<S>/secretary.yaml` (a path relative to `<S>`) and read that JSON file. If the field is missing or the file does not exist, STOP and ask for the path. Never guess another file.
      - **README gate** (for each unit read): `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/readme_check.py <unit path>/README.md`. Its first line is `state: missing|template|partial|complete`. Exit 0 means `complete`. Fields the user has not answered are `unknown`; `unknown` is accepted and does not fail the gate. Exit 2 means the file does not exist; an empty file is also `missing`, with exit 1. Exit 1 means any other incomplete state.
        - `onboard`: exit 1 or 2 → STOP. Show the `missing:` lines, or say that there is no README, and tell the user to run `/secretary:intro <UNIT>` first. Create nothing. A README written before `Group work` and `Submission` existed reports them missing here; `intro` then asks only for the missing fields.
        - `process`: exit 1 or 2 → continue. For each such unit, keep one question for phase 5, step 7: id `readme-<CODE>`, text "README of <CODE> is incomplete (state: <state>). Run /secretary:intro <CODE> to fix.", options `["ok"]`.
        - `intro`: the gate is skipped (intro writes the README).
   5. **Effective values.** Note `output_language`, `default_detail_level`, the unit's effective detail level (the **Effective detail level** rule below), `filing.mode`, the Todoist project name and section of the unit, and `routing_overrides`. In v0.1, `routing_overrides` must be `{}`. Any content is ignored; record `routing_overrides ignored (v0.1)` in the log.
   - **Effective detail level** (the first value that is not `inherit` wins): a leaf course takes its own `detail_level`; a module takes its own, then its container's `detail_level`; then `default_detail_level` of the global config.
4. **Lock check.** If `<scope>/in/.secretary-run.json` exists, STOP. Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/plan_summary.py <scope>/in/.secretary-run.json` and show its output, which names the run and its phase. Then offer:
   - **Resume**: continue at the recorded phase (map below).
   - **Discard**: ask for an explicit "yes" to a second question first. Then:
     1. Write the log `<scope>/out/<run_id>.md` (template `reference/templates/log.md`) with the header "discarded run". List every op that is `done` (it already happened in Todoist) and every op that is `sent`, marked "unknown, verify in Todoist".
     2. In the run file, set every `pending` todoist op and every `pending` file op to `skipped`, with `reason: "run discarded"`. Set `phase: closed`.
     3. Move the file: `mv <scope>/in/.secretary-run.json <scope>/out/<run_id>.run.json`.
   - Never delete a run file.

   **Resume map:** `awaiting_confirmation` goes to phase 6. `applying` goes to phase 7 (the applier verifies `sent` ops first). `logging` goes to phase 8. `filing` goes to phase 9. `closed` must not appear in `in/`: STOP and report it.
5. **Todoist project and sections** (not on a resumed run). The check is here, before anything is read, so a wrong section name costs one question and not a whole run. Call `find-projects` once and find the project named by each semester's `todoist.project`. For each project, call `find-sections` once with the project ID and no `searchText`, and cache the section ids by name. Every unit in scope must have a section named exactly its `todoist_section`.
   - A project is missing: STOP and tell the user to run `/secretary:setup`.
   - A unit's section is missing: look at the sections the project has. An existing section is a **candidate** for a unit when, ignoring case, its name equals the unit's folder name, or contains the unit's code or folder name as a whole token (not directly preceded or followed by a letter or digit). Example: section `MOD1-03_DS1` is a candidate for the unit with code `DS1`.
     - Exactly one candidate: STOP and ask one question, with all such units in it: "`<S>/secretary.yaml` names section `<config name>` for <CODE>, which is not in Todoist project `<project>`. The project has `<existing section>`. Use it?" On yes: write the existing name into that unit's `todoist_section` in `<S>/secretary.yaml`, re-validate the semester config (exit 0 required), write the same name into the `Code / Todoist section` line of the unit's `README.md` if that file exists, and go on. The config is the one place the section name is kept.
     - No candidate, several candidates, or the answer is no: STOP and tell the user to run `/secretary:setup`. Never create, rename or delete a section here.

## Phase 1: Ingest

1. **Inventory** the top level of `<scope>/in/`. Skip names that start with `.`, and skip folders.
   - Supported: exactly the list that `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/scan.py --formats` prints (`reading.md` section 1). Use no other list.
   - Anything else is listed as unsupported and raised as a question in phase 6. It is not an input.
   - `onboard` only: a file whose name carries the `code` or the folder name of another unit (a leaf course or a module) of the semester config as a separate word is not an input of this run, unless its name also carries the onboarded unit's. A separate word is bounded by the start or end of the name, or by `_`, `-`, `.` or a space; match case-insensitively. Such files stay in `in/`. Keep the list of their names for phase 6 and phase 10.
2. **Size.** Record `size_bytes` for each input with one call, `wc -c <file> [<file> …]` (quote paths that contain spaces). The first number on each line is the size in bytes; ignore the `total` line.
3. **Awaiting-filing check.** For each input, look in `<scope>/out/*.run.json` for a closed run that has an `inputs` entry with the same `file` **and** `size_bytes`, and a `file_ops` entry for that `file` with `status: pending`. The run must have no `failed` todoist op.
   - If it matches, do **not** extract or interpret the file. Add it to the run's `awaiting_filing` list (phase 5) with its `file`, `size_bytes` and `reason` (the run it belongs to). Its file op stays in that run, so `/secretary:file` executes it. Create no file op for it in this run.
   - A file whose earlier run had a `failed` todoist op is reprocessed normally.
4. **Kind** of each remaining input, by extension (`routing.md` section 2.2): `.md`, `.txt`, `.eml` are `message`; `.pdf`, `.pptx`, `.docx` are `document`; `.png`, `.jpg`, `.jpeg`, `.webp` are `image`. Nothing is trashed.
5. **Source date.** Use the first match: (a) filename prefix `YYYY-MM-DD_`; (b) the `source_date=` value on the scan summary line (step 7, sub-step 3), which `scan.py` takes from a message's `Date:`, `Sent:`, `Gesendet:` or `Datum:` header (`reading.md` section 2). If none is found, use `null`. You never read the text to find it.
6. **Order** inputs oldest first by `source_date`, after step 7. Undated inputs go last. Newer information then overrides older information. This ordering is required in onboard and intro mode.
7. **Scan every input, then read it in batches.** The scripts extract the full text of every page. The reader agents decide what matters. Never judge an input from its first page or its table of contents. Get `<run_id>`, `<today>` and `<work>` with `dates.py run-id` (Conventions). Then, for **every** input (messages and images too):
   1. **Out-dir.** `<out-dir>` = `<work>/<file-name>/`, where `<file-name>` is the full input file name with its extension (for example `IDSE_L05.pdf`), so `a.pdf` and `a.pptx` never share a folder. Create it with `mkdir -p`. Never write into `in/`.
   2. **Convert** (not for images): `${CLAUDE_PLUGIN_ROOT}/scripts/to_text.sh <input-file> <out-dir>`. It prints `file=<converted path>`. Use that path in the next sub-step.
   3. **Scan.** `reading.md` section 2 defines the outputs.
      - Non-image: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/scan.py <converted path> --source <input-file> --kind <document|message> --out <out-dir>/scan.json --semester-start <start> --semester-end <end>`
      - Image: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/scan.py --source <input-file> --kind image --out <out-dir>/scan.json`
      The semester dates come from the global config entry of the input's semester. In global scope, use the earliest `start` and the latest `end` of the semesters in scope.
      `scan.py` writes `<out-dir>/scan.txt`, the view the reader reads, and prints one summary line on stdout, exactly as `reading.md` section 2 gives it: `pages_total=<n> vision_pages=<n> vision_read=<n> effort=<1h|hours|days|null> hits=<n> hints=<n> no_text=<true|false> is_lecture_deck=<true|false> source_date=<YYYY-MM-DD|null> view=<scan.txt path> file=<scan.json path>`. The `effort` and `vision_read` values feed `batch_inputs.py`; the rest is used as this phase says. If `no_text=true` (a PPTX with no text on any slide, or a DOCX with no text), STOP and ask for a PDF export, and leave that input out of the batches.
   4. **Batch.** When every input has been scanned, run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/batch_inputs.py <scan.json> <scan.json> …`, with the scan.json paths of all inputs that have text, in one command. It prints one line per batch, `batch <n> effort=<low|medium|high> chars=<n> vision=<n> inputs=<k>`, followed by the indented scan.json paths of that batch. Keep the `effort` value of each batch.
   5. **Read.** Spawn one reader per batch, all in one message, so they run in parallel. Each reader is `subagent_type: secretary:reader`, with `model: haiku` (the reader prompt is written for that model, and stating it removes a guess). Pass the Agent tool's `effort` parameter = that batch's `effort`. The prompt is these lines, then one block per input of the batch (absolute paths; `Mode: intro` in intro mode):
      ```
      Today: <today>
      README: <unit README, or none>
      Mode: normal

      View: <out-dir>/scan.txt
      Source: <input-file>
      Output: <out-dir>/digest.txt
      ```
      `README` is the unit's README in onboard and intro mode. In process mode it is `none`. The reader reads each view in chunks and never reads `scan.json`. A batch with one large document is one reader with `effort: high`.
   6. **Check.** For each input, run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/digest_check.py <out-dir>/scan.json <out-dir>/digest.txt --out <out-dir>/digest.json --semester-start <start> --semester-end <end>` (the same dates as the scan; add `--mode intro` in intro mode). Exit 0: the digest is valid. Exit 1: its `error:` lines are the reason.
      - Retry once, as `reading.md` section 5 says: spawn one reader again, in one batch, for the **failed inputs only**. Use the same header lines, one block per failed input, and under each block its `Errors:` and the error lines. Use the batch's `effort`. Then check those inputs again.
      - If the second check also exits 1: the input is a question ("could not read <file> reliably") and its items are not created. Its input entry has `pages_total` from the `pages_total=` value on the scan summary line (step 3), `pages_read: 0`, `pages_skipped` = `pages_total`, `skipped_reason: "digest failed the check twice"`, and no `digest` field. The run continues with the other inputs.
   7. **Copy.** For each input with a valid digest, copy these from `digest.json` into the input entry, as they are (never count them yourself): `pages_total`, `pages_read`, `pages_skipped`, `skipped_reason` (only when `pages_skipped` is above 0), `digest` (the absolute path of `<out-dir>/digest.json`), `summary`, `topics`, `is_lecture_deck`, `lecture_no`.
   8. **Never read** raw pages, the converted text, `scan.json` or `scan.txt`. The only file you read from the digest step is `digest.json`.

## Phase 2: Interpret

The steps are numbered for reference and do not all run in number order: **Relative dates** runs before **Do and Submit dates**, and **Past filter** runs after **Keys** and **In-batch dedup**.

1. **Semester** of each input. Semester scope: the semester. Global scope: `routing.md` section 4. If unresolved, raise a question.
2. **Unit** of each item.
   - `onboard`: the onboarded unit, for every input and item.
   - `process`: resolve the unit from the course and module signals (`routing.md` section 2.1). A container-only signal leads to a question: which module, or course-wide.
   - An item that names a unit the config does not know is a question. Do not drop the item.
3. **Candidates come from the digests.** Read only `digest.json` of each input, and its `candidates` list. The reader has already decided what matters and split the work into tickets (`agents/reader.md`). Each candidate becomes one item, as it is:
   - `type`: keep it. Correct it only when it is clearly wrong, and then add `needs-check`.
   - `title`: the digest `title` (it starts with a verb, `task-policy.md` section 2). No unit code.
   - `about`: the digest `about`.
   - `work`: the digest `work` (`group`, `individual`, `split` or `unknown`). The README decides when it can: the first word of the README's `Group work` value (printed by `readme_check.py` as `work: <group|individual|split|unknown>`) overrides the candidate's `work` unless it is `unknown`. The work labels are written once the README is known: in intro mode, after the README answers in phase 6, step 2; otherwise at phase 5. They follow task-policy section 4.
   - `effort`: the digest `effort` (`<1h`, `hours` or `days`), set by the script. It is used only on `Do` deliverables, and only when it is not null. A null effort adds no label.
   - `due`: `due.date`, with `T` and `due.time` added when `due.time` is set. If `due.year_inferred` is `true`, add `needs-check`. If `due.relative` is set, resolve it in the **Relative dates** step. If `due` is `null`, the item has no due date.
   - `source` (`<file> p.<n>`), copied as it is; `source_date`; `unit`; and whether the date is `stated` or `inferred`.
   Extract nothing else. `ignored` hits and `facts` are not items. Do not split or merge candidates: one candidate is one item.
   - **Lecture reviews** (not in intro mode: intro adds none). For each input whose digest says `is_lecture_deck: true`, add exactly one `lecture-review` item. The rule is `task-policy.md` section 2; these are its commands, in order. `<ids>` is the `ids=` value of `schedule_lookup.py ids` (step 10).
     1. `lecture_no` comes from `digest.json` (never from `scan.json`).
     2. If `source_date` is set: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/schedule_lookup.py match --schedule <schedule path> --ids <ids> --date <source_date> [--lecture-no <lecture_no>]`. It prints `event=`, `date=`, `session_no=` (`-` when the event has none) and `session_code=`, or `none`. If `source_date` is null, skip the match and ask the user for the deck date in one batched question (phase 6).
     3. `deck_date` = the matched `date`. No match (`none`): `deck_date` = `source_date`, and the item gets `needs-check`.
     4. The title is `Revise lecture <N>: <first topic>`, where `<N>` is the matched `session_no`, else the digest's `lecture_no`, and the first topic is the first of the digest's `topics`. The about is the digest `summary`. The key uses `session_code`, or the deck date when there is no `session_no` (task-policy section 3).
     5. `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/schedule_lookup.py review-due --schedule <schedule path> --ids <ids> --after <deck_date> --today <today>`. It prints `due=<date> reason=<next-lecture|catchup|exam:…|exam_period:…>`, or `none`. Copy its `due` and do not choose the date yourself: the script decides between the next lecture and catch-up. `none` means no due date, and the item gets `needs-check`.
     Set these on that input: `unit`, `deck_date`, and `summary_index` = `<semester>/<course-folder>[/<module-folder>]/lectures/summaries.md`. Never work these dates out by hand.
4. **Do and Submit dates** (task-policy section 4). Run this after step 10, so that every relative due date is already resolved and a Submit date is always concrete. A `Do` candidate (type `deliverable`, title starting `Do`) with a stated deadline has its `due` as the Submit deadline. Then:
   - the **Submit** ticket: its due is the deadline, with the Submit key (step 8). A separate `Submit` candidate with the same assignment number is the same ticket, and its `about` is used. A Submit made from the `Do` candidate has no `about`. `render_description.py` builds it (phase 5, step 4 of the run file): `Upload <assignment>`, then the README's `Submission` value (`: <value>`) and its `Late policy` value (`; late: <value>`), each only when it is set and not `unknown` or `none`, cut to 160 characters;
   - the **Do** ticket: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py offset --date <Submit date> --days -2 --today <today>`. The script never goes below today while the Submit date is ahead, and it prints `date=<D>`. Copy that date. Never compare dates yourself;
   - a `Do` candidate **without** a deadline: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/schedule_lookup.py next --schedule <schedule path> --ids <ids> --components lab,free_lab --after <today>`. Always `<today>`, never the source date, so a backlog `Do` never lands in `past[]`. Its due is the lab session date. `none`: no due date, and the item gets `needs-check`.
   - A `Submit` candidate without a `Do` of its own stands alone.
   Never subtract days by hand.
5. **Type.** Already set in step 3. Change a type only as step 3 allows.
6. **Detail filter.** Compute the effective level of the item's unit (phase 0, **Effective detail level**) and drop items whose type is not in it (`task-policy.md` section 1). Each dropped item goes into `filtered[]` with its `source`, `title`, `type` and `reason`. It is not an op. The plan shows the count and the log has the table.
7. **Resources.** `resource` items are not tasks. In `all` mode, collect them into the weekly rollup of their unit (`task-policy.md` section 4). Get the week with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py week --start <semester start> --date <schedule event date, or source_date>`, which prints `week=<N> sunday=<YYYY-MM-DD>`. The rollup's due date is its `sunday`.
8. **Keys.** Assign a key (`task-policy.md` section 3). The CODE is the unit code. Use the unit's own numbering. A `Do` gets its assignment key (`DS1-LAB-01-2`); its `Submit` gets the `SUB` key (`DS1-SUB-LAB01-2`). If an ID cannot be determined, use a slug and add `needs-check`. For `PREP`, lecture `REV` and `ACC` keys, follow the session-code and date rules in task-policy section 3; never invent a session number.
9. **In-batch dedup.** Group items by key. One key means one op, however many inputs mention it. Take the due date from the newest dated source (step 11). Join all sources with `; ` in `source`.
10. **Relative dates** ("before the next session", "after lab 4", "until Thursday"). Resolve them from the schedule JSON loaded in phase 0 and from the recurring rules in the unit's README. Never guess a date. This step runs before step 4 for any item with a relative `due`; lecture-review due dates are in step 3.
    - **Run the script, never apply these rules by hand.** Relative dates come from `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/schedule_lookup.py`. Get the unit's course ids with `ids --schedule <schedule path> --course-folder <container or leaf folder> [--module-code <module code>] [--schedule-ids <the unit's schedule_ids>]` and copy the `ids=` value (`none` means no schedule courses). Get the next session with `next --schedule <schedule path> --ids <ids> --after <source date>`. Copy `event`, `due` and `session_code` from its line, and add `needs-check` when `needs_check=true`. `none` means the question path below. The rules that follow are the documentation of that script.
    - **No command fits.** A relative date that none of the commands above can resolve (for example "one week after each lab session") is a question to the student, and the item gets `needs-check` and no due date until the student answers. You do no date arithmetic of your own: no offsets, no counting of weekdays. The rule for a `Do` without a deadline (**Do and Submit dates**) does not apply here: this item has a deadline, only not a resolved one.
    - **Schedule courses of a unit.** Use the unit's `schedule_ids` if it sets them. Otherwise take the `courses[]` entries whose `code` equals the MOD code of the unit's container or leaf course folder (`MOD1-05_SaTS1` gives `MOD1-05`). For a module, also take the `courses[]` ids equal to or ending in `_<module code>`. `MOD1-05` may have four ids (`SATS`, `SATS_UML`, `SATS_EP`, `SATS_CPC`). Do not match on the config's short code.
    - If no schedule course matches, the unit has no events: raise a question and add `needs-check`.
    - **Next session.** Among `events[]` whose `course_id` is one of those ids, take the candidates with: `date` strictly after the source date; `component` one of `session`, `lecture`, `exercise`, `lab`; `optional` not `true`. Sort by `date`, then `start`. Drop a candidate whose date falls in a `periods[]` entry with `lectures: false`, unless that entry's `exceptions[]` lists the date. Drop a candidate in a period with `regular_weekly_lectures_suspended: true` when its `context` is `regular_week`. Drop a candidate in a period of kind `exam_period`. The first remaining candidate is the session. If none remains, or the source date is null, ask the user.
    - **Due value.** The session's `date`. Add its `start` as the due time only when `time_basis` is `exact` or `start_only`. Otherwise use the date alone.
    - **needs-check.** Add it when the resolved event's `confidence` is `medium` or lower, or its `time_basis` is not `exact`. Most events use `weekly_grid_slots`, so most resolved dates will carry `needs-check`.
    - **Group events.** An exercise or lab with `group_options` is one event: one date, one key, never one task per group. Put the group options (`group`, `start`, `end`, `room`) in the task description. The event's `start` and `end` span all options.
    - A date the material states outright is not resolved by this rule. Inferred dates get `needs-check`; stated dates do not.
11. **Conflict rule.** When sources in the batch disagree on a key's due date, the newer dated source wins. If either source is undated, raise a question and hold the op: write it as `skipped` with `reason: "held: question <id>"`. When the answer arrives (phase 6), replace it with a create or update op.
12. **Past filter** (every mode; task-policy section 4). After keys are assigned (step 8) and merged (step 9), write one line per item that has a due date, `key<TAB>due`, to `<work>/past-due.tsv`. Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py past-due --today <today> --file <tsv>`. It prints the keys whose due date is before today. Those items are **not ops**: they go to the run file `past[]` (source, title, type, due, key), and the plan shows them as one line. There is no question for them. A `Do` whose `Submit` is still ahead is not past (step 4).

## Phase 3: Reconcile with Todoist (read-only)

Do not write to Todoist in this phase. Items in `past[]` are not reconciled.

1. **Projects and sections** (once per run). Compute `lookup_since` = the earliest `start` date of the semesters in scope, from the global config. Use the project and section ids cached in phase 0, step 5. On a resumed run, look them up now: `find-projects` once, then `find-sections` once per project; if a project or a unit section is missing, STOP and tell the user to run `/secretary:setup`.
2. **Open tasks** (once per project per run). Call `find-tasks` with `projectId` and `limit: 100`. While the result has `hasMore: true`, call again with the returned `cursor` and the same parameters. Cache the full list: id, content, description, due, priority, labels, section, parent. If the listing has no descriptions, call `fetch` with `id: "task:<id>"` (for example `id: "task:8485093748"`) for each candidate before matching.
3. **Completed tasks** (once per project per run). Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py windows --since <lookup_since> --until <today>`. It prints the consecutive windows of at most 90 days, each with its `since` and `until`. For each window, call `find-completed-tasks` with `projectId`, that window's `since` and `until`, and follow `cursor` while `hasMore` is true. Repeat the same `since` and `until` on every call of a window. Cache the results.
4. **Local key matching.** A cached task matches key `K` when:
   - its description has a line exactly equal to `key: K` (authoritative), or
   - its content contains `K` as a whole token, that is, not directly preceded or followed by a letter, digit or `-`. This is a title match; mention it in the run log.
   `IDSE-HW-3` must not match `IDSE-HW-30`. Prefer an open match over a completed match.
5. **Decide per key:**
   - **No match** in open or completed tasks: `create`. Generate a uuid. The description is rendered in phase 5, step 4 (`task-policy.md` section 4).
   - **Do tickets.** A `Do` already in Todoist is compared on its Submit date, not on its own stored due date. If the Submit date has not moved, the `Do` is unchanged, even when its stored due was floored to an earlier day. If the Submit date moved, the `Do`'s due is the step 4 date and it gets an `update`.
   - **Open match** with the same due date, labels and key line, and no new source: `skip`, reason "already up to date". If step 8 gives this key a priority change, the key's single op is the reprioritize update instead of this skip.
   - **Open match** with changes: `update` (step 7).
   - **Completed match:** `skip`, reason "completed; not reopened". If the source changes the due date, raise a question: "Reopen `<KEY>` or leave it completed?" On yes, write an `update` op with `reopen: true`. The applier calls `uncomplete-tasks` first, then `update-tasks`.
6. **Conflict rule against Todoist.** Each provenance line in an existing description records the source date of a change. If the incoming `source_date` is older than the newest provenance date, do not update: `skip`, reason "older than last change <date>". If the incoming `source_date` is null, raise a question instead.
7. **Update op (update-keeps-info).** An update **never changes the title**. It changes only:
   - `due`, and only when the source says the same deadline moved (for example "moved", "postponed", "extended", "verschoben", "neuer Termin"). Record `changes.due = [old, new]`, and set `priority` from `priority.py` for the new due date.
   - `labels`, when the type, the `needs-check` state or the effort changed.
   Any other new date, for example an acceptance date next to a hand-in, is **not** an update: it becomes a separate item with its own key.
   New facts go into the description as **one appended provenance line** `<source_date>: <what changed> (source: <where>)`, for example `2026-11-02: due 2026-11-14 → 2026-11-21 (source: 2026-11-02_ilias_awe.md)`. Set `todoist_id` from the lookup. Write the full new description to `description`: the applier writes the description as a whole. If step 8 also gives this key a priority change, fold it into this update (`changes.priority` and `priority`), so the key has one op.
8. **Reprioritize** (once per run, after the project listing). Write `<work>/tasks.tsv` with one line per open task in the semester projects, **with or without a due date**: `id<TAB>due<TAB>current`. `due` is `YYYY-MM-DD`, or empty when the task has no due date; `current` is the task's `priority` (`p1` to `p4`). A task whose due date was removed is included with an empty `due`, so it gets its priority refreshed (p4). Then run:
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/priority.py --today <today> --file <tsv>`
   It prints `id<TAB>current<TAB>target` for each row whose priority is wrong. For each printed row:
   - if the task has a `key:` line in its description, make a priority-only `update` op: `source: "reprioritize"`, `semester` (the semester of the task's project), `key`, `todoist_id`, `changes: {priority: [current, target]}`, `priority: target`, `status: pending`, and a uuid. If this key already has a skip (step 5) or an update (step 7), do not add a second op: the priority goes into that op (`changes.priority` and `priority`), and a skip is replaced by the update. A key never has a reprioritize op paired with a skip or another update;
   - if the task has no `key:` line, it cannot be an op (the run-file schema requires a key). Do not write an op. Count these tasks and list them in the log Notes.

## Phase 4: Filing plan

Follow `routing.md`. For each input, produce one file op. Nothing is trashed.

1. Choose the destination folder (`routing.md` section 1) and the semester (global scope). The destination is inside the unit path of the input's unit, or `misc/random_notes/` for messages and screenshots. `routing_overrides` is ignored in v0.1 (see phase 0, **Effective values**).
2. Choose the action:
   - `message` (`.md`, `.txt`, `.eml`): `move` to `<unit path>/misc/random_notes/`, or to `<semester>/misc/random_notes/` when the unit is unclear.
   - A screenshot (an `image` whose first page line in its digest starts with `screenshot`): `move` to `random_notes` in the same way.
   - `document`, or any other `image`: `move` to the destination folder, or `leave` if the destination is unclear.
3. Apply `filing.mode` (`routing.md` section 2). `off`: keep the planned op with status `pending`; `/secretary:file` runs it later. `confirm`: the op is proposed and approved in phase 6. `auto`: keep `move` only with explicit signals (messages and screenshots always move); otherwise `leave`.
4. Set `reason` on each file op (for example `slide header "IDSE Lecture 5"`).

## Phase 5: Write the run file

1. Create `<scope>/in/.secretary-run.json`. It must not exist (phase 0). Schema: `${CLAUDE_PLUGIN_ROOT}/reference/run-file.schema.json`. Set:
   - `run_id`, `mode` (`onboard`, `process` or `intro`), `scope` (the absolute inbox path), `semesters`;
   - `awaiting_filing`: an array of objects, one per input matched as awaiting filing in phase 1, step 3. Each object has `file` (required), `size_bytes` (optional integer) and `reason` (optional, for example "awaiting filing (run <run_id>)"). Use an empty array `[]` when there are none. `plan_summary.py` lists these items;
   - `projects`: a map from semester id to Todoist project name, for example `{ "s1_w2026": "Masters S1 W2026" }`;
   - `lookup_since`: the value computed in phase 3, step 1;
   - `phase: awaiting_confirmation`.
2. `inputs[]`: each with `file`, `kind`, `source_date` (null if unknown), `size_bytes`, `pages_total`, `pages_read`, `pages_skipped` (an integer count) and `skipped_reason` (present when `pages_skipped` is above 0): `size_bytes` from phase 1 **Size**, the rest from the **Copy** sub-step of phase 1. Also `digest`, `summary`, `topics`, `is_lecture_deck` and `lecture_no` from that sub-step, and for a lecture deck `unit`, `deck_date` and `summary_index` from phase 2 **Lecture reviews**.
3. `filtered[]`: each dropped item from phase 2, step 6, with `source`, `title`, `type` and `reason`. Write `[]` when nothing was dropped.
4. `todoist_ops[]`:
   - Every op has `status: pending`, or `skipped` for no-ops (skip, held, completed-not-reopened).
   - Each create or update op has a uuid from `uuidgen` (lower case), generated now.
   - **Priority.** Every create op and every update op that changes the due date has `priority` from the script: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/priority.py --today <today> --due <due>`. For an op without a due date, call it without `--due`. Never type a priority by hand.
   - Create ops carry `op` (`create`), `key`, `status` (`pending`), `source`, `uuid`, `content` (the title), `semester`, `created_on`, `section`, `labels`, `priority`, and `about` for every op that is not a sub-task or a derived Submit (step 4). `due` is set only when a date exists (omit the field otherwise). A sub-task (`parent_key` set) and a derived Submit have no `about`.
     - `labels` follow task-policy section 4: the type, `effort:<…>` on `Do` tickets, `group` or `individual` from the work, and `needs-check` when a value was inferred.
     - `created_on` is the item's source date (ISO), or `undated` when the source has no date.
     - Add `channel` when the material names one (ILIAS, Moodle, email).
     - Create ops do **not** carry `description`. After the ops are written, run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/render_description.py <run file> --readme <section>=<unit README>`, with one `--readme` per unit section in the run (the section is the op's `section`; the README is that unit's `README.md`). It writes the derived Submit `about`, renders every create op's description from these fields (`task-policy.md` section 4), and exits 2 without writing when a README cannot be read. Leave out `--readme` for a unit whose README does not exist; in intro mode pass the README draft (`<work>/README.draft.md`) instead. Then validate.
   - Update ops carry `changes`, `description` (full new text), `todoist_id`, `semester`, `priority` (when the due date or priority changes), and `reopen: true` where phase 3 step 5 says so.
   - Ordering: every rollup (parent) op comes before its sub-task ops. Sub-tasks carry `parent_key`, the key of their parent. The applier creates parents first and records their `todoist_id`.
5. `past[]`: each item from phase 2, step 12, with `source`, `title`, `type`, `due` and `key`. Write `[]` when there are none. These are not ops.
6. `file_ops[]`: each with `file`, `action` (`move` or `leave`), `dest` (for `move`, the unit path plus `misc/random_notes/` or the subfolder), `kind`, `reason`, `semester` and `status: pending`.
7. `questions[]`: all open questions, batched, each with `id`, `text`, `options` and `answer: null`. This includes the `readme-<CODE>` questions (phase 0 **README gate**), the held items (phase 2, step 11), the lecture deck date when `source_date` is null, and the intro README questions (`intro` skill).
8. **Validate:** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind run <scope>/in/.secretary-run.json`. If it fails, fix the reported fields and validate again. Do not continue with an invalid file.

## Phase 6: Confirm

1. **Show the plan.** Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/plan_summary.py <scope>/in/.secretary-run.json` and show its output **verbatim**. It prints one line per ticket, the past and filtered items on one line each, the files as one line, and the questions. Do not count anything by hand. Use `plan_summary.py --details` only when the user asks for the full tables. In `onboard`, when phase 1 **Inventory** left files out as belonging to another unit, add one line after the output: `Not in this run: <file>, <file>`.
2. **Ask the questions**, all of them, at the end of the message, numbered. Write each answer to `questions[].answer`. Update the ops the answer affects (a held op becomes create, update or skip). When a README answer gives a `Group work` value, write the work labels of the affected ops from it (task-policy section 4). Validate again, and run `plan_summary.py` again if any op changed.
3. **Hand edits.** The user may edit `<scope>/in/.secretary-run.json` by hand. After any edit, run the validation. If it fails, show the error and ask again.
4. **Approval.** Continue only on an explicit approval ("yes", "apply", "go"). Any other reply is a change request: apply it to the file, validate, and show the plan again. STOP until approval.
5. On approval, set `phase: applying` and write the file. Do not set `applying` before approval.

## Phase 7: Apply

1. Get the absolute path of `${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py`. Spawn the applier with the Agent tool, `subagent_type: secretary:applier`, `model: haiku` (the applier prompt is written for that model, and stating it removes a guess) and `effort: low`. The prompt is exactly these three lines, with absolute paths and the run date:
   ```
   Run file: <absolute path of <scope>/in/.secretary-run.json>
   Validator: <absolute path of validate_config.py>
   Today: <today>
   ```
   The applier reads only the run file and writes each op's status back to it. It applies `create` ops parents first, then sub-tasks with `parentId` set to the recorded parent `todoist_id`; `update` ops (including priority-only updates, in batches of 25) with `update-tasks`; and `reopen` ops with `uncomplete-tasks` first.
2. Do not write to Todoist yourself. The applier is the only writer in this phase.
3. When it returns, run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/plan_summary.py <scope>/in/.secretary-run.json` and show its output verbatim. Do not count the statuses by hand.
4. **Any `failed` todoist op:** STOP. Show each failed op with its error. Offer (a) retry: set those ops back to `pending` with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/run_status.py --run-file <run file> --key <KEY> [--key <KEY> ...] --status pending` (never by editing the file), validate, and repeat step 1; or (b) set `phase: logging` and continue at phase 8, recording the failures in the log. Inputs with a failed op keep their files in `in/`.
5. **No failures:** set `phase: logging` and go to phase 8.
6. On resume, the same steps apply. The applier verifies `sent` ops by key before it retries them.

## Phase 8: Log

1. Make sure `phase: logging` is set.
2. Write the log with `reference/templates/log.md`, named `<run_id>.md`:
   - Semester scope: `<S>/out/<run_id>.md`.
   - Global scope: the full log to `<C>/out/<run_id>.md`. For each affected semester, a copy with only that semester's rows, file ops, past and filtered items and questions to `<S>/out/<run_id>.md`. All copies have the same `run_id`. If only one semester is affected, the copies are identical.
3. Build the tables with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/plan_summary.py <run file> --log` and paste its output where the bullets below name a table. It prints every table with its counts, so do not count by hand. The log contains the full lists, which the plan does not show:
   - every todoist op with its final status, including reprioritize ops, with its `about` and labels;
   - every planned file op (with `misc/random_notes/` destinations), the unfiled and awaiting-filing items with reasons, and every question with its answer;
   - the **inputs table**, one row per input with its digest `summary` (the log template has the columns);
   - the **past table** (source, title, type, due, key) from `past[]`;
   - the **filtered table** (source, title, type, reason) from `filtered[]`;
   - **pages read X/Y** for each document input (`pages_read` of `pages_total`), with the skipped count and `skipped_reason`;
   - the Notes: `routing_overrides ignored (v0.1)` if the semester config had content there; the count of reprioritize tasks without a key; title-only key matches; the id of every schedule event used for a `PREP`, `REV` or `ACC` key that has no `session_no`; the inputs whose digest failed the check twice; and the `unknown` README fields.
4. Check that each log file exists and is not empty. If a write fails, STOP.

## Phase 9: Files

1. **Only after phase 8.** Apply, then log, then move. Never earlier.
2. Set `phase: filing` in the run file and validate it.
3. Check the filing mode:
   - `auto` or `confirm`: run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/move_files.py --run-file <scope>/in/.secretary-run.json`. The script runs each `pending` file op and writes the statuses back. It leaves an op whose input has a failed todoist op `pending` and reports it as blocked. It fails closed: if any todoist op is unfinished and cannot be tied to an input, it blocks all moves in the run.
   - `off`: do not run the script. The file ops stay `pending` for `/secretary:file`. Say so in the report.
   - Global scope with **mixed** modes across the affected semesters: do not run the script. The script cannot filter by semester, so `/secretary:file` executes the pending ops. Say so in the report.
4. If the script exits non-zero, report each failed file op and its error. Do not retry in this run. `/secretary:file` can retry failed file ops: on the user's request it resets them to `pending` and runs them again. Append a `## Files result` section to each log written in phase 8, copying the last line that `move_files.py` prints (`moved= random_notes= failed= blocked=`), followed by the failures. Do not count the files by hand.
5. Messages and screenshots are in the `misc/random_notes/` folders. Name those folders in the final report whenever a file went there.
6. **Summaries.** Run this after step 3, whatever the filing mode and whether or not the move script ran: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/append_summaries.py <scope>/in/.secretary-run.json --root <C>`. Report `appended N`. Errors are reported, not fatal.

## Phase 10: Close

1. Set `phase: closed` in the run file and validate it.
2. Move the run file to the permanent record: `mv <scope>/in/.secretary-run.json <scope>/out/<run_id>.run.json`.
3. List `<scope>/in/`. Only these may remain: unfiled files, files awaiting filing, files kept because of a failed op, and, in `onboard`, files left out as belonging to another unit (reason "other unit"). Report them.
4. Final report to the user: the output of `plan_summary.py`, the log path(s), leftovers and their reasons, pending file ops (`/secretary:file`), and the next step.

## Mode differences

| Aspect | `onboard <unit>` | `process` | `intro <unit>` |
|--------|------------------|-----------|----------------|
| Typical input | Weeks of backlog for **one unit** (leaf course or module) | One week's or one event's material | The intro document and `intro_notes.md` (or `.txt`) in the unit folder or its `misc/` (not `in/`) |
| Reader `Mode` | `normal` | `normal` | `intro` (also writes `fact` lines) |
| Reader batches | `batch_inputs.py`, one reader per batch | same | same |
| README gate (phase 0 **README gate**) | STOP if missing or incomplete | Question `readme-<CODE>` if missing or incomplete | Skipped |
| README | Read, for terminology | Read for the gate, the work labels and the Submit text; readers get `README: none` | Written from `reference/templates/course-README.md` |
| README write | Not written | Not written | After the applier returns without a failed op (or the student continues past failures) and before `phase: logging` is set, so a run resumed in `applying` writes it again (`skills/intro/SKILL.md`) |
| Ordering | Chronological (required) | Chronological | Chronological (required) |
| In-batch dedup | Heavy: the same assignment appears in many decks | Light | Light |
| Past items (phase 2 **Past filter**) | Go to `past[]`, no question | Go to `past[]`, no question | Go to `past[]`, no question |
| Detail filter (phase 2 **Detail filter**) | Applied | Applied | Not applied: every item becomes a ticket. `resource` items are still not tasks, so they go to `filtered[]` with reason "resource is not a task" |
| Lecture reviews (phase 2 **Lecture reviews**) | One per deck at `balanced` and `all`; none at `minimal` | Same as onboard | None |
| Todoist ops | Create or update for each item | Create or update for each item | A create op for every item, dated or not, from the introduction and its notes |
| File ops | As phase 4 | As phase 4 | None: `file_ops` is empty |
| Phase 9 (files, summaries) | Runs | Runs | Not run |
| Scope | One unit per run; a container is never onboarded as a whole | Any units in the scope | One unit per run, as onboard |
