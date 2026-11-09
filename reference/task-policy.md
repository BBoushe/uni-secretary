# Task policy

Read this file in pipeline phase 2 (types, granularity, keys, dates), phase 3 (Todoist content, priority) and phase 5 (priority values). Section numbers are referenced from `pipeline.md`.

**Principle: Todoist is the single place.** Every key date, deadline and obligation found in any source becomes a ticket. A README or a log is never the only place a deadline lives. The logs and course READMEs record and explain; the tasks carry the work.

**Guiding rule: the student's time.** Every ticket costs seconds to read: one short line in the plan, and details only when asked. A ticket is one thing the student does, or one fixed appointment.

A **unit** is a leaf course or a module. A unit owns its folder, Todoist section, README, `code` and detail level. Everything below applies per unit.

## 1. Detail levels

Every extracted item has one task type (section 2). A detail level is the set of types that become tasks.

| Task type      | minimal | balanced | all                               |
|----------------|:-------:|:--------:|:---------------------------------:|
| `deliverable`  | yes     | yes      | yes                               |
| `exam`         | yes     | yes      | yes                               |
| `admin`        | yes     | yes      | yes                               |
| `acceptance`   | yes     | yes      | yes                               |
| `lab-prep`     | no      | yes      | yes                               |
| `lecture-prep` | no      | yes      | yes                               |
| `lecture-review` | no    | yes      | yes                               |
| `review`       | no      | no       | yes                               |
| `resource`     | no      | no       | yes, as weekly rollup (section 4) |

**Effective level for a unit:**

1. A leaf course: its `detail_level`. If that is `inherit` (or missing), use `default_detail_level` from `<C>/secretary.yaml`.
2. A module: its `detail_level`. If that is `inherit`, use its container's `detail_level` when the container sets one (not `inherit`). If that is also `inherit` or missing, use `default_detail_level`.
3. The first value that is not `inherit` wins.

**Filtering rules:**

- Items whose type is not in the effective set are dropped. They do not become ops. Each dropped item is recorded in `filtered[]` with its `source`, `title`, `type` and `reason` (`detail level <level> excludes <type>`). The plan lists them on one line, and the log has the full table.
- Filtering never changes an existing task. A level change or a filter never updates, completes or deletes a task that already exists in Todoist.
- A type that is dropped in one run and reappears later is handled normally.

**`admin` and `acceptance` are always kept.** They are in every level by design. A missed registration window (exam or group sign-up) or a missed acceptance session costs more than a missed homework. Do not offer the user a way to drop them.

**Per-unit overrides** are set per unit (`detail_level`), for example `minimal` globally but `balanced` for DS1, or `balanced` for one module only.

## 2. Task types and granularity

| Type             | What it is | Examples | Key TYPE |
|------------------|------------|----------|----------|
| `deliverable`    | Something the student does and hands in, or presents | Lab, homework sheet, project milestone (the `Do` ticket); the upload deadline (the `Submit` ticket) | `HW`, `LAB`, `PROJ`, `PRES` (`Do`); `SUB` (`Submit`) |
| `exam`           | An assessed event | Exam, midterm, quiz, resit date | `EXAM` |
| `admin`          | A registration, sign-up or formal requirement | Exam registration, group sign-up, attendance requirement | `ADMIN` |
| `acceptance`     | A session where work is checked: acceptance session, oral check, Abnahme, Testat | "Lab 0 is accepted in the acceptance session on 12.11." | `ACC` |
| `lab-prep`       | Preparation before a lab session | "Install X before lab 4", pre-read for a lab | `PREP` |
| `lecture-prep`   | Preparation before a lecture session | "Read ch. 3 before next session" | `PREP` |
| `lecture-review` | Revise a lecture after it was given | "Revise lecture 5" (one per lecture deck) | `REV` |
| `review`         | Revision for an exam | "Revise for the final exam" | `REV` |
| `resource`       | A link or book chapter mentioned in passing | A URL on a slide, "see chapter 4 for reference" | `RES` |

**Triggers.** `reference/triggers.json` is the list of trigger phrases, by group (`prep`, `deliverable`, `acceptance`, `exam`, `admin`), in English and German. `scripts/scan.py` flags every line that matches one (a hit), and the reader decides relevance: a trigger is a hint, not an order. Add new phrases to `triggers.json`, not to this file.

**Granularity (what becomes a ticket):**

