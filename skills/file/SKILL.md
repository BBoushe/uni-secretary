---
name: file
description: Move the files that a run left pending into their folders, and decide where unfiled leftovers belong. Run it after a run, or when filing mode is off.
disable-model-invocation: true
model: haiku
allowed-tools: Read, Edit, Glob, Bash(python3 *scripts/move_files.py *), Bash(python3 *scripts/validate_config.py *), Bash(python3 *scripts/run_status.py *)
---

# secretary: file

Plugin root: `${CLAUDE_PLUGIN_ROOT}`. The rulebooks under `reference/` write this placeholder literally; read it as this path.

Files are moved only by `scripts/move_files.py`: it never overwrites and records every move in the run file. This skill decides nothing that the run file has not recorded, except for the unfiled (`leave`) items, which the student decides here. It never touches Todoist. Nothing is deleted or trashed: every file is moved, or stays where it is.

## Step 0: Find the root and read the rules

The root is the nearest folder, starting at the working directory and walking up to the filesystem root, whose `secretary.yaml` has a top-level `semesters` key. A `secretary.yaml` with a top-level `semester` key is a semester config, not the root.

1. No root found: ask for the path to `Courses/` and check with `Glob` that it exists. Use it as the root.
2. Read the global config (`<root>/secretary.yaml`). If the working directory is inside a semester folder, consider that semester only; otherwise consider every semester. Read the semester config of each semester in scope: its `courses[]` give the unit folders.
3. Read `${CLAUDE_PLUGIN_ROOT}/reference/routing.md` sections 1 (destinations) and 3 (guardrails), and `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md` phase 9 (Files).

## Step 1: Find pending file ops

1. Closed runs: `<semester>/out/*.run.json` for each semester in scope, and `<root>/out/*.run.json`. Keep the runs that have at least one `file_ops` item with `status: pending`.
2. Open run: `<semester>/in/.secretary-run.json` for each semester in scope, and `<root>/in/.secretary-run.json`, where it exists. Act on it only when its `phase` is `filing`. Otherwise say that the run is still open and that `/secretary:<mode>` finishes it first, with `<mode>` taken from the run file's `mode`; stop for that run.
3. Show the pending items as a list grouped by run, one line each: file, action (`move` or `leave`), destination, reason. When no run has a pending item, say so and stop.

The check is that you can name every run you will act on.

## Step 2: Resolve `leave` items

For each `leave` item, ask the student for a destination. A `dest` in a run file is a folder path relative to the root, starting with the semester folder and ending with `/`. The semester is the item's `semester` field, or else the semester folder that holds the run. Offer these, with the real folder names filled in:

- `<semester>/<course-folder>/<subfolder>/` for a course without modules, where the subfolder is `homework`, `labs`, `lectures`, `books` or `misc`;
- `<semester>/<course-folder>/<module-folder>/<subfolder>/` for a module. A container course has no document folders of its own, so offer its modules only, never the container folder;
- `<semester>/misc/misc/` for a semester-wide document;
- for an item whose `kind` (in `file_ops`, or else in the matching `inputs` entry) is `message` or `image` only: `<semester>/<course-folder>/misc/random_notes/`, `<semester>/<course-folder>/<module-folder>/misc/random_notes/` or `<semester>/misc/random_notes/`. A document never goes to `random_notes`;
- keep it in `in/`.

If the student asks to delete a file, say that nothing is deleted: the file stays in `in/` or goes to a folder the student names, and the student can remove it by hand.

Record each answer in the run file with `Edit`:

- a destination folder: set `action` to `move` and `dest` to the folder;
- the student keeps the file in `in/`: leave `action` as `leave`.

Leave `status` alone: `move_files.py` and `run_status.py` own it, so the run file always shows what really happened. Then validate each run file you edited:

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind run <path to run file>
```

- Exit 0: go on.
- Exit 1: each line is `<dotted.path>: <message>`. For a path that is `file_ops[n].action` or `file_ops[n].dest`, a field this step wrote, fix it with the student and validate again. Any other error is not this skill's to repair: show it and skip that run.
- Exit 2: show the message and stop for that run.

## Step 3: Retry failed file ops (only when the student asks)

`move_files.py` acts only on `pending` ops, and `failed` is final for it, so a retry needs the student's say-so.

1. List every `file_ops` item with `status: failed` in the chosen run files: file, action, destination and `error`.
2. Ask the student which ones to retry. Do not retry any other op.
3. For the chosen ops only, set `status` to `pending`, one call per run file:
   ```
   python3 ${CLAUDE_PLUGIN_ROOT}/scripts/run_status.py --run-file <path> --file <name> [--file <name> ...] --status pending
   ```
   The script clears each op's `error` and saves the file atomically. Exit 2 means nothing changed: show its message.
4. Validate the run file (command in Step 2). Then continue with Step 4 for that run.

## Step 4: Dry run, confirm, execute

1. For each run file with pending ops, run:
   ```
   python3 ${CLAUDE_PLUGIN_ROOT}/scripts/move_files.py --run-file <path> --dry-run
   ```
   Show the output. Exit codes:
   - 0: no failed op in the run file.
   - 1: the run file has at least one `failed` op. The output lists only the pending ops, so a failure that is not in the output is an old one: list those from the run file's `file_ops` (file and `error`). Failed ops are not retried here (Step 3).
   - 2: a problem with the run file or its phase, with a message and no ops listed. Show the message and stop for that run.
2. Ask the student to confirm. Wait for a clear yes; without it, stop.
3. Run the same command without `--dry-run`. Show the result.
   - Exit 1: show each failed op with its `error`. Do not retry anything on your own: a failed op needs the student's decision.
   - Exit 2: show the message and stop for that run.
   - `blocked` lines mean the file's Todoist op is not finished. Those ops stay pending; say so.

## Step 5: Report

One line per run: the last line `move_files.py` printed (`moved=… random_notes=… failed=… blocked=…`), copied as it is. Then name the destination folders, the files left unfiled (they stay in `in/` until filed), and each failed op with its error. If any op failed, add: say "retry failed" to try again.

If a run was in phase `filing` and this skill moved its files, the run is still open. Say so, and tell the student to run `/secretary:<mode>` (the run file's `mode`) to resume and close it. Do not close the run yourself: the resumed command finishes the remaining steps and closes it.
