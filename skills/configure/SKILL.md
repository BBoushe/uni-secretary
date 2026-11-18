---
name: configure
description: Set or change the secretary settings (language, detail level, semester, Todoist project, courses, filing mode). `/secretary:setup` runs it the first time.
disable-model-invocation: true
model: sonnet
allowed-tools: Read, Write, Edit, Glob, AskUserQuestion, Bash(mkdir -p *), Bash(python3 *scripts/validate_config.py *)
---

# secretary: configure

Writes configuration only: the global `<root>/secretary.yaml` and one `secretary.yaml` per semester folder. It never calls Todoist and never moves a file. The only folder it creates is a new semester folder, because that folder must hold its config; `/secretary:setup` creates everything else. It is also the way to change one setting later.

## Step 0: Find the root and read the global config

The root is the nearest folder, starting at the working directory and walking up to the filesystem root, whose `secretary.yaml` has a top-level `semesters` key. A `secretary.yaml` with a top-level `semester` key is a semester config, not the root.

1. No root found: ask for the path to `Courses/` and check with `Glob` that it exists. Use it as the root. Never create config in a guessed folder: a wrong guess leaves config where nothing finds it.
2. Read `<root>/secretary.yaml` if it exists, and validate it:
   ```
   python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind global <root>/secretary.yaml
   ```
   Exit 0 means valid. Exit 1 means invalid. Exit 2 is not a config problem: handle it as in Step 5.
3. This run is a **first run** when the file is missing or exits 1. Otherwise it is a **re-run**.

## Step 1: Choose the questions

- First run: ask all nine questions.
- Re-run: ask in chat which settings to change. Offer the topics by name: language, default detail level, semester dates, schedule file, Todoist project, courses and modules, detail level per unit, filing mode, or everything. Ask only the questions of the topics named (language is Q1, default detail level Q2, semester dates Q4, schedule file Q5, Todoist project Q6, courses and modules Q7, detail level per unit Q8, filing mode Q9). If the student names nothing, stop and say that nothing was changed.
- Every topic except language and default detail level belongs to one semester, so Q3 comes first whenever one of them is named.

## Step 2: Ask

- Ask in the order of the table and use the options exactly as written: the validation map in Step 5 depends on the question numbers.
- Fixed-choice questions (Q1, Q2, the per-unit questions of Q8, and Q9) go through the `AskUserQuestion` tool, which saves the student round trips. Group the neighbours, up to four questions per call: Q1 with Q2, and the Q8 questions with Q9. Mark the current value on its option, for example `balanced (current)`. If the tool is not available, ask these in chat as well.
- Questions that need typed text (dates, names, folders) are asked in chat, one at a time, with the current value in brackets, for example `[current: balanced]`. On a first run the current values are the template's.
- After Q3, read `<root>/<semester>/secretary.yaml` if it exists and validate it (`--kind semester`, command in Step 5; exit 1 means invalid). When it is missing or invalid, this semester is on a first run: ask Q4 to Q9 for it, whatever topics were named.
- Write nothing until Step 4: an abandoned run then leaves the files as they were.

| # | Question | Options | Writes |
|---|---|---|---|
| Q1 | In which language should tasks be written? | `English` (en) / `German` (de) / other: type a language code | `output_language` |
| Q2 | Default detail level? | `minimal`: deliverables, exams, admin and acceptance / `balanced`: also lab and lecture prep and lecture reviews / `all`: also exam reviews and weekly resource rollups (types as in `task-policy.md` section 1) | `default_detail_level` |
| Q3 | Which semester are we configuring? | Each semester in `semesters[]` or existing as a folder under the root (`s{n}_{w\|s}{yyyy}`), plus `new semester`: type the id, for example `s2_s2027`. A typed id that already exists as a folder or a `semesters[]` entry is not created again: say so and ask Q3 again | Chooses the semester. A new id adds one `semesters[]` entry and creates the semester config |
| Q4 | Start and end of this semester? | `confirm` the current dates / `edit`: `start` and `end` as `YYYY-MM-DD`. A new semester has no dates yet: enter both. Never guess dates from the month. The other semesters keep their dates | the `start` and `end` of this semester's `semesters[]` entry |
| Q5 | Which schedule file? | Glob `<semester>/misc/schedule/*.json`. One file: propose it, `confirm` / `other`. Several: choose one. None: tell the student to put the schedule JSON there and run configure again, or accept the default `misc/schedule/schedule.json`, which `setup` creates from the template | `schedule` (relative to the semester folder) |
| Q6 | Do you already have a Todoist project for this semester? | `yes`: type its exact name as it appears in Todoist. `no`: type the name for the new project (default `Masters S{n} {W\|S}{yyyy}`). Configure never looks anything up in Todoist | `todoist.project` |
| Q7 | Courses and modules | See below | `courses[]` |
| Q8 | Detail level per unit? One question per unit | `inherit` / `minimal` / `balanced` / `all`. `inherit` for a course means the default level (Q2). For a module it means its container's level, and without one the default level. A container's own level stays unset unless the student asks for one | `detail_level` |
| Q9 | Filing mode? | `auto`: move a file only with an explicit course and folder signal / `confirm`: files move only after you approve the plan, and you can ask for details to see each move (recommended for the first runs) / `off`: nothing moves during a run, use `/secretary:file` later | `filing.mode` |