- **One `Do` ticket per assignment**: a lab, a homework sheet, a project milestone.
- **Setup or preparation with no date of its own** folds into that ticket's description line ("needs Docker installed"). It is not a ticket of its own.
- **Anything with its own date or a fixed appointment gets its own ticket:**
  - `Submit`: the upload deadline, kept separate so the student can still revise the work before it;
  - `Attend`: an acceptance session or oral check;
  - `Register`: a registration or sign-up window;
  - `Take`: an exam.
- A preparation with its own date (install before lab 4, a pre-read) is `Prepare`, type `lab-prep` or `lecture-prep`.

**Verbs.** A title starts with one of these, and nothing else:

| Verb | Use | Type |
|------|-----|------|
| `Do` | an assignment the student works on (lab, homework, project milestone) | `deliverable` |
| `Submit` | the upload deadline of an assignment | `deliverable` |
| `Attend` | an acceptance session or oral check | `acceptance` |
| `Prepare` | installing, reading or bringing something before a session | `lab-prep`, `lecture-prep` |
| `Revise` | revision for an exam, or a lecture review | `review`, `lecture-review` |
| `Register` | a registration or sign-up window | `admin` |
| `Take` | an exam | `exam` |
| `Read` | a reading to do before a session | `lecture-prep` (or `resource`, with no work) |

Title = `<Verb> <Thing>: <short topic>`, at most 60 characters. Example: `Do Lab 1.2: Docker containers`. `digest_check.py` rejects a title with another verb.

**Work.** Each candidate says who does the work: `individual`, `group`, `split` or `unknown`. `split` means everyone does the work alone and the group uploads one deliverable. Then `Do` is labelled `individual` and `Submit` is labelled `group`. `unknown` adds no label. The README's `Group work` field tells the reader which case applies.

**Obligation sentences.** Every sentence that contains a trigger is a hint for the reader. It becomes a ticket only when it is one of the granularity cases above.

**Classification rules:**

- A deadline the student must meet by handing in: `deliverable` (`Submit`). Signing up: `admin` (`Register`).
- A check of work, in a session or orally (acceptance, Abnahme, Testat): `acceptance` (`Attend`), in every level.
- Something to install, read, bring or prepare before a session: `lab-prep` or `lecture-prep` (`Prepare`).
- Revision for an exam: `review` (`Revise`), `all` only.
- A mention of a resource without asking for work: `resource`.
- A homework sheet with no due date yet is still a `Do`, created without a due date and with `needs-check`.
- If two types fit, pick the one with the stronger obligation (`deliverable` over `resource`). If it is still unclear, pick the nearest type and add `needs-check`.

**Deck date (defined once; section 3 uses this definition).** The `date` of the matched lecture event of the deck, the schedule event the deck belongs to. If no event matches, the deck's `source_date`.

**Lecture reviews (one per lecture deck).** Every lecture deck yields exactly one `lecture-review` item at the `balanced` and `all` levels:

- A deck is a lecture deck when its digest says `is_lecture_deck: true` (copied from `scan.json`; deterministic: a slide deck with a lecture number, `reading.md` section 2.5). Exam revision is never a lecture review.
- **The match, in order.** Pipeline phase 2, step 3 gives the commands. Never work these dates out by hand.
  1. **Match.** `schedule_lookup.py match` with the unit's schedule ids, the source date and the digest's `lecture_no`. It picks the unit's session or lecture event whose `session_no` equals `lecture_no`; without one, the event nearest to the source date within 6 days. It prints the matched `date`, `session_no` (or `-`) and `session_code`.
  2. **Deck date.** The matched event's `date`. If nothing matches, the deck date is the source date and the item gets `needs-check`. If the source date is null, the deck date is asked in one batched question, and there is no match step.
  3. **Due.** `schedule_lookup.py review-due --schedule <schedule path> --ids <ids> --after <deck date> --today <today>`. It prints `due=<date> reason=next-lecture|catchup|exam:…|exam_period:…`. The script decides between the next lecture and catch-up (catch-up is today plus 14 days, or the day before an exam or exam period that starts within those 14 days, and all catch-up reviews of a run share that date). Copy `due`; never choose it yourself. `none` means no due date, and the item gets `needs-check`.
