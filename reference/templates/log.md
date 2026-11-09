<!-- Run log template (pipeline phase 8). Replace every <...>. mode is onboard, process or intro.
     Write "none" for an empty section; keep all sections. The log keeps the full lists: the plan shows one line per item.
     Global scope: the full log goes to Courses/out/, semester copies to <semester>/out/ with only their own rows,
     and every copy keeps the same run_id.
     The date and time in the heading are the start of the run_id (YYYY-MM-DDTHHMM), written as YYYY-MM-DD HH:MM. -->

# <YYYY-MM-DD HH:MM> — <mode> run (run_id: <run_id>)

Scope: <semester-id or global>
Unit(s): <CODE>[, <CODE>]  <!-- a unit is a leaf course or a module, e.g. IDSE or CPC -->

## Inputs

| Input | Kind | Source date | Pages read | Summary |
|-------|------|-------------|------------|---------|
| <file> | <document / message / image> | <YYYY-MM-DD or null> | <pages_read>/<pages_total> (skipped: <pages_skipped>; reason: <skipped_reason>, or none) | <digest summary, one sentence, or "none" when the digest failed the check twice> |

<!-- Every input that is not a PDF, PPTX or DOCX (any message, text or image) has pages_total = 1 and pages_read = 1. pages_read + pages_skipped = pages_total; skipped_reason is required when pages_skipped is above 0. The Summary is the summary line of the input's digest. -->

## Todoist changes

| Action  | Key         | Task                  | Due            | Labels | Source        | Status |
|---------|-------------|-----------------------|----------------|--------|---------------|--------|
| <create / update / skip / reprioritize> | <KEY> | <task title> | <value> | <labels> | <file p.N> | <done / failed / skipped> |

## Past, not created

<!-- One row per item whose due date is before the run date. Nothing else goes here. Write "none" when there are none. -->

| Source | Title | Type | Due | Key |
|--------|-------|------|-----|-----|
| <file p.N> | <item title> | <type> | <YYYY-MM-DD> | <KEY> |

## Filtered out at this detail level

<!-- One row per dropped item. Nothing else goes here. Write "none" when nothing was dropped. -->

| Source | Title | Type | Reason |
|--------|-------|------|--------|
| <file p.N> | <item title> | <type> | detail level <level> excludes <type> |

## Files

<!-- One item per file op, separated by " · ". Status in brackets: [done], [pending: filing.mode off], [failed: error text]. Messages and screenshots go to misc/random_notes. -->
<file> → <dest folder> [<status>] · <file> → <dest folder> [<status>]

## Unfiled

- <file>: <reason>

## Failures

- <op key or file name>: <error text>

## Open questions

- <question> → <answer, or "open">

## Notes

<!-- Write "none" unless one of these applies: "routing_overrides ignored (v0.1)"; the run was discarded; a title-only key match was used; a PREP, REV or ACC key used a schedule event without session_no (list the event ids); N tasks with a stale priority have no key line and were not changed (count); a reader's digest failed the check twice (name the input and the error lines); README fields that are still unknown (unit and field). -->
<notes>

<!-- Appended only after phase 9 ran (files moved). -->
## Files result

<the last line move_files.py printed: moved=N random_notes=N failed=N blocked=N>