Keep `version: 1` and `routing_overrides` unchanged.

**Q7 details.** A course is one unit unless it has modules.

- Detection: a `MOD*_*` folder with no `lectures/` or `homework/` of its own, whose subfolders have them, is proposed as a container. Those subfolders are its modules.
- Existing folders: `confirm` / `edit` each unit (folder, code, section), or remove it.
- New course: ask "Does this course have modules?". Then type each module folder name until the student says done.
- Per unit (course or module):
  - folder (a module defaults to its subfolder name; a module folder may contain `&`, for example `E&P`);
  - code. A course defaults to the part of its folder name after the first `_` (`MOD1-01_IDSE` gives `IDSE`). A module defaults to its folder name with the non-alphanumeric characters removed (`E&P` gives `EP`). The code goes into every task key, so a wrong default is expensive;
  - Todoist section: do not ask. A new unit gets its code as `todoist_section`; an existing value is kept. Setup looks the name up in Todoist and offers the section the project already has, so the student never types a section name from memory;
  - for a module: `schedule_ids`. Read the schedule file. When it has no `courses[]` entries yet (the skeleton from setup), skip this question and leave the field unset: the validator rejects an id that is not in the file. Otherwise suggest the course ids that equal the module code or end in `_<module code>`, ignoring case (for example `SATS_CPC` for `CPC`); confirm or clear them.
- A container's own Todoist section is optional. Ask for it only if the student wants course-wide tasks in their own section.
- Write a leaf course as `folder`, `code`, `todoist_section`, `detail_level`. Write a container as `folder`, `code`, `modules[]`, plus the optional section and `detail_level`. A unit added here gets `detail_level: inherit` unless Q8 is asked for it.

## Step 3: Check the answers

These are the validator's rules; checking them now saves a write and a second round of questions. Re-ask a unit or field that fails.

- Semester ids match `s{n}_{w|s}{yyyy}`, with `n` from 1 to 4. Dates are real calendar dates, and the end is not before the start.
- Course folders match `MOD{n}-{nn}_{CODE}` with an alphanumeric `CODE` (for example `MOD1-01_IDSE`).
- A module folder is not empty, has no `/` or `\`, does not start with `.`, and is not one of `homework`, `labs`, `lectures`, `books`, `misc`, `random_notes`, `finished`, `in`, `out`, in any case.
- Unit codes are alphanumeric. Compared without regard to case, unit codes (containers and modules included), course folders and Todoist sections are unique across the semester, and module folders are unique within their container.
- The schedule path is `misc/schedule/<name>.json`.
- Each `schedule_ids` entry is a course id in the schedule file, and no id belongs to two modules.

## Step 4: Write

1. If `<root>/secretary.yaml` is missing, create it from `${CLAUDE_PLUGIN_ROOT}/reference/templates/secretary.global.yaml`. Its one `semesters[]` entry is a placeholder: turn it into the entry of the chosen semester.
2. A new semester in an existing global config gets one `semesters[]` entry (`id`, `folder` equal to the id, `start`, `end`).
3. Create `<root>/<semester>/` with `mkdir -p` only if it does not exist. Create the semester config from `${CLAUDE_PLUGIN_ROOT}/reference/templates/secretary.semester.yaml` if it is missing, and set its `semester` to the id. Replace the template's example course with the student's units. No `<...>` placeholder may remain. Do not create course, module or schedule folders or files.
4. Change existing files with `Edit`, on the fields a question owns and nothing else.

## Step 5: Validate

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind global <root>/secretary.yaml
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind semester <root>/<semester>/secretary.yaml
```

- **Exit 0**: valid. Go on.
- **Exit 1**: the config is wrong. Each output line is `<dotted.path>: <message>`. Map the path to a question:
  - `output_language` is Q1, `default_detail_level` Q2;
  - `semesters[n].id` and `.folder` are Q3, `semesters[n].start` and `.end` are Q4;
  - `semester` (the semester config's own id does not match its folder name) is Q3;
  - `schedule` is Q5, `todoist` is Q6, `filing` is Q9;
  - a path that ends in `.detail_level` is Q8; any other path starting with `courses` is Q7.

  Show each error in one sentence, ask only that question again, rewrite the field and validate again. After three failed attempts at one question, stop and tell the student what is wrong.
- **Exit 2**: not a config problem, and no field is named. Show the message and stop. When a Python package is missing, tell the student to install `pyyaml` and `jsonschema` for the `python3` that Claude Code runs: `pip install pyyaml jsonschema`, or, if pip says `externally-managed-environment`, the virtual-environment steps in the Dependencies section of `${CLAUDE_PLUGIN_ROOT}/README.md`. Then restart Claude Code and run configure again.

## Step 6: Done

When configure runs as part of `/secretary:setup`, skip this step: setup prints its own summary and next steps.

Print the settings changed in this run, one line each (all of them after a first run), and the paths of the files written. Then one line: run `/secretary:setup` next; it creates the folders, the schedule skeleton if needed, and matches the Todoist project and sections.
