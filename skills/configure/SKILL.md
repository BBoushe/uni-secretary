---
name: configure
description: Ask the fixed configuration questions for the secretary plugin and write the global and semester secretary.yaml files, validated against the schema. Use to set up, or change, output language, detail level, semester dates, the schedule file, Todoist project and sections, courses, modules or filing mode.
disable-model-invocation: true
allowed-tools: Read, Write, Edit, Glob, Bash(mkdir -p *), Bash(python3 *scripts/validate_config.py *)
---

# secretary: configure

Edits configuration only. It never calls Todoist and never moves files. It is safe to re-run; current values are the defaults. It creates no folders except the one semester folder that must hold its config. `/secretary:setup` creates everything else.

## Step 0: Resolve scope

**Root rule.** The root is the nearest folder, walking up from the working directory, whose `secretary.yaml` has a top-level `semesters` key. The semester config is a `secretary.yaml` in a semester folder with a top-level `semester` key. If no root is found, ask the user for the path to `Courses/` (it must exist) and use that. Never create config in a guessed place.

1. Global config: `<root>/secretary.yaml`. If it does not exist, create it from `${CLAUDE_PLUGIN_ROOT}/reference/templates/secretary.global.yaml`.
2. Semester config: `<root>/<semester>/secretary.yaml`, for the semester chosen in Q4. Create it from `${CLAUDE_PLUGIN_ROOT}/reference/templates/secretary.semester.yaml` if missing.
3. Read both files if they exist. Their current values are the defaults for the questions.

## Rules

- Ask one question at a time, in chat, in the order below. Use the options exactly as written.
- Show the current value in brackets, for example `[current: balanced]`.
- Write answers into the YAML files only, changing only the fields a question owns.
- After writing, validate. If validation fails, re-ask only the question that owns the invalid field.

## Questions (fixed order)

| # | Question | Options | Writes |
|---|---|---|---|
| Q1 | In which language should tasks be written? | `English` (en) / `German` (de) / `other`: type a language code | `output_language` |
| Q2 | Default detail level? | `minimal`: deliverables, exams, admin and acceptance / `balanced`: also lab and lecture prep and lecture reviews / `all`: also exam reviews and weekly resource rollups (types as in task-policy.md section 1) | `default_detail_level` |
| Q3 | Semester date ranges. For each semester listed, confirm or enter the start and end. For a new semester, enter both | `confirm` / `edit`: `start` and `end` as `YYYY-MM-DD`; the end must be after the start. Never guess dates from the month | `semesters[]` |
| Q4 | Which semester are we configuring? | Each existing semester folder (`s{n}_{w\|s}{yyyy}`) as a choice, plus `new semester`: type the id, for example `s2_s2027`. If the id already exists as a folder under the root, do not create it or add a duplicate entry; say so and send the user back to Q4 | Chooses the semester config; a new id adds one `semesters[]` entry |
| Q5 | Which schedule file? | Glob `<semester>/misc/schedule/*.json`. One file: propose it, `confirm` / `other`. Several: choose one. None: tell the user to put the schedule JSON there and re-run configure, or accept the default `misc/schedule/schedule.json`, which `setup` creates from the template | `schedule` (relative to the semester folder) |
| Q6 | Do you already have a Todoist project for this semester? | `yes`: type its exact name as it appears in Todoist. `no`: type the name for the new project (default `Masters S{n} {W\|S}{yyyy}`). Configure never looks anything up in Todoist | `todoist.project` |
| Q7 | Courses and modules | See the details below | `courses[]` |
| Q8 | Any per-course detail-level override? For each unit | `inherit` (use Q2) / `minimal` / `balanced` / `all` | `detail_level` |
| Q9 | Filing mode? | `auto`: move a file only with an explicit course and folder signal / `confirm`: approve every move in the plan table (recommended for the first runs) / `off`: use `/secretary:file` | `filing.mode` |

Keep `version: 1` and `routing_overrides` unchanged.

**Q7 details.** A course is one unit unless it has modules.

- Detection: a `MOD*_*` folder with no `lectures/` or `homework/` of its own, whose subfolders have them, is proposed as a container. Those subfolders are its modules.
- Existing folders: `confirm` / `edit` each unit (folder, code, section), or remove it.
- New course: ask "Does this course have modules?". Then type each module folder name until the user says done.
- Per unit (course or module):
  - folder (a module defaults to its subfolder name; a module folder may contain `&`, for example `E&P`);
  - code (default: the folder name with non-alphanumerics removed, so `E&P` becomes `EP`);
  - "Does a Todoist section for <unit> already exist?" `yes`: type its exact name. `no`: the section is the unit code;
  - for a module: `schedule_ids`, suggested from identifiers in the schedule JSON that contain the module code (for example `SATS_CPC` for CPC); confirm or clear them.
- A container's own Todoist section is optional. Ask for it only if the user wants course-wide tasks in their own section.
- Write a leaf course as `folder`, `code`, `todoist_section`, `detail_level`. Write a container as `folder`, `code`, `modules[]`, plus the optional section and `detail_level`.

## Checks before writing

- Course folders match `MOD{n}-{nn}_{CODE}` (for example `MOD1-01_IDSE`). Module folders contain no `/`.
- Unit codes are alphanumeric and unique across the semester, containers and modules included. Re-ask a unit that fails.
- Semester ids match `s{n}_{w|s}{yyyy}`, with `n` from 1 to 4.
- The schedule path is relative and contains neither a leading `/` nor `..`.

## Writing

- Create `<root>/<semester>/` with `mkdir -p` only if it does not exist (a new semester). Do not create course, module or schedule folders or files; `setup` does that.
- A new semester gets one entry in `semesters[]` (`id`, `folder`, `start`, `end`), changed with `Edit`.
- Change an existing semester config with `Edit` on the changed fields only.

## Validation

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind global <path to root secretary.yaml>
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind semester <path to semester secretary.yaml>
```

Exit code 0 means valid. Otherwise map each reported field to its question:

- `output_language` → Q1; `default_detail_level` → Q2; `semesters` → Q3 (`id` and `folder` → Q4)
- `schedule` → Q5; `todoist` → Q6; `courses` and `modules` → Q7; `detail_level` → Q8; `filing` → Q9

Show each error in one sentence, re-ask only that question, rewrite the field, and validate again. After three failed attempts at one question, stop and tell the user what is wrong.

## Done

Print the final values and the paths of the files written. Tell the user to run `/secretary:setup` next: it creates the folders, the schedule skeleton if needed, and reconciles the Todoist project and sections.
