# Routing and filing

Read this file in pipeline phase 4 (filing plan) and phase 9 (files). Section numbers are referenced from `pipeline.md`.

All paths are relative to the **Courses root** (`<C>`, the folder with `secretary.yaml`). A `dest` in a run file is a folder path relative to `<C>` with a trailing slash, for example `s1_w2026/MOD1-01_IDSE/lectures/`. The file keeps its name in the destination.

Nothing is deleted. Messages and screenshots are moved to a `random_notes` folder, where they can be read or removed by hand.

## 1. Destinations

**Unit path.** A unit is a leaf course or a module. The unit path is:

- `<semester>/<course-folder>` for a leaf course, for example `s1_w2026/MOD1-01_IDSE`;
- `<semester>/<course-folder>/<module-folder>` for a module, for example `s1_w2026/MOD1-05_SaTS1/CPC` or `s1_w2026/MOD1-05_SaTS1/E&P`. The module folder name may contain `&`; quote paths accordingly.

A container course (one with modules) has no subfolders of its own for documents. A document that names no module therefore stays unfiled.

**Folder layout (existing, do not create other folders):**

```
<C>/<unit path>/{homework,labs,lectures,books,misc}/
<C>/<unit path>/misc/random_notes/
<C>/<semester>/misc/misc/
<C>/<semester>/misc/random_notes/
```

A module folder name must not be one of the reserved names `homework labs lectures books misc finished in out`. `move_files.py` rejects a destination that uses one as a module folder.

Inside a unit, `homework/finished/` and `labs/finished/` are the student's folders. They are never a destination and never a source (section 3).

| Input | Destination `dest` (unit path = the unit resolved in pipeline phase 2) | `action` |
|-------|------------------------------------------------------------------------|----------|
| Homework or assignment sheet | `<unit path>/homework/` | `move` |
| Lab sheet | `<unit path>/labs/` | `move` |
| Lecture slides | `<unit path>/lectures/` | `move` |
| Book or book chapter | `<unit path>/books/` | `move` |
| Syllabus, course information, other unit-specific documents | `<unit path>/misc/` | `move` |
| Semester-wide document that is not course-specific | `<semester>/misc/misc/` | `move` |
| Announcement, email or chat message (`kind: message`) | `<unit path>/misc/random_notes/`, or `<semester>/misc/random_notes/` when the unit is unclear | `move` |
| A screenshot of a message (`kind: image`, see 2.2) | the same `random_notes` folder as a message | `move` |
| Any other image (`kind: image`) | the folder its signals name, otherwise stays in `in/` | `move` or `leave` |
| Anything unclear | stays in `in/` and is reported as unfiled | `leave` |

**Attachments.** A message that carries an attached PDF is two inputs: the message (`kind: message`, moved to `random_notes`) and the PDF (a document, routed by its own content). Never let the message decide the destination of its attachment.

**`routing_overrides` (semester config) is not used in v0.1.** It must be `{}`. If it has content, the pipeline ignores it and records `routing_overrides ignored (v0.1)` in the run log. Routing is the defaults in the table above.

## 2. Filing modes

The mode is `filing.mode` in the semester config. The pipeline applies it in phase 4 and phase 9.

| Mode | Plan shows | During a run | Later |
|------|-----------|--------------|-------|
| `off` | File operations as `pending` | Nothing moves | `/secretary:file` executes the pending operations |
| `confirm` | The number of moves; each move with `plan_summary.py --details` | Executed only after the user approves the plan (phase 6) | Leftovers via `/secretary:file` |
| `auto` | Moves that have explicit signals, and every message and screenshot | Executed after apply and log (phase 9) | Anything without a signal is `leave` (unfiled) |

Messages and screenshots are moved to `random_notes` under `auto` and `confirm`, and stay `pending` under `off`. Their content survives as the `source` of the tasks and in the log.

### 2.1 Explicit signals for `auto`

There is no numeric confidence. A document is moved under `auto` only when **both** signals below are present **in the document** (its filename, or the `title` and `summary` that the reader wrote to digest.json; the orchestrator never reads the first page). A signal in the email that carries the file does not count for the file.

**Course signal** (any one):

- The course code in the filename, for example `IDSE_L05.pdf`, `AWE-HW-02.pdf`, or the folder-style `MOD1-01`.
- The course code or full course name in the digest's `title` or `summary`, for example `IDSE Lecture 5`.
- For a module: the module's `code` or its folder name in the filename or in the digest's `title` or `summary`, for example `CPC`, `E&P`, or `MOD1-05_SaTS1/CPC`. A module code is a course signal for its own unit.
- A **container-only** signal, meaning the container's code or folder (`SaTS1`, `MOD1-05`) with no module code, is not enough for `auto`. It is `leave`.

**Folder signal** (any one that fits the chosen folder):

