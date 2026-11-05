---
name: setup
description: Set up the secretary plugin for a semester. Runs configure, creates the folders and stub files that the configs name, checks the Todoist connection and reconciles the semester project and course sections with Todoist, asking before any creation. Use when the user asks to set up, initialise or prepare secretary, or a new semester.
disable-model-invocation: true
allowed-tools: Read, Write, Edit, Glob, Bash(mkdir -p *), Bash(python3 *scripts/validate_config.py *), mcp__plugin_todoist_todoist__find-projects, mcp__plugin_todoist_todoist__add-projects, mcp__plugin_todoist_todoist__find-sections, mcp__plugin_todoist_todoist__add-sections, mcp__plugin_todoist_todoist__user-info
---

# secretary: setup

Run once per semester. Setup is idempotent: it creates only what is missing and never overwrites an existing file or folder. It never moves or deletes anything.

## Step 0: Resolve scope

**Root rule.** The root is the nearest folder, walking up from the working directory, whose `secretary.yaml` has a top-level `semesters` key. If no root is found, ask the user for the path to `Courses/` and use that. Never create config in a guessed place.

## Step 1: Configure

Read `${CLAUDE_PLUGIN_ROOT}/skills/configure/SKILL.md` and run its full flow now. It is the only place the questions are defined. It ends with the global and semester config written and valid. If the user cancels, stop here.

## Step 2: Create what the configs name

Read the global and semester configs. Create only what is missing. Check each path with `Glob` before creating it, and create folders with `mkdir -p`.

1. Root: `<root>/in/` and `<root>/out/`.
2. Semester `<semester>`: `<semester>/in/`, `<semester>/out/`, `<semester>/out/daily_briefs/`, `<semester>/misc/introduction_day/`, `<semester>/misc/misc/`, `<semester>/misc/schedule/`, `<semester>/misc/random_notes/`.
3. The schedule file named by `schedule`: if missing, read `${CLAUDE_PLUGIN_ROOT}/reference/templates/schedule.json` and write it unchanged. Never overwrite it.
4. For each `courses[]` entry:
   - **Leaf course** (`folder`): create the course folder with its layout: `books/`, `homework/finished/`, `labs/finished/`, `lectures/`, `misc/`, `misc/random_notes/`, and `README.md` from `${CLAUDE_PLUGIN_ROOT}/reference/templates/course-README.md`, filled with the code and Todoist section.
   - **Container** (`modules[]`): create only the container folder. Do not create the container's own layout or README. For each module, create the module folder with the same full layout and README, and name the parent course in its README.

Never write over an existing file. Record every folder and file as "created" or "already existed".

## Step 3: Check the Todoist connection

Call `mcp__plugin_todoist_todoist__user-info`, a read-only tool. If it fails or the tools are missing, stop Step 4 and tell the user:

1. Run `/plugin marketplace add doist/todoist-mcp`, then `/plugin install todoist@doist`.
2. Authenticate the Todoist connection (OAuth) when prompted.
3. Run `/secretary:setup` again. Scaffolding already done is kept.

## Step 4: Reconcile the Todoist project and sections

**Nothing is created silently.** Each name in the config is first looked up. A name that is found is used. A name that is not found needs the user's decision.

1. **Project.** `find-projects` with `searchText` = `todoist.project`. Accept an exact case-insensitive match. If there is none, list the closest matches (projects sharing a word or prefix with the name) and ask the user to choose one of:
   - **pick**: use that project. If its exact name differs from the config, write it back to `todoist.project`, re-validate the semester config, and continue;
   - **create**: after a confirmation that names the project, call `add-projects` with `projects: [{"name": "<name>"}]`;
   - **re-enter**: the user types a name, and this step runs again.
2. **Sections.** `find-sections` with the project ID and no `searchText`, to list the existing sections. For each unit whose `todoist_section` is not an exact match, follow the same three choices. Pick writes the exact name back into that unit's `todoist_section` and re-validates. Create asks for confirmation for the batch, then calls `add-sections` with `sections: [{"name": "<section>", "projectId": "<id>"}]`. A container's section is only checked if it is set.
3. Never rename or delete an existing project or section.

## Step 5: Summary

Print one list:

- Created: each folder and file created in Step 2.
- Already existed: each folder and file that was kept.
- Todoist: each project and section, marked found, picked, created or skipped.
- Next steps: put your schedule JSON in place of the skeleton if it is one. For each unit, put its introduction document (or `intro_notes.md`) in the unit folder or its `misc/`, and run `/secretary:intro <UNIT>` (it fills the README, asks about group work and submission, and creates the tickets for the dates it states). Then run `/secretary:onboard <UNIT>` (a course code or a module code) after dropping that unit's material into `<semester>/in/`, or `/secretary:process` for ongoing material.