- Title: `Revise lecture <N>: <first topic>`, where `N` is the matched `session_no`, else the digest's `lecture_no`. The first topic is the first entry of the digest's `topics`.
- About: the digest's `summary`.
- Key: `{CODE}-REV-<session code>`, where the session code is the matched `session_code` (section 3). With no `session_no`, the key ID is the deck date.
- `needs-check` for lecture reviews: no match, or no next lecture. The schedule's `confidence` and `time_basis` do not apply to lecture reviews.
- `minimal`: no lecture reviews. `balanced`: one per deck. `all`: one per deck, plus the exam-revision tickets (`review`).

## 3. Task keys

**Grammar:** `{CODE}-{TYPE}-{ID}`

| Part   | Rule | Examples |
|--------|------|----------|
| `CODE` | The **unit code**: the leaf course's `code`, or the module's `code` for a module. Exactly as written in the config | `IDSE`, `AWE`, `DS1`, `RDPM`, `SaTS1`, `CPC`, `EP` |
| `TYPE` | Upper-case TYPE from the table in section 2 | `HW`, `LAB`, `PROJ`, `PRES`, `SUB`, `EXAM`, `ADMIN`, `ACC`, `PREP`, `REV`, `RES` |
| `ID`   | See below | `03`, `LAB04`, `L06`, `final`, `exam-registration`, `W05`, `01-2` |

**ID rules:**

- **Numbered assignments** (`HW`, `LAB`, `PROJ`, `PRES` with a number): the course's own number, zero-padded to two digits. "Homework 3", "Übungsblatt 3" and "Aufgabe 3" give `03`. "Lab 12" gives `12`.
- **Dotted numbers**: a dot becomes a hyphen. "Lab 1.2" gives `01-2`, so the key is `DS1-LAB-01-2`.
- **Submit tickets** (`SUB`): the assignment's TYPE and ID, with no hyphen between them: `DS1-SUB-LAB01-2` for Lab 1.2, `IDSE-SUB-HW03` for Homework 3. One assignment therefore has two keys when it has a deadline: the `Do` key (`DS1-LAB-01-2`) and the `Submit` key (`DS1-SUB-LAB01-2`).
- **Acceptance** (`ACC`): the number of the assignment it checks, zero-padded, so the acceptance of Lab 0 is `IDSE-ACC-00`. Unnumbered: a slug.
- **Session-based** (`PREP`, lecture `REV`): the session code comes from the schedule event that the task refers to.
  - If the event has `session_no`: prefix by component, then the number zero-padded to two digits. `session` or `lecture` gives `L` (`L06`); `exercise` gives `EX` (`EX03`); `lab` or `free_lab` gives `LAB` (`LAB04`). Example: `IDSE-PREP-LAB04`.
  - If the event has no `session_no` (the current schedule files have none), do not invent a number. Use the deck date as defined in section 2 (for a matched event, its `date`, `YYYY-MM-DD`): `IDSE-PREP-2026-11-04`. The task title names the date, the task gets `needs-check`, and the event `id` is listed in the run log.
- **Exam review** (`review`, `REV`): the exam's slug, lower case, for example `IDSE-REV-final`. Session codes are upper case and exam slugs are lower case, so the two never collide.
- **Unnumbered items** (`EXAM`, `ADMIN`, unnumbered `PROJ`): a kebab-case slug of at most four words, lower case. Examples: `final`, `midterm`, `exam-registration`, `project-proposal`.
- **Resource rollup** (`RES`): `W` plus the two-digit semester week (section 4). Example: `IDSE-RES-W05`.
- **Resource item** (sub-task of the rollup): `{CODE}-RES-W{nn}-{slug}`. Example: `IDSE-RES-W05-normalization-video`.

**Rules:**

