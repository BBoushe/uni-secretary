# Reading contract

This file is the single definition of how an input is read. `scripts/scan.py`, `scripts/batch_inputs.py`, `agents/reader.md`, `scripts/digest_check.py` and pipeline phase 1 all follow it. If they disagree with this file, this file wins.

```
input ──to_text.sh──▶ converted text    (full text, always; <name>.pdf.txt, <name>.pptx.md, copy of .md/.txt/.eml)
      ──scan.py─────▶ scan.json          pages, hits, vision_read, effort, deck facts   (script)
                      scan.txt           the view the reader reads: text and hits per page (script)
      ──batch_inputs.py▶ batches         inputs grouped, effort per batch               (script)
      ──reader──────▶ digest.txt         summary, candidates, one line each             (Haiku agent, one per batch)
      ──digest_check.py▶ digest.json     validated, page counts and dates computed      (script)
```

Everything is written to `<work>/<file name>/` (`<work>` is the run's temp folder, printed by `dates.py run-id`), never into `in/`. `<file name>` is the input's full file name, extension included (`IDSE_L05.pdf/`), so `a.pdf` and `a.pptx` never share a folder.

The orchestrator reads the scan's summary line and `digest.json`. It never reads raw pages, the converted text, `scan.json` or `scan.txt`.

## 1. Supported formats

`python3 scripts/scan.py --formats` prints this list. It is the only list: pipeline phase 1 uses it.

| Kind | Extensions | Converted by | Pages |
|---|---|---|---|
| document | `.pdf` | `to_text.sh` (poppler) | one per PDF page |
| document | `.pptx` | `to_text.sh` (markitdown) | one per slide (`<!-- Slide number: N -->`) |
| document | `.docx` | `to_text.sh` (markitdown) | one |
| message | `.md` `.txt` `.eml` | `to_text.sh` (copy) | one |
| image | `.png` `.jpg` `.jpeg` `.webp` | nothing | one, always vision |

The kind follows from the extension: `message` for `.md` `.txt` `.eml`, `document` for `.pdf` `.pptx` `.docx`, `image` for the image extensions. Text is always extracted in full. `scan.py` chooses the image pages the reader must look at (`vision_read`). Nothing is deleted: messages and screenshots are filed to `misc/random_notes/` (`routing.md`).

## 2. `scan.py`

```
python3 scripts/scan.py <converted-file> --source <original-file> --kind document|message|image \
        --out <scan.json> [--semester-start YYYY-MM-DD --semester-end YYYY-MM-DD]
python3 scripts/scan.py --source <image-file> --kind image --out <scan.json>
python3 scripts/scan.py --formats
```

The positional `<converted-file>` is omitted only for images. Exit codes: 0 ok, 1 cannot read input, 2 usage error.

On success it prints exactly one summary line on stdout, which is all the orchestrator reads from the scan:

```
pages_total=<n> vision_pages=<n> vision_read=<n> effort=<<1h|hours|days|null> hits=<n> hints=<n> no_text=<true|false> is_lecture_deck=<true|false> source_date=<YYYY-MM-DD|null> view=<X.txt path> file=<scan.json path>
```

`hits` counts the hits that need a line (see 2.4), `hints` the others. `vision_read` is the number of image pages the reader must look at (see 2.3). `effort` is the document's effort estimate (see 2.5), `null` for a lecture deck.

The reader view `X.txt` is written next to `--out X.json` (the `.json` is replaced by `.txt`), atomically, with the same rules as `scan.json`. `--out` may not end in `.txt`. The reader reads the view in chunks, not the JSON, because long JSON lines are truncated by the Read tool. Its format:

```
source: <file>   pages: <n>   image pages to read: <list or none>   (not sampled: <n>)   lecture deck: <yes (lecture N) | yes (no number) | no>
hits needing a line: <n>   hints: <n>   (write one hit line per [hit …]; [hint …] lines are optional)

=== page 1 ===
<page text exactly as in scan.json>
[hit p1-h1] dates: 2026-11-14 23:59 | triggers: deliverable:Submit | headings: - | <line>

=== page 7 (vision: read this page as an image) ===
<page text, may be empty>
[hint p7-h1] dates: - | triggers: prep:Install | headings: - | <line>

=== page 9 (image, not sampled) ===
<page text, may be empty>
```

- The header's `(not sampled: <n>)` appears only when some image pages are not in `vision_read`.
- Each page is `=== page N ===`, `=== page N (vision: read this page as an image) ===` for an image page in `vision_read`, or `=== page N (image, not sampled) ===` for an image page in `vision_skipped`. Its text follows (always extracted), then its hits, one line each, then a blank line.
- A line starting `[hit …]` is a hit that needs a line (2.4). A line starting `[hint …]` is optional: a trigger-only or heading-only hit, or one whose only date is ambiguous.
- A hit line gives the dates (`ISO`, plus ` HH:MM` when there is a time; an ambiguous date shows as `?(14.07.)`), the triggers as `group:text`, the headings as `word number`, and the hit's line. `-` means none.
- Boilerplate lines stay in the page text.

- `no_text` is true for a PPTX whose slides are all in `low_text_pages`, or a DOCX or message with no non-whitespace text. The pipeline then asks for a PDF export.
- `source_date`: the file name prefix `YYYY-MM-DD` when it is followed by `_`, a space or `-` (and is a real date), for every kind; otherwise, for a message, the first header line in the first 30 lines that starts with `Date:`, `Sent:`, `Gesendet:` or `Datum:` and contains a date the parser in section 2.4 recognises (RFC 2822 dates such as `Mon, 2 Nov 2026 09:14:00 +0100` included); otherwise `null`. Both fields are also stored in `scan.json`.

### 2.1 Pages

- PDF: split on lines `=== page N ===` (the `to_text.sh` format). The number of pages is the number of markers.
- PPTX: split on lines `<!-- Slide number: N -->`. Text before the first marker is dropped.
- Everything else: one page with the whole text.
- Image: one page with empty text.

### 2.2 Boilerplate

Only for documents with 3 or more pages. Two rules, both needing the line to repeat on at least half of the pages (`count * 2 >= pages_total`):
- A line with no date and no trigger is **boilerplate** when its normalised form (strip, collapse whitespace, replace each run of digits with `#`) of at least 3 characters appears on at least half of the pages.
- A line with a date or a trigger is **boilerplate** only when its exact stripped text, after page-number tokens are removed, appears on at least half of the pages (the key must be at least 3 characters). Page-number tokens that are not part of a date are removed first: standalone 1–3 digit integers at the start or end of the line or between separators (`-`, `–`, `|`, `·`); `n/m` and `n / m`; `Page n`, `Seite n`, `p. n`, `S. n`, `Page n of m` and `< n >` (case-insensitive). So `IDSE WS 26/27 - 03.11.2026 - 7` and `… - 8` are the same footer, while `Abgabe: 07.11.2026` and `Abgabe: 14.11.2026` are two deadlines, not boilerplate. A footer with the same date on every page stays boilerplate. Digits inside a date are never removed.

Lines that are only digits, `#`, `/`, `-` and spaces (page numbers, with at least one digit) are always boilerplate, unless they contain an ISO date (`2026-11-20` is never a page number).

Boilerplate lines are kept in the page `text` (quotes may still match them) and are not counted as characters. They are ignored for hits, except the first copy of a boilerplate line with a usable date, which is a hit, so a deadline printed in every page header keeps one hit.

### 2.3 Vision rule

`MIN_CHARS = 40`, a constant in `scan.py`.

- PDF page: `vision: true` when the count of non-whitespace characters on non-boilerplate lines is below `MIN_CHARS`.
- Image: always `vision: true`.
- PPTX slide, DOCX, message: never `vision: true`. These cannot be rendered by the Read tool. A PPTX slide below `MIN_CHARS` is listed in `low_text_pages` and still counts as a text page.
- **Image pages to read** (`vision_read`, a sorted list). Every image page is in `vision_pages`; the reader looks at only `vision_read`. For a lecture deck (`is_lecture_deck`) the cap is 10 pages, for any other document 20. Up to the cap, all image pages are read. Above it, `cap` pages are taken from the sorted `vision_pages` at indices `round(i*(n-1)/(cap-1))` for `i` in `0..cap-1`, so the set spreads over start, middle and end and always includes the first and the last image page. `vision_skipped` lists the other image pages. Text is extracted for every page, sampled or not.

### 2.4 Hits

A **hit** is a non-boilerplate line that contains at least one date, trigger or heading (or the first copy of a boilerplate line with a usable date, see 2.2). One line gives at most one hit. Hit ids are `p<page>-h<n>`, numbered from 1 per page in line order.

`needs_line` is true when the hit has a usable date (a date whose `date` is not null) AND either a trigger, a heading, or at least three words besides the date and time tokens. Only those hits must get a `hit` line from the reader. The others are hints. So a lone footer such as `20.10.25` or `Mon 12.10.` is a hint, while a schedule row such as `12.10.2026 Lecture 1 Introduction to networks` needs a line.

- **Dates** (each normalised to ISO by the script):
  - `2026-11-14` (ISO);
  - `14.11.2026`, `14.11.26`, `14.11.` (day.month., the trailing dot is required when there is no year);
  - `14 Nov`, `14. November 2026`, `14 Nov. 2026`, `14th of November`, `14 of Nov` (English and German month names and abbreviations: Jan/Januar/January, Feb/Februar/February, Mar/März/Maerz/March, Apr/April, Mai/May, Jun/Juni/June, Jul/Juli/July, Aug/August, Sep/Sept/September, Okt/Oct/Oktober/October, Nov/November, Dez/Dec/Dezember/December; `May` and `Mai` only with a capital first letter);
  - ranges give both dates, in order, with the same year logic: `14.-16. November`, `14./15. November`, `26.-30.10.`;
  - slash dates (`14/11/2026`) are not dates: US and EU order are ambiguous;
  - `November 14, 2026`, `Nov 14th`.
  Day and month must form a real calendar date, otherwise there is no match.
  - A date directly preceded by a letter is no match (`v1.12.` is not a date).
  - A year-less `d.m.` date (numeric, not a month name) counts only when its line also has a time, a trigger, a weekday (full English or German names, or Mon/Tue/Wed/Thu/Fri/Sat/Sun or Mo/Di/Mi/Do/Fr/Sa/So with a capital letter), or one of the words am, bis, ab, vom, until, by, on, from, before, vor, due, deadline. A `d.m.` at line start (after spaces or a bullet `•-*`) followed by a space and a letter is a section number (`1.1. Download VirtualBox`), not a date, even with context. Dates with a year and month-name dates are not affected.
  - No date is found on a line that contains four or more dots in a row (`\.{4,}`) or four or more `…` (table-of-contents leaders).
  - A day.month. date (with or without a year) is not matched when the trailing dot is followed by another `.` or a digit, and a dotted date with a year is not matched when it is followed by `.` and a digit (`1.1..`, `Section 1.1.2`, `14.11.2026.5`).
  - With `--semester-start/--semester-end`, a dotted date with a year (2 or 4 digits) is rejected when it lies outside start − 365 days to end + 365 days, so version numbers such as `2.2.61` are not dates. Month-name dates are not checked this way.
  - Two-digit years are `20yy`.
  - **Year inference** for a date without a year: with `--semester-start/--semester-end`, try the years of start and end; keep a year whose date lies between start − 30 days and end + 30 days. Exactly one year fits: use it, `year_inferred: true`. None or two: `date: null`, `ambiguous: true`. Without the range: `date: null`, `ambiguous: true`.
  - **Time** on the same line: `23:59`, `9:00`, `14 Uhr`, `14:00 Uhr`, `2pm`, `2 pm`. Each date gets the first time on the line that starts at or after the end of that date, as `time: "HH:MM"`; when there is none, the line's first time.
- **Triggers:** the regular expressions in `reference/triggers.json`, matched case-insensitively. Each match records its `group` (`prep`, `deliverable`, `acceptance`, `exam`, `admin`) and the matched text.
- **Headings:** `(Lecture|Vorlesung|Lab|Praktikum|Labor|Homework|Hausaufgabe|Übungsblatt|Uebungsblatt|Exercise sheet|Assignment|Project|Projekt)\s*(\d{1,2})`, case-insensitive. Records `word` and `number`.
- **URLs** (`https?://…`) are not hits. They are listed in `urls[]` for resource rollups.

### 2.5 Deck facts

- **Tasks** (`tasks`, an integer): the number of distinct non-boilerplate lines that start with a numbered task, counted after normalisation (digits become `#`, so `1.1. Download` and `1.2. Download` count once). The forms are `1.1.` or `2.3` followed by a space and text; `Task`, `Aufgabe`, `Exercise`, `Question`, `Frage` or `Übung` followed by a number (case-insensitive); `1.` or `1)` followed by an upper-case letter. A line that starts with a date (`14. November …`, `1.1.2026 …`) is not a task. A table-of-contents line (four or more dots or ellipsis characters) is not a task.
- **Effort** (`effort`): `null` unless the file is a document that is not a lecture deck (kind `document` and not `is_lecture_deck`); images, messages and lecture decks have `null`. Exercise or lab slide decks get an effort. Otherwise `days` if `pages_total` ≥ 12 and (`tasks` ≥ 25, or the text contains `project`, `report`, `projekt`, `bericht`, `documentation` or `dokumentation` as a word); else `<1h` if `tasks` ≤ 3 and `pages_total` ≤ 2; else `hours`. `days` is meant to be rare. The constants at the top of `scan.py` are `TASKS_DAYS=25`, `PAGES_DAYS=12`, `TASKS_SHORT=3`, `PAGES_SHORT=2`.

- `is_slide_deck`: a PPTX, or a PDF whose first page is landscape in `pdfinfo` (`Page size: W x H pts` with W > H). False when `pdfinfo` is unavailable.
- `lecture_no`: from the source file name, pattern `(?:^|[^A-Za-z])(?:L|VL|Lecture|Vorlesung)[ _-]?(\d{1,2})(?!\d)` (case-insensitive; `IDSE_L05.pdf` → 5), or else `^[A-Za-z][A-Za-z0-9]*[ _-](\d{1,2})(?:[ _-]|$)` on the file name without extension (`ITESD_04_DesignUML.pdf` → 4, `ITESD_00_DesignUML.pdf` → 0). Otherwise from the first `Lecture|Vorlesung N` heading on page 1 or 2. It is `null` unless the deck is a lecture deck.
- `is_lecture_deck`: `is_slide_deck` AND the file name and the title contain none of these words (whole word, case-insensitive): `lab`, `labor`, `praktikum`, `exercise`, `übung`, `uebung`, `assignment`, `aufgabe`, `tasks`, `homework`, `hausaufgabe`, `tutorial`, `test`, `exam`, `klausur`, `schedule`, `requirements`. A slide deck is a lecture by default; no lecture word or number is needed.
- `title`: the PDF `Title:` from `pdfinfo` if it is not empty (with a leading `Microsoft PowerPoint - `, `Microsoft Word - ` or `PowerPoint Presentation - ` removed, case-insensitive, and a trailing `.pptx`, `.ppt`, `.docx` or `.pdf` removed; if nothing is left, the fallback applies), otherwise the first non-boilerplate line of page 1, cut to 120 characters. `null` for images.

### 2.6 `scan.json`

```json
{
  "version": 1,
  "source": "IDSE_L05.pdf",
  "source_path": "/abs/path/in/IDSE_L05.pdf",
  "converted_path": "/tmp/secretary/<run_id>/IDSE_L05/IDSE_L05.pdf.txt",
  "kind": "document",
  "format": "pdf",
  "pages_total": 32,
  "text_pages": [1, 2, 3],
  "vision_pages": [7, 12],
  "vision_read": [7, 12],
  "vision_skipped": [],
  "low_text_pages": [],
  "is_slide_deck": true,
  "is_lecture_deck": true,
  "lecture_no": 5,
  "title": "IDSE Lecture 5: Normalisation",
  "no_text": false,
  "source_date": null,
  "tasks": 0,
  "effort": null,
  "boilerplate": ["IDSE WS 26/27 – #.#.#"],
  "pages": [
    {"page": 1, "chars": 412, "vision": false, "text": "…full page text…"}
  ],
  "hits": [
    {
      "id": "p4-h1", "page": 4, "line": "Submit your solution by 14.11.2026 23:59 via ILIAS.",
      "dates": [{"text": "14.11.2026", "date": "2026-11-14", "time": "23:59", "year_inferred": false, "ambiguous": false}],
      "triggers": [{"group": "deliverable", "text": "Submit"}],
      "headings": [],
      "needs_line": true
    }
  ],
  "urls": [{"page": 9, "url": "https://example.org/normal-forms"}]
}
```

`text_pages` and `vision_pages` are disjoint and together list every page once.

### 2.7 `batch_inputs.py`

```
python3 scripts/batch_inputs.py <scan.json> [<scan.json> ...]
```

Groups scan files into reader batches (plan section 1). Inputs are taken in the order given. A batch holds at most `MAX_CHARS` = 150000 text characters (the sum of the page texts) and at most `MAX_VISION` = 20 `vision_read` pages. An input over either limit forms its own batch and is never split. Output, per batch, one header line and one indented path line per input:

```
batch 1 effort=low chars=3000 vision=3 inputs=2
  /path/a/scan.json
  /path/b/scan.json
```

`effort` is `high` for a single input over 150000 characters; `low` for at most 40000 characters and at most 5 `vision_read` pages; `medium` otherwise. The pipeline passes it to the reader's Agent call. Exit 0 ok; 2 usage error, or a scan that cannot be read or lacks `pages` or `vision_read`.

## 3. The digest (`digest.txt`, written by the reader)

Plain text, one item per line. Blank lines and lines starting with `#` are ignored. Any other line must match one of these forms. Fields are separated by `|`; spaces around `|` do not matter.

| Line | Form | Rule |
|---|---|---|
| summary | `summary: <one or two sentences>` | Exactly one, on one line. At most 60 words; a longer one is cut to 60 words plus `…` with a warning. Says what the material covers, not what it is ("Normalisation: functional dependencies, 1NF–3NF, BCNF", not "A lecture about databases"). |
| topics | `topics: <t1>; <t2>; <t3>` | Exactly one. 3 to 6 topics for a lecture deck, 1 to 6 otherwise. Another count is a warning; the topics are kept as given. An empty item is an error. |
| page | `page <N> \| blank` or `page <N> \| <what the page shows>` | One for each page in `vision_read` (the image pages the script selected for reading). A page line for another vision page is a warning and is ignored. `blank` means nothing readable (counts as skipped). |
| hit | `hit <id> -> C<n>` or `hit <id> -> ignore: <reason>` | Required for every hit with `needs_line: true` (a usable date). Optional for the other hits (triggers and headings shown as hints); a line for them is accepted. The reason is not empty. |
| hit range | `hit <first-id>..<last-id> -> ignore: <reason>` | Covers every hit from the first to the last in `scan.json` order, across pages (`hit p1-h3..p2-h1 -> ignore: …`). Both ends must be hits and the first must not come after the last. A hit covered by a range must not appear on another hit line. Ranges are only for ignoring. |
| candidate | `C<n> \| <type> \| p.<a>[-<b>] \| due <spec> \| "<quote>" \| title: <title> \| about: <about> \| work: <work>` | See below. |
| fact | `fact <field> \| <value> \| p.<a> \| "<quote>"` | Only in intro mode. See below. |

**Tolerance.** The reader copies typography, so these forms are accepted: any whitespace around `|`; an en dash or em dash in a page range (`p.4–5`); `→` or `–>` for `->`; `ignore:reason` without a space; keywords, types and work values in any case (`DELIVERABLE` is `deliverable`, `P4-H1` is `p4-h1`, `GROUP` is `group`); curly quote marks (`“…”`) around a quote. A candidate line that starts `C<n> |` but breaks a rule gets an error that names the field (for example `error: 12: C3: page field "p4" must look like p.4 or p.4-5`).

**Candidate fields.** The line is `C<n> | <type> | p.<a>[-<b>] | due <spec> | "<quote>" | title: <title> | about: <about> | work: <work>`.

- `C<n>`: ids unique in the digest, numbered from `C1`.
- `<type>`: one of `deliverable`, `exam`, `admin`, `acceptance`, `lab-prep`, `lecture-prep`, `review`, `resource`. Never `lecture-review` (the planner adds those by rule).
- `p.<a>` or `p.<a>-<b>`: the page or page range the item comes from, inside `1..pages_total`.
- `due <spec>`, one of:
  - `due p4-h1`: the first date of that hit; `due p4-h1.2`: its second date. The hit must be on a cited page and must have that date. The script fills in the ISO date; the reader never types a date.
  - `due seen: <date text as printed>`: a date printed on a vision page, for example `due seen: 14.11.2026 23:59`. Allowed only when every cited page is a vision page. The text is parsed with `scan.py`'s date parser, with the semester range when `digest_check.py` was given one. No date, more than one date, or an ambiguous date (no year and no semester range) is an error. The stored date has `"seen": true`.
  - `due relative: <text>`: for example `relative: before the next lab session`. The planner resolves it from the schedule.
  - `due none`.
- `"<quote>"`: the source sentence, copied verbatim, at least 8 characters. The quote is everything between the first `"` after the `due` field and the last `"` that is followed by ` | title:`, so the quote may contain `|` and `"`. It must appear in the text of the cited pages (whitespace, case, quote marks and dashes are ignored). If any cited page is a vision page, the quote is not checked.
- `title: <title>`: the task title, at most 60 characters (a longer one is cut to 60 characters plus `…` with a warning). It starts with one of the verbs `Do`, `Submit`, `Attend`, `Prepare`, `Revise`, `Register`, `Take`, `Read`, followed by a space, then `<Thing>: <short topic>`, for example `Do Lab 1.2: Docker containers`. The verb is checked; another start is an error.
- `about: <about>`: one sentence on what the task is about, plus any prep the student must fold in (`Containerise the case-study services; needs Docker installed`). Required. At most 160 characters (longer is cut to 160 plus `…` with a warning).
- `work: <work>`: who does the work. One of `group`, `individual`, `split`, `unknown`. `split` means everyone does the work alone and the group uploads one deliverable; `unknown` adds no label. Another value is an error.

The old `action:` form is an error that names the new form.

**Accountability.** A candidate with a usable date must be tied to a hit line (`hit <id> -> C<n>`), so the script can check the date. Trigger-only and heading-only hits need no line. A fact is checked the same way as a quote.

**Fact fields** (intro mode): `full_name`, `professor`, `contact`, `platform`, `assessment`, `admission`, `attendance`, `deliverable_rule`, `acceptance_procedure`, `terminology`, `tools`, `group_work`, `submission`, `exam_format`, `exam_registration`, `late_policy`, `team`. A field may appear more than once (two professors). The value may contain `|`. The quote rule is the same as for candidates.

Example:

```
summary: Normalisation of relational schemas: functional dependencies, 1NF–3NF and BCNF decomposition.
topics: functional dependencies; normal forms; BCNF; lossless decomposition
page 7 | figure: ER diagram of the library schema, no obligations
page 12 | blank
hit p4-h1 -> C1
hit p4-h2 -> C2
hit p9-h1 -> ignore: example date inside an exercise text
C1 | deliverable | p.4 | due p4-h1 | "Submit your solution by 14.11.2026 23:59 via ILIAS." | title: Submit Lab 1: solutions | about: Upload the solved tasks 1–3 as one PDF | work: individual
C2 | lab-prep | p.4 | due relative: before the lab session | "Make sure you have installed PostgreSQL 16 before working on the tasks." | title: Prepare Lab 4: PostgreSQL | about: Install PostgreSQL 16 before the lab | work: unknown
```

## 4. `digest_check.py`

```
python3 scripts/digest_check.py <scan.json> <digest.txt> --out <digest.json> [--mode normal|intro] \
        [--semester-start YYYY-MM-DD --semester-end YYYY-MM-DD]
```

`--semester-start` and `--semester-end` come as a pair. They give the year range for dates without a year, both in hits and in `due seen:`. Exit codes: 0 valid (digest.json written; warnings allowed), 1 the digest has errors (one `error: …` line each on stdout, nothing written), 2 usage error or unreadable scan or digest.

**What the script reads from `scan.json`.** `vision_read` (the image pages to read; defaults to `vision_pages`), `vision_skipped` (image pages not selected; each counts as skipped), `effort` (`<1h`, `hours`, `days` or null, for the whole document), and each hit's `needs_line` (default true).

It reports every error it finds, not only the first. Each error names the line number when it has one, and a candidate error names its id:

- a line that matches no form; a second `summary` or `topics`; a missing `summary` or `topics`; an empty summary or topics item;
- a hit with `needs_line: true` and no hit line; an unknown hit id, or a hit id given twice (including by an overlapping range); a range with an unknown end or a reversed range; a range pointing to a candidate;
- a `vision_read` page with no `page` line, a `page` line for a page that is not a vision page, or a page given twice;
- a `hit` line pointing to a candidate that does not exist; a duplicate candidate id; an unknown type, or `lecture-review`; a page outside the document;
- a field of a candidate line that breaks its form, named in the message (page, type, due, quote, title, about, work); the old `action:` form;
- a `title:` that does not start with one of the verbs, or has no space after the verb;
- a `work:` value outside `group`, `individual`, `split`, `unknown`;
- a `due` hit that is not on a cited page, has no date at that index, or whose date is `null` (ambiguous; use `due relative:`, `due seen:` or `due none` instead); a `due seen:` on a text page or without exactly one unambiguous date;
- a quote shorter than 8 characters or not found on the cited pages;
- an empty `about`;
- a `fact` line in normal mode, or an unknown fact field.

Warnings (printed as `warning: …`, exit still 0):

- a summary over 60 words (kept as its first 60 words plus `…`);
- a title over 60 characters (kept as its first 60 characters plus `…`);
- an about over 160 characters (kept as its first 160 characters plus `…`);
- a topics count outside the allowed range (kept as given);
- a `page` line for a vision page that is not in `vision_read` (ignored).

**Pages.** `pages_read` = text pages + `vision_read` pages not marked `blank`. `pages_skipped` = `vision_read` pages marked `blank` + every page in `vision_skipped`. `skipped_reason` lists the blank pages (`p.12 blank, p.14 blank`), then `images not sampled: <n> of <m>` when any page is in `vision_skipped` (`<m>` is all vision pages), joined with `; `.

**Quote matching.** The quote is checked against the cited pages in two passes. The first uses the page text as it is. The second drops the boilerplate lines first: a line whose normalised form (as `scan.py` normalises it) is in `scan.json`'s `boilerplate`. A sentence split by a footer or header therefore matches. Within each pass the comparison ignores case, whitespace, quote marks and dashes, and falls back to comparing with all whitespace removed and soft hyphens (a hyphen at a line end) joined, because `pdftotext -layout` puts column gaps into the lines.

### 4.1 `digest.json`

```json
{
  "version": 1,
  "source": "IDSE_L05.pdf",
  "kind": "document",
  "format": "pdf",
  "pages_total": 32,
  "pages_read": 31,
  "pages_skipped": 1,
  "skipped_reason": "p.12 blank; images not sampled: 3 of 10",
  "vision_read": [7, 12],
  "effort": "hours",
  "summary": "Normalisation of relational schemas: …",
  "topics": ["functional dependencies", "normal forms", "BCNF", "lossless decomposition"],
  "is_slide_deck": true,
  "is_lecture_deck": true,
  "lecture_no": 5,
  "title": "IDSE Lecture 5: Normalisation",
  "vision_notes": [{"page": 7, "text": "figure: ER diagram of the library schema, no obligations"}],
  "candidates": [
    {
      "id": "C1", "type": "deliverable", "pages": [4, 4], "source": "IDSE_L05.pdf p.4",
      "due": {"date": "2026-11-14", "time": "23:59", "year_inferred": false, "seen": false},
      "quote": "Submit your solution by 14.11.2026 23:59 via ILIAS.",
      "title": "Submit Lab 1: solutions",
      "about": "Upload the solved tasks 1–3 as one PDF",
      "work": "individual",
      "effort": null,
      "hits": ["p4-h1"]
    },
    {
      "id": "C2", "type": "lab-prep", "pages": [4, 4], "source": "IDSE_L05.pdf p.4",
      "due": {"relative": "before the lab session"},
      "quote": "…", "title": "Prepare Lab 4: PostgreSQL", "about": "…", "work": "unknown",
      "effort": null, "hits": ["p4-h2"]
    }
  ],
  "ignored": [{"hit": "p9-h1", "reason": "example date inside an exercise text"}],
  "facts": [],
  "urls": []
}
```

- `source` is `<file> p.<a>` or `<file> p.<a>-<b>`.
- `due` is `null` for `due none`. A date has `date`, `time` (or `null`), `year_inferred` and `seen` (`true` only for `due seen:`).
- `effort` is the document's effort (`<1h`, `hours`, `days`, or null) at the top level. A candidate has `effort` only when its type is `deliverable` and its title starts with `Do `; that effort is computed from the candidate's own cited pages (`pages`, with the rules of 2.5), so it can differ from the document's, and it is `null` when the document's effort is `null`.
- `work` is the candidate's work value. `title` and `about` are the cut texts. The old `action` field is gone.
- `vision_read` lists the image pages that were read.
- `facts` (intro mode): `{"field", "value", "pages": [a, a], "quote"}`.

## 5. Retry rule (pipeline)

Inputs are read in batches (`batch_inputs.py`). One reader runs per batch, with the Agent `effort` the script printed for it. Each input still gets its own digest.

If `digest_check.py` exits 1 for an input, the orchestrator spawns one reader again for the failed inputs only, in one batch: the same header lines, one block per failed input, each with its `Errors:` and the error lines. It then checks those inputs again. If the second check also fails for an input, the input becomes a question in the plan ("could not read <file> reliably"), its items are not created, and the run continues with the other inputs. Its input entry has `pages_read: 0`, `pages_skipped: pages_total` and `skipped_reason: "digest failed the check twice"`, and no `digest` field. `pages_total` comes from the scan summary line.
