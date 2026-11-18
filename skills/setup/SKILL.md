---
name: setup
description: "Prepares a semester: runs configure, creates the folders and stub files, and matches the Todoist project and sections. Run it once per semester, first."
disable-model-invocation: true
model: sonnet
allowed-tools: Read, Write, Edit, Glob, AskUserQuestion, Bash(mkdir -p *), Bash(python3 *scripts/validate_config.py *), mcp__plugin_todoist_todoist__find-projects, mcp__plugin_todoist_todoist__add-projects, mcp__plugin_todoist_todoist__find-sections, mcp__plugin_todoist_todoist__add-sections, mcp__plugin_todoist_todoist__user-info
---

# secretary: setup

Run once per semester. Setup is idempotent: it creates only what is missing and never replaces a file or folder that exists. The one edit it makes to an existing file is writing a Todoist project or section name back into the config (Step 4). It never moves or deletes anything.

## Step 0: Find the root

The root is the nearest folder, starting at the working directory and walking up to the filesystem root, whose `secretary.yaml` has a top-level `semesters` key. A `secretary.yaml` with a top-level `semester` key is a semester config, not the root.

No root found: ask for the path to `Courses/` and check with `Glob` that it exists. Use it as the root. Never create config in a guessed folder.

## Step 1: Check the Todoist connection

Call `mcp__plugin_todoist_todoist__user-info`, a read-only tool. Checking first spares the student from answering every question and then learning that Todoist is missing.

- It answers: Todoist is connected. Go on.
- It fails or the tools are missing: Todoist is unavailable. Tell the student:
  1. Run `/plugin marketplace add doist/todoist-mcp`, then `/plugin install todoist@doist`.
  2. Authenticate the Todoist connection (OAuth) when prompted.
  3. Run `/secretary:setup` again once it is connected. Scaffolding already done is kept.

  Then continue with Steps 2 and 3. Step 4 is skipped, and the summary says to run setup again once Todoist is connected.

## Step 2: Configure

Read `${CLAUDE_PLUGIN_ROOT}/skills/configure/SKILL.md` and run its flow now, except its Done step (setup prints its own summary). It is the only place the questions are defined. Always ask its Q3 (which semester), even when the student changes only global settings: setup works on that semester.

The check is that the global and the semester config are written and validate (exit 0). If the student cancels, stop here.

## Step 3: Create what the configs name

Read the global and the semester config. Create only what is missing. Check each path with `Glob` before creating it, and create folders with `mkdir -p`.

1. Root: `<root>/in/` and `<root>/out/`.
2. Semester `<semester>`: `<semester>/in/`, `<semester>/out/`, `<semester>/out/daily_briefs/`, `<semester>/misc/introduction_day/`, `<semester>/misc/misc/`, `<semester>/misc/schedule/`, `<semester>/misc/random_notes/`.
3. The schedule file named by `schedule`: if missing, read `${CLAUDE_PLUGIN_ROOT}/reference/templates/schedule.json` and write it unchanged.
4. For each `courses[]` entry:
   - **Leaf course** (`folder`): create the course folder with its layout: `books/`, `homework/finished/`, `labs/finished/`, `lectures/`, `misc/`, `misc/random_notes/`, and `README.md` from `${CLAUDE_PLUGIN_ROOT}/reference/templates/course-README.md`, filled with the code and Todoist section.
   - **Container** (`modules[]`): create only the container folder. Do not create the container's own layout or README. For each module, create the module folder with the same full layout and README, and name the parent course in its README.

Write over no existing file: an existing README or schedule is the student's work. Record every folder and file as "created" or "already existed". The check is that each path above now exists.

## Step 4: Match the Todoist project and sections

Skip this step when Step 1 found Todoist unavailable.

**Nothing is created silently.** Each name in the config is first looked up. A name that is found is used. A name that is not found needs the student's decision.

**Name matching, for the project and for every section.** Match case-insensitively. Whenever the name in Todoist differs from the name in the config in any character, case included, write the Todoist name back into the config (`todoist.project` or the unit's `todoist_section`) and re-validate the semester config (`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind semester <semester config>`, exit 0 required; otherwise show the messages and stop). The reason: the applier looks both up by exact name, so a config that differs only in case would fail there.

1. **Project.** `find-projects` with `searchText` = `todoist.project`. Take the case-insensitive match. If there is none, list the closest matches (projects sharing a word or prefix with the name) and ask the student to choose one of:
   - **pick**: use that project, with the name matching rule above;
   - **create**: after a confirmation that names the project, call `add-projects` with `projects: [{"name": "<name>"}]`;
   - **re-enter**: the student types a name. Write it to `todoist.project`, re-validate, and run this item again.
2. **Sections.** `find-sections` with the project ID and no `searchText`, to list the existing sections. For each unit whose `todoist_section` has no case-insensitive match, first look for a section the project already has for that unit. An existing section is a **candidate** for a unit when, ignoring case, its name equals the unit's folder name, or contains the unit's code or folder name as a whole token (not directly preceded or followed by a letter or digit). Example: section `MOD1-03_DS1` is a candidate for the unit with code `DS1`. List every unit that has exactly one candidate in one question (`<config name> → <existing section>`, one line each) and ask whether to use them; for each one accepted, apply the name matching rule above (the existing name goes into the config), and write the same name into the `Code / Todoist section` line of the unit's `README.md` if that file exists. This is what makes the plugin work on a project that already had sections before setup ran. For a unit with no candidate, several candidates, or a declined one, follow the same three choices (pick lists the candidates first). Create asks for one confirmation for the batch, then calls `add-sections` with `sections: [{"name": "<section>", "projectId": "<id>"}]`. A container's section is checked only if it is set.
3. Never rename or delete an existing project or section.

The check is that every project and section in the config now exists in Todoist under exactly that name, or was skipped by the student.

## Step 5: Summary

Print one list:

- Created: the folders and files created in Step 3, by their top folder.
- Already existed: what was kept.
- Todoist: each project and section, marked found, picked, created or skipped. If Step 1 found Todoist unavailable: "not reconciled; run `/secretary:setup` again once Todoist is connected".
- Next steps: put your schedule JSON in place of the skeleton if it is one. For each unit, put its introduction document (or `intro_notes.md` / `intro_notes.txt`) in the unit folder or its `misc/`, and run `/secretary:intro <UNIT>` (it fills the README, asks about group work and submission, and creates the tickets for the dates it states). Then run `/secretary:onboard <UNIT>` (a course code or a module code) after dropping that unit's material into `<semester>/in/`, or `/secretary:process` for ongoing material.