- The key names the **assignment as the unit names it**, never the source file. "Homework 3" on a slide, in an ILIAS post and in an email is `IDSE-HW-03` in all three.
- One key identifies one ticket. Two sources that describe the same ticket must produce the same key, and in-batch dedup merges them (pipeline phase 2 **In-batch dedup**).
- Do not guess a number. If two sources number the same item differently, or a number is missing, use a slug and add `needs-check`, or ask the user.
- One schedule event is one key, even when it has group options (`group_options`). No group letter goes into a key.
- Keys are case-sensitive in the grammar. The code keeps its config spelling; the TYPE is upper case; slugs are lower case.
- Course-wide items (a container's item that applies to all its modules) use the container's code and, if it has one, its section. If the container has no section, ask.

**Examples:** `IDSE-HW-03`, `IDSE-LAB-04`, `IDSE-LAB-00`, `IDSE-ACC-00`, `AWE-HW-02`, `DS1-LAB-01-2`, `DS1-SUB-LAB01-2`, `DS1-PROJ-final`, `RDPM-ADMIN-exam-registration`, `SaTS1-EXAM-midterm`, `CPC-HW-02`, `EP-LAB-01`, `IDSE-PREP-L06`, `IDSE-REV-L05`, `IDSE-REV-final`, `IDSE-RES-W05`.

## 4. Todoist format

**Structure.** Tasks go into the Todoist section of their unit (`todoist_section`) in the semester's project. A course-wide task goes into the container's section. Setup creates the project and the sections.

**Title.** `<Verb> <Thing>: <short topic>`, at most 60 characters, in `output_language`, without the key and without the unit code (the section gives the unit). The verb is one of the list in section 2. Examples: `Do Lab 4: ER modelling`, `Submit Lab 4`, `Attend Lab 0 acceptance`, `Take Midterm`, `Register Exam registration`, `Revise lecture 5: Normalisation`.

**Due and dates for `Do` and `Submit`.**

- `Submit` is due on the stated deadline. `YYYY-MM-DD`, plus `T HH:MM` (for example `2026-11-14T23:59`) when the source states a time.
- `Do` is due two days before its `Submit`: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py offset --date <Submit date> --days -2 --today <today>`. The script never goes below today while the Submit date is ahead, so a `Do` whose Submit is still ahead is never overdue. A Submit date that is already past gives a past `Do`, which the past filter catches. Never subtract days or compare dates by hand.
- With no Submit date, `Do` takes the next lab session: `schedule_lookup.py next --components lab,free_lab --after <today>`, and copies its `due`. It is always today, never the source date, so a backlog `Do` is not filed as past. If there is no lab session, `Do` has no due date and gets `needs-check`.
- A `Submit` ticket only exists when a deadline is stated. The reader writes that deadline as the `due` of the `Do` candidate, and the planner makes the `Submit` ticket from it, or from a separate `Submit` candidate with the same assignment number.
- Leave the due date out entirely when there is no date.

**Past items.** After keys are assigned, every ticket with a due date is checked with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py past-due --today <today> --file <tsv>`. A ticket whose due date is before today is not created. It goes to the run file `past[]` (source, title, type, due, key) and appears as one plan line. This applies in every mode and replaces the done, still-open and missed question. A `Do` whose `Submit` is still ahead is not past (its date is raised, above).

**Priority.** Every task has one (section 5). The value comes from the script, never from the model.

**Effort.** Only `Do` deliverables carry an effort label, from the digest's `effort` (set by `scan.py`; the thresholds are listed under "Before release" in the README): `effort:<1h`, `effort:hours` or `effort:days`. A null effort gives no label. The reader never writes effort.

**Labels.**

- The type name: `deliverable`, `exam`, `admin`, `acceptance`, `lab-prep`, `lecture-prep`, `lecture-review`, `review` (the rollup task uses `resource`).
- `effort:<1h`, `effort:hours` or `effort:days`, on `Do` deliverables only, and only when the effort is not null.
- `group` or `individual`, from the work of the candidate. On `split`: `Do` is `individual` and `Submit` is `group`. `unknown` adds no label. The README's `Group work` value overrides the candidate's work when it is known: its first word is printed by `readme_check.py` as `work: <group|individual|split|unknown>`.
- `needs-check` whenever any value (due date, time, key, type, unit) was inferred and not stated.

**Description layout (exact).** `scripts/render_description.py` produces it from the op's fields. Never type it by hand.

```
<about>
📄 <source> · 🕐 <due>[ · <channel>]

key: <key>
source: <source>
---
<created_on>: created (source: <source>)
```

- Line 1 is the op's `about`: one sentence on what the task is about, with any folded preparation. The reader writes it. Lecture reviews use the digest `summary`. The rollup uses its fixed text (below).
- Line 2 is the file line: `📄` then the source (`file p.x–y`), then `🕐` and the due date, then the channel when the material names one (ILIAS, Moodle, email). Parts without a value are left out. `due` is shown as `YYYY-MM-DD` or `YYYY-MM-DD HH:MM` (with a space).
- The `key: <KEY>` line may be anywhere in the description. Lookup matches a line equal to `key: <KEY>`. It is not required on line 1.
- `source:` is the op's source. Several sources are separated by `; `.
- `<created_on>` is the **source date** of the input (ISO), not the run date. When the source has no date it is `undated`, which is a normal value.
- Then one provenance line per change, oldest first. Format: `<date>: <what changed> (source: <where>)`. Created tasks start with the `created` line above.
- Updates append one provenance line and keep everything else, line 1 included. Never edit or delete existing lines.
- A sub-task (see Rollup below) has only the `key:` and `source:` lines.

Example for a hand-in:

```
Solve tasks 1–3 on p.4–5 and upload the PDF to ILIAS.
📄 IDSE_L05.pdf p.4 · 🕐 2026-11-14 23:59 · ILIAS

key: IDSE-HW-03
source: IDSE_L05.pdf p.4
---
2026-10-20: created (source: IDSE_L05.pdf p.4)
```

**Fixed texts.** Two kinds of ticket get their `about` from a fixed rule, so the reader does not write it:

- Rollup task: `Go through this week's resources.`
- Derived Submit (a `Submit` ticket made from a `Do` candidate, with no `about` of its own): `Upload <assignment>`, then the README's `Submission` value (`: <value>`) and `Late policy` value (`; late: <value>`), each only when set and not `unknown` or `none`, cut to 160 characters. `render_description.py` builds it from the unit README (`--readme`).

Every other `about` comes from the reader (`agents/reader.md`) or, for lecture reviews, from the digest summary.

**Update-keeps-info.** An update never changes the title (`content`). New facts go into the provenance line. A due date changes only when the source says the same deadline moved (for example "moved", "postponed", "extended", "verschoben", "neuer Termin"). Any other date, such as an acceptance date next to a hand-in, is a separate ticket with its own key.

**Rollup task.** One per unit and semester week, created in `all` mode.

- Title: `📚 <CODE> resources wk <N>` (N without padding, as in `📚 IDSE resources wk 5`).
- Key: `<CODE>-RES-W<nn>`. Label: `resource`. Section: the unit's section.
- About: `Go through this week's resources.` (fixed).
- Due: the `sunday` that `dates.py week` prints (pipeline phase 2 **Resources**). It keeps the rollup visible in the daily view.
- Description: the same layout as above, with all contributing sources on the `source:` line.

**Sub-tasks (checklist).** Each resource is one Todoist sub-task of the rollup (`parent_key` in the run file). The applier creates the rollup first and then its sub-tasks under its `todoist_id`.

- Title: the resource name, plus the URL when it is a link.
- Key: `<CODE>-RES-W<nn>-<slug>`. Label: `resource`.
- Description: the `key:` line and the `source:` line only, with no about line and no `---` block. This is the one exception to the layout above; `render_description.py` writes it.
- A later run adds new resources as new sub-tasks and leaves existing ones untouched (matched by key).
- A completed sub-task stays completed. The pipeline never reopens it.

**Semester week** (rollup keys and titles). `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/dates.py week --start <semester start> --date <D>` prints `week=<N> sunday=<YYYY-MM-DD>`. `D` is the `date` of the schedule event that the material belongs to, or the source date if no event applies. `start` is the semester `start` in the global config. Never compute the week by hand.

## 5. Priority

Priority is a Todoist field, `p1` (highest) to `p4`. The rule uses calendar days from today to the due date. The due time is ignored.

| Due date | Priority |
|----------|----------|
| Overdue, or 10 days or less from today | `p1` |
| 11 to 14 days | `p2` |
| 15 to 30 days | `p3` |
| More than 30 days | `p4` |
| No due date | `p4` |

**The script is the only source of truth.** Never compute a priority by hand. Call `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/priority.py --today <YYYY-MM-DD> --due <YYYY-MM-DD>`, which prints `pN`. For a task without a due date, call it without `--due`; it prints `p4`. The run date is today's date. For tasks already in Todoist, pipeline phase 3 writes a tab-separated file and calls the same script with `--today <date> --file <tsv>`, which prints only the rows whose priority is wrong.

## 6. Detail-level and unit notes

- Detail levels: section 1. Per-unit overrides: the `detail_level` field of the leaf course or module in `<semester>/secretary.yaml`.
- `resource` items exist only in `all`. In `balanced` and `minimal` they are dropped, not rolled up.
- The rollup is a single task per unit and week. More than one resource in a week means more sub-tasks, not more tasks.
- Course-wide documents of a container (no module) have no folder to land in, so they go to the semester's `misc/random_notes/` if they are messages, and stay unfiled otherwise.