| Folder | Signal in the filename, or in the digest's `title` or `summary` (EN / DE) |
|--------|-----------------------------------------------|
| `homework/` | "Homework", "Assignment", "Exercise sheet" / "Übungsblatt", "Übung", "Aufgabenblatt" |
| `labs/` | "Lab 3", "Lab sheet" / "Praktikum 3", "Laborübung" (a number makes it explicit) |
| `lectures/` | A slide header with "Lecture N" or "Vorlesung N", or a deck title with "Lecture" / "Folien" |
| `books/` | "Chapter", "ISBN", a publisher page / "Kapitel", "Buch" |
| `misc/` | "Syllabus", "Course information" / "Modulhandbuch", "Modulbeschreibung" |

**Examples under `auto`:**

- `IDSE_L05.pdf`, digest title "IDSE Lecture 5": course signal and folder signal, so `lectures/`.
- `Lab4.pdf`, digest title "AWE Lab 4": course signal (in content) and folder signal, so `labs/`.
- `Lab4.pdf` with no course code anywhere: folder signal only, so `leave`.
- `scan_0042.pdf`, a slide photo with no text: no signal, so `leave`.
- A PDF attached to an ILIAS message whose digest title says "IDSE Übungsblatt 3": `homework/`. The message itself goes to `random_notes`.
- `CPC_HW2.pdf`, digest title "CPC Homework 2" in `MOD1-05_SaTS1`: module code and folder signal, so `<semester>/MOD1-05_SaTS1/CPC/homework/`.
- `SaTS1_Uebung.pdf`, digest title "SaTS1 Übungsblatt 2" with no module code: container-only course signal, so `leave`.

### 2.2 Kind of an input

The kind comes from the file extension (pipeline phase 1, step 4):

- `message`: `.md`, `.txt`, `.eml`. Moved to `random_notes` under `auto` and `confirm`.
- `document`: `.pdf`, `.pptx`, `.docx`. Filed by its signals, never moved to `random_notes`.
- `image`: `.png`, `.jpg`, `.jpeg`, `.webp`. An image is a screenshot of a message when the reader's first page line for it starts with `screenshot`. A screenshot goes to `random_notes`. Any other image is filed by its signals or stays in `in/`.

## 3. Guardrails

1. **Never touch `finished/`.** Do not read, move into, or move out of any folder named `finished`.
2. **Never overwrite.** On a name clash, add a suffix (section 5).
3. **Never delete.** Nothing is trashed or removed. A file is only moved, or left where it is.
4. **Write only inside `<C>`.** Never touch `Archive/` or `Resources/`, and never create a folder outside the layout in section 1.
5. **Only the listed folders are destinations.** Messages and screenshots go to `misc/random_notes/`. A document never goes there.
6. **Move only after apply and log.** A file is never moved before its Todoist ops are applied and the run is logged.
7. **Do not move an input that has a `failed` Todoist op.** It stays in `in/` so a retry still has its source.
8. **Destinations must exist in the layout** (section 1). `setup` creates the `misc/random_notes/` folders. A file whose destination folder is missing is reported as a failure, not created. A module path is valid only if the module folder exists under its container.

## 4. Semester resolution (global scope only)

Used for each input in `Courses/in/`, in this order:

1. **Date candidate.** Take the input's `source_date` and find the `semesters[]` range in `<C>/secretary.yaml` that contains it. A date that falls in exactly one range is a candidate. If `source_date` is null, use today's date as a candidate only when the input has no course code and today falls in exactly one range. Never guess from the month.
2. **Course code overrides the date.** A course code in the filename or content identifies the semester:
   - `MOD<n>-…` means the semester whose id starts with `s<n>_` (for example `MOD1-01_IDSE` means `s1_w2026`).
   - A code from a course in a semester's config means that semester. This covers a leaf course's `code`, a module's `code` (`CPC` in `MOD1-05_SaTS1` resolves exactly like a course code), and a container's `code`. If the code matches in more than one semester config, it is not a signal: fall back to the date candidate.
   This matters in February and March, when winter exams, resits and summer registration overlap.
3. **Conflict:** if the course code and the date candidate name different semesters, the course code wins, and the run summary notes the override.
4. **Unclear:** if neither signal is clear, the input is `leave` (unfiled) and a question is asked.

The resolved semester decides three things: the Todoist project of its ops, the destination folder, and which semester's `out/` gets the filtered log copy.

## 5. Name clashes

Applies to every `move`. Checked at execution time by `move_files.py`.

- If `<dest>/<name>` exists, add a suffix before the extension: `IDSE_L05 (2).pdf`, then `IDSE_L05 (3).pdf`, and so on. Use the lowest free number.
- Never overwrite an existing file, even one with identical content.
- If the source is already gone and a file with the same name exists at the destination, the op counts as `done`. This makes a rerun idempotent.
- The planner shows a clash in the run summary when it can see the destination (for example `IDSE_L05.pdf → … (will be IDSE_L05 (2).pdf)`).
