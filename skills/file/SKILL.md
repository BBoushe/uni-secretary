---
name: file
description: Move the pending files of secretary runs into their course or module folders, send messages and screenshots to misc/random_notes, and ask where unfiled leftovers belong. Use after a run, when filing mode is off, or when the user asks to file or sort material that secretary left in in/.
disable-model-invocation: true
allowed-tools: Read, Edit, Glob, Grep, Bash(python3 *scripts/move_files.py *), Bash(python3 *scripts/validate_config.py *), Bash(python3 *scripts/run_status.py *)
---

# secretary: file

Files are moved only by `${CLAUDE_PLUGIN_ROOT}/scripts/move_files.py`. This skill decides nothing that the run file has not recorded, except for unfiled (`leave`) items, which the user decides here. It never touches Todoist. Nothing is deleted or trashed: every file is moved, or stays where it is.

## Step 0: Resolve scope

**Root rule.** The root is the nearest folder, walking up from the working directory, whose `secretary.yaml` has a top-level `semesters` key. The semester config is a `secretary.yaml` in a semester folder with a top-level `semester` key. If no root is found, ask the user for the path to `Courses/` and use that.

1. Read the global config (`<root>/secretary.yaml`). If the working directory is inside a semester folder, consider that semester only; otherwise consider every semester.
2. Read `${CLAUDE_PLUGIN_ROOT}/reference/routing.md` for the destination options.
3. Read `${CLAUDE_PLUGIN_ROOT}/reference/pipeline.md`, phase 9, for the file rules.

## Step 1: Find pending file ops

1. Closed runs: `<semester>/out/*.run.json` and `<root>/out/*.run.json`. Keep the runs that have at least one `file_ops` item with `status: pending`. Skip copies of a run with a `run_id` already seen.
2. Open run: `<scope>/in/.secretary-run.json`, if it exists. Act on it only when its `phase` is `filing`. Otherwise tell the user the run is still open and that `/secretary:process` must finish it first. Stop for that run.
3. Show a list grouped by run: file, action (`move` or `leave`), destination, reason.

## Step 2: Resolve `leave` items

For each `leave` item, ask the user for a destination. Offer the options from routing.md, for example `<unit>/homework/`, `<unit>/labs/`, `<unit>/lectures/`, `<unit>/books/`, `<unit>/misc/`, `<unit>/misc/random_notes/`, `<semester>/misc/misc/`, `<semester>/misc/random_notes/`. A unit is a course, or a module under its container: for a container course, offer only its modules, as `<container>/<module>/<subfolder>/`, never the container's own folder. Also allow keeping the file in `in/`.

Record each answer in the run file with `Edit`:
- a destination folder: set `action` to `move` and `dest` to the chosen folder;
- the user keeps the file: leave `action` as `leave`.

Never change `status` by hand here. Then validate the run file:

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/validate_config.py --kind run <path to run file>
```

If validation fails, fix the field it names and validate again.

Messages (`.md`, `.txt`, `.eml`) and screenshots always go to a `misc/random_notes/` folder, not to a course folder. If the user asks for a message to be filed elsewhere, record that destination. If the user asks to delete a file, say that nothing is deleted: the file can be moved to `random_notes`, and the user can remove it by hand.

## Step 2b: Retry failed file ops (only when the user asks)

`move_files.py` acts only on `pending` ops, and `failed` is terminal for it. Retry only when the user asks.

1. List every `file_ops` item with `status: failed` in the chosen run files: file, action, destination and `error`.
2. Ask the user to confirm which ones to retry. Do not retry any other op.
3. For the confirmed ops only, set `status` to `pending` with one call per run file:
   ```
   python3 ${CLAUDE_PLUGIN_ROOT}/scripts/run_status.py --run-file <path> --file <name> [--file <name> ...] --status pending
   ```
   The script clears each op's `error` and saves the file atomically. Exit code 2 means nothing changed; show its message.
4. Validate the run file (command in Step 2). Then continue with Step 3 for that run.

## Step 3: Dry run, confirm, execute

1. For each run file with pending ops, run:
   ```
   python3 ${CLAUDE_PLUGIN_ROOT}/scripts/move_files.py --run-file <path> --dry-run
   ```
   Show the output.
2. Ask the user to confirm. Wait for a clear yes. Without it, stop.
3. Run the same command without `--dry-run`. Show the result.
4. If the script exits non-zero, show the failed ops and their errors. Do not retry anything else on your own.

## Step 4: Report

Print, for each run: files moved (to course folders, and to `misc/random_notes/`), left unfiled, and failed ops. Name the destination folders. Remind the user that `leave` items stay in `in/` until they are filed.

If a run was in phase `filing` and this skill moved its files, the run is still open. Say so, and tell the user to run `/secretary:process` to resume it and close it. Do not close the run yourself.
