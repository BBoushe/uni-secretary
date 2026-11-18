# secretary

## 1. What it is

Secretary is a Claude Code plugin that turns course material into Todoist tasks. You drop slides, PDFs, screenshots and pasted emails or announcements into an `in/` folder. It extracts deadlines and tasks, shows you a plan to confirm, and applies it to Todoist.

It then files the material into the course folders, writes an audit log for every run, and writes a short daily brief.

## 2. Installing the plugin

Once the plugin is published, install it from a marketplace. The placeholders `<owner>/<repo>` and `<marketplace>` are yours to fill in:

```
/plugin marketplace add <owner>/<repo>
/plugin install secretary@<marketplace>
```

Install the Todoist plugin as well (Doist's official MCP server):

```
/plugin marketplace add doist/todoist-mcp
/plugin install todoist@doist
```

These commands are not valid until the plugin is published. Until then, load a local clone for development:

```
claude --plugin-dir /path/to/uni_secretary
```

## 3. Dependencies

Secretary is tested on macOS. Files are moved with plain Python, so nothing in the file handling is tied to macOS; the install commands below use Homebrew, and other systems need the equivalent packages. Nothing is deleted or trashed: messages and screenshots are moved to a `misc/random_notes/` folder.

- **Claude Code**, with a Claude subscription or API credits. Verify: `claude --version`
- **The Todoist plugin and a Todoist account.** Log in through OAuth when prompted. Verify: start a session and check that the Todoist tools are listed (for example with `/mcp`).
- **Python 3 with PyYAML and jsonschema.** The plugin runs `python3`, so these modules must be importable by that `python3`. Verify: `python3 -c "import yaml, jsonschema"` (no output means success).
  If pip refuses with `externally-managed-environment`, do not force the install. Either:
  - create a virtual environment and put it first on your PATH: `python3 -m venv ~/.venvs/secretary && ~/.venvs/secretary/bin/pip install pyyaml jsonschema`, then add `~/.venvs/secretary/bin` to the front of PATH in your shell profile; or
  - use a Python from pyenv or the python.org installer, which is not externally managed.
  Restart the terminal and Claude Code afterwards, then run the verify command again.
- **poppler**, for PDF text extraction: `brew install poppler`. Verify: `pdftotext -v`
- **markitdown**, for pptx and docx text extraction: `brew install pipx`, then `pipx install 'markitdown[docx,pptx]'` (the quotes matter in zsh; the extras are required for Office files), then `pipx ensurepath`. Open a new terminal. If you already installed plain `markitdown`, run `pipx inject markitdown 'markitdown[docx,pptx]'`. Verify: `markitdown --help`

## 4. Quick start

Both paths start from a `Courses/` folder. Secretary writes only inside it.

**Existing folder structure** (for example the layout that setup creates): run `/secretary:setup`. It asks the configuration questions, then creates only what is missing. It never overwrites an existing `README.md` or schedule file. Run `/secretary:configure` at any time to change an answer (it first asks which settings to change) or to add a new semester (for example `s2_s2027`) next to the existing ones. A new semester gets its folders from `/secretary:setup`.

**Empty folder:** create `Courses/`, run `/secretary:setup`, and answer the questions. Setup asks for the semester, its dates, its schedule file and its courses, then creates the folders, the stub files and the Todoist project and sections.

**Existing READMEs.** A README written before `Group work` and `Submission` were added lacks those two fields. Onboard then stops and tells you to run `/secretary:intro <COURSE>`, which asks only for the missing fields.

**Then, for both paths:****

1. Put your schedule JSON into `<semester>/misc/schedule/` and re-run `/secretary:configure`, which picks it up. Write it in the format of `reference/schedule.schema.json`, by hand or by asking Claude to convert your timetable, because the plugin does not read PDFs or spreadsheets. The agent uses the schedule to resolve dates such as "before the next session".
2. For one course, put its introduction document in the course folder (or its `misc/`): a PDF, PPTX or DOCX whose name contains `intro`, `introduction`, `Einführung` (or `einfuehrung`), `orga`, `organisation` (or `organization`), `syllabus`, `Modulhandbuch` or `kickoff`. You can also write `intro_notes.md` (or `intro_notes.txt`) there, with what the introduction did not say (professors, grading, the German terms the course uses). Nothing else is needed.
3. Run `/secretary:intro <COURSE>`, for example `/secretary:intro IDSE`. It reads the introduction, fills the course `README.md` (the context the later runs use) and creates a Todoist ticket for every date and obligation the introduction states. It asks you once, in one list, for what it could not find: who does the work (alone or in a group), who submits, how members are graded, and where and how to submit. Answer `unknown` if you do not know yet. Read the plan, answer, and approve.
4. Drop material for that course into `<semester>/in/`. Prefix filenames with the date, for example `2026-11-02_ilias.md`, so conflicts resolve correctly.
5. Run `/secretary:onboard <COURSE>`, for example `/secretary:onboard IDSE`. Onboard stops if the README is missing or incomplete, and tells you to run `intro` first.
6. Read the plan table, answer the questions, and approve. Nothing is written to Todoist before you approve.
7. Run `/secretary:review` for the daily brief.

Repeat steps 2 to 6 for each course (or module). Use `/secretary:process` for new material after the backlog is done. `/secretary:help` lists the units whose README is incomplete.

### Courses with modules

Some courses are containers with modules, for example `MOD1-05_SaTS1` with CPC, E&P and UML. Configure asks whether a course has modules. Each module is then a unit with its own folders, README, Todoist section and detail level. Onboard one module at a time, for example `/secretary:onboard CPC`. Running onboard with the container's code lists its modules and asks which one.

### Task priority

Every task gets a priority from its due date: p1 within 10 days (or overdue), p2 within 14 days, p3 within 30 days, and p4 later or with no due date. Onboard and process set priorities on every run. Review is read-only, so it only lists tasks whose priority is stale.

### Folder layout and file naming

```
Courses/
├── secretary.yaml              global config (semester date ranges)
├── in/  out/                   global inbox and logs (multi-semester sorting)
├── s1_w2026/
│   ├── secretary.yaml          semester config (Todoist project, courses, filing mode)
│   ├── misc/schedule/*.json    session schedule (JSON), used to resolve relative dates
│   ├── in/                     semester inbox: drop material here
│   ├── out/                    run logs, run files and daily_briefs/
│   ├── misc/
│   └── MOD1-01_IDSE/
│       ├── books/  homework/finished/  labs/finished/  lectures/  misc/
│       ├── misc/random_notes/  messages and screenshots, moved here (never deleted)
│       ├── README.md           course context, filled by intro
│       └── intro_notes.md      optional: your notes for intro (.txt also works)
└── s2_s2027/ …
```

- Semester folders: `s{n}_{w|s}{yyyy}`, where `w` is winter, `s` is summer and `n` is 1 to 4 (for example `s1_w2026`).
- Course folders: `MOD{semester}-{nn}_{CODE}` (for example `MOD1-01_IDSE`). The code (`IDSE`) is used in task keys, such as `IDSE-HW-03`. Module folders inside a container can have any name, such as `E&P`.
- Input files: prefix the date where you can (`YYYY-MM-DD_<source>.<ext>`).

### How documents are read

Each input goes through one fixed chain. The orchestrator never reads a file's pages: the reader does, and the checker runs on every reading.

1. `to_text.sh` converts the file to text: PDF pages, slides and Word text. Images are not converted.
2. `scan.py` splits the text into pages and marks the image pages to look at: at most 10 for a lecture deck, at most 20 for other documents, spread evenly with the first and last page. It marks lines with a date, a trigger word (such as "due", "Abgabe" or "Abnahme") or a heading as hits. Trigger words are hints for the reader, not rules.
3. `batch_inputs.py` groups the inputs into batches. A Haiku reader agent reads each batch: the full text, the chosen image pages, and the unit README. It writes one digest per input: a one-sentence summary, the topics, a decision for each hit, and one ticket per thing the student does (a title that starts with a verb such as `Do`, `Submit` or `Attend`, a one-sentence description, and who does the work), each with a quote from the page.
4. `digest_check.py` checks each digest against the scan. It rejects a digest that skips a hit, leaves a chosen page unread, quotes text that is not on the cited page, uses a title without a verb, or gives a due date the script did not find in the text. Over-long summaries, descriptions and topics only produce warnings. An input whose digest fails gets one retry, for that input only. If the second try fails, the file is held and the plan asks about it.

The reader never types a date. A due date points to a date the script found (for example `p4-h1`), and the script writes the ISO date. The one exception is a date printed on an image page, which the reader copies as printed (`due seen`) and the script parses.

### Lecture summaries

Each lecture deck (a slide deck with a lecture number) adds one row to `lectures/summaries.md` in its unit folder: the date, the lecture, the deck, its summary and its topics. The review tickets point to that file. The row is written after the files step.

### What a ticket looks like

The plan is one line per ticket, so you can read it in seconds:

```
+ Do Lab 1.2: Docker containers · 12.11 · hours · individual · p1
+ Submit Lab 1.2 · 14.11 23:59 · group · p1
+ Attend Lab 1.2 acceptance · 18.11 10:00 · p1
+ Revise lecture 3: Link layer · 17.11 · p2
~ Submit Homework 3 · 14.11 → 21.11
Past, not created (6): Lab 0, Team sign-up, …
Files: 5 → course folders, 2 notes → misc/random_notes
```

The full tables are one step away (`plan_summary.py --details`). A ticket's description starts with one line on what the task is about, then the file line (source, due date, channel), then the key (for example `DS1-LAB-01-2`):

```
Configure the case-study networks in GNS3; needs GNS3 2.2.61 and the VPN.
📄 Lab_1.2.pdf p.2–9 · 🕐 2026-11-12 · ILIAS

key: DS1-LAB-01-2
source: Lab_1.2.pdf p.2–9
---
2026-10-20: created (source: Lab_1.2.pdf p.2–9)
```

One assignment gives one `Do` ticket, due two days before its deadline. Its `Submit` ticket carries the deadline, so you can still revise the work before it. Acceptance sessions, registration windows and exams get their own tickets. Past items are not created; the plan lists them on one line. Each later change to a ticket adds one dated line, and the key is what the next runs use to find the ticket again.

## 5. Getting help

Run `/secretary:help`. It explains the plugin, checks the state of your `Courses/` folder (config, unfinished runs, files waiting in `in/`, the latest brief and log), and recommends the next command. It is read-only.

## 6. Safety guarantees

- Secretary writes only inside `Courses/`. It never touches `Archive/`, `Resources/` or any `finished/` folder.
- It never overwrites a file. A name clash gets a suffix, such as `IDSE_L05 (2).pdf`.
- It never deletes or trashes anything. Messages (`.md`, `.txt`, `.eml`) and screenshots are moved to `misc/random_notes/` in their unit, or in the semester when the unit is unclear, where you can read or remove them yourself.
- It applies changes to Todoist before it moves any file, so a crash cannot lose an input. Tasks are never deleted, and each task has a stable key, so repeated material updates the same task.

## 7. Status

Version 0.1.0. Not yet tested against a live Todoist project.

## 8. Before release: open decisions

This section is for the author. Remove it before publishing.

- **Folder layout.** Now: the course subfolders (`books/`, `homework/finished/`, `labs/finished/`, `lectures/`, `misc/`) and the semester subfolders (`misc/introduction_day/`, `misc/misc/`, `misc/schedule/`, `out/daily_briefs/`) are fixed. Question: should a student be able to configure them? Options: (a) keep them fixed; (b) add an optional `folders:` block in the semester config with defaults; (c) ship the layout as a replaceable template.
- **Naming.** Now: semester ids `s{n}_{w|s}{yyyy}` and course folders `MOD{n}-{nn}_{CODE}` are fixed patterns, checked by configure and the schemas. Question: should they be free text? Options: (a) keep the patterns; (b) free text, with the code taken from the folder name; (c) patterns with a documented override.
- **Schedule format.** Now: the schedule JSON has the FH Dortmund shape (`time_slots_EF`, the EF campus, and component names SV and Ü). Question: should there be a generic version? Options: (a) keep the FH shape as the only format; (b) a generic format, and the FH shape as one importer; (c) accept any calendar and let the agent map it.
- **Task keys for PREP, REV and ACC.** Now: these keys use the event date until schedules carry session numbers (`session_no`). Lecture reviews use the `REV` type with the session code, or the deck date when the session has none. Acceptance sessions use `ACC`. Question: which key scheme is final? Options: (a) require `session_no` in the schedule before onboarding; (b) keep dates; (c) use the date and session code together.
- **Output language.** Now: set per student in the global config, default `en`. Question: confirm the default. Options: (a) keep `en`; (b) ask in configure with no default; (c) default to the language of the course README.
- **Platform.** Now: tested on macOS. Files are moved with plain Python (no trash, no Finder), so the code is not macOS-specific; the install commands use Homebrew. Question: do you need install steps for Linux or Windows? Options: (a) keep the macOS steps; (b) add Linux and Windows install steps; (c) say nothing more.
- **Distribution.** Now: no LICENSE, no icon, no author in `plugin.json`, and not published. `claude plugin validate` flags the missing LICENSE and icon. Question: what is the license, the author, the icon and the marketplace listing? Options: (a) MIT and a private marketplace first; (b) a public listing in the doist-style marketplace; (c) keep it internal.
- **Todoist naming.** Now: configure takes the project and section names as typed and offers the unit code as the default section name; it never looks anything up in Todoist. Setup matches names case-insensitively, writes the Todoist spelling back into the config when it differs, and asks before creating any project or section. Question: is that enough for other students? Options: (a) keep it; (b) let configure look names up in Todoist; (c) generate names from a fixed scheme.
- **Courses with modules.** Now: a course can be a container with modules, each a unit with its own folders, README and section. The structure is written for FH Dortmund, for example SaTS1 with CPC, E&P and UML. Question: do other students need modules? Options: (a) keep them as an optional feature, as now; (b) remove them and treat every course as one unit; (c) keep them and document one worked example.
- **Vision fallback threshold.** Now: `MIN_CHARS = 40` in `scripts/scan.py`. A PDF page with fewer non-space characters than this (outside repeated headers and footers) is read as an image. Question: is 40 right for slides with figures and little text? Options: (a) keep 40; (b) raise it, so more slides are read as images; (c) make it a setting in the global config.
- **Summary length.** The reader's summary is at most 60 words, checked by `digest_check.py` (`SUMMARY_MAX_WORDS`), which warns and cuts when it is exceeded and does not fail.
- **Effort thresholds.** Now: constants in `scan.py`. `days` only when the pages are 12 or more and there are 25 or more tasks, or a project or report word; `<1h` when there are 3 or fewer tasks and 2 or fewer pages; otherwise `hours`. Only `Do` deliverables get an effort label. Images, messages and lecture decks have no effort. Question: are the thresholds right for your courses? Options: (a) keep them; (b) lower the `days` thresholds; (c) set them per course.
- **Image cap.** Now: `scan.py` reads at most 10 image pages of a lecture deck and 20 of other documents, spread evenly with the first and last page. Question: is that enough for image-heavy decks? Options: (a) keep 10 and 20; (b) raise them; (c) set them per course.
- **Shipped structure as a template or as the default.** Now: the structure is the single default. Question: should a student be able to replace it with their own template? Options: (a) keep one default; (b) ship a template folder that setup copies from, so a student can replace it; (c) a documented fork.
