#!/usr/bin/env python3
"""Check the reader's digest.txt against scan.json and write digest.json.

Usage:
    python3 scripts/digest_check.py <scan.json> <digest.txt> --out <digest.json>
        [--mode normal|intro] [--semester-start YYYY-MM-DD --semester-end YYYY-MM-DD]

The digest format is reference/reading.md section 3. The checks are section 4,
and the digest.json shape is section 4.1. Stdlib only, plus the date and text
helpers of scripts/scan.py (find_dates, normalise, is_task_line, estimate_effort).
A Do candidate's effort is computed from its cited pages (section 4.1).

Accountability. Only hits with needs_line true (a usable date) must have a hit
line; other hit lines are optional. Only the vision pages in vision_read need a
page line. A page line for another vision page is a warning, and so is a title
over 60 characters or an about over 160 characters (both cut, with "…"), and a
topics count outside the allowed range (kept as given). Summary over 60 words is
cut with a warning too. Structural problems are errors.

Tolerant forms, because the reader copies typography: en and em dashes in page
ranges, curly quote marks around a quote, any whitespace around "|", "→" or "–>"
for "->", "ignore:reason" without a space, and keywords and types in any case.

The candidate line is
    C<n> | <type> | p.<a>[-<b>] | due <spec> | "<quote>" | title: <title> | about: <about> | work: <work>
The quote runs from the first quote mark after the due field to the last quote
mark followed by "| title:", so it may contain "|" and quote marks. The title
starts with one of the verbs Do, Submit, Attend, Prepare, Revise, Register, Take,
Read. The work is group, individual, split or unknown. The old "action:" form is
an error.

Quotes are matched against the cited pages in two passes: the text as it is,
then the text without boilerplate lines (scan.json "boilerplate", normalised as
scan.py does), so a sentence split by a footer or header still matches. Each
pass compares case and whitespace insensitively, with quote marks and dashes
unified, then with all whitespace removed and soft hyphens joined. A quote is
not checked when any cited page is a vision page.

Exit codes:
    0  valid; digest.json written; prints any "warning: ..." lines, then
       "ok pages_read=<n>/<total> candidates=<n>"
    1  the digest has errors; "error: ..." lines (and warnings) on stdout, nothing written
    2  usage error, or scan.json or digest.txt cannot be read
"""

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
import unicodedata

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
from scan import estimate_effort, find_dates, is_task_line, normalise  # noqa: E402  (scan.py helpers)

SUMMARY_MAX_WORDS = 60
TITLE_MAX_CHARS = 60
ABOUT_MAX_CHARS = 160
QUOTE_MIN_CHARS = 8
TOPICS_MAX = 6
LECTURE_TOPICS_MIN = 3
VERBS = ("Do", "Submit", "Attend", "Prepare", "Revise", "Register", "Take", "Read")
WORK_VALUES = ("group", "individual", "split", "unknown")
CANDIDATE_TYPES = (
    "deliverable", "exam", "admin", "acceptance", "lab-prep",
    "lecture-prep", "review", "resource",
)
FACT_FIELDS = (
    "full_name", "professor", "contact", "platform", "assessment", "admission",
    "attendance", "deliverable_rule", "acceptance_procedure", "terminology", "tools",
    "group_work", "submission", "exam_format", "exam_registration", "late_policy", "team",
)
SCAN_REQUIRED = (
    "source", "kind", "format", "pages_total", "text_pages",
    "vision_pages", "pages", "hits",
)
QUOTE_MARKS = ('"', "“", "„")

SUMMARY_RE = re.compile(r"^summary\s*:\s*(.*)$", re.IGNORECASE)
TOPICS_RE = re.compile(r"^topics\s*:\s*(.*)$", re.IGNORECASE)
PAGE_LINE_RE = re.compile(r"^page\s+(\d+)\s*\|\s*(.+)$", re.IGNORECASE)
HIT_RE = re.compile(
    r"^hit\s+(p\d+\s*-\s*h\d+)(?:\s*\.\.\s*(p\d+\s*-\s*h\d+))?\s*(?:->|→|–>)\s*(.*)$",
    re.IGNORECASE,
)
TARGET_RE = re.compile(r"^C(\d+)$", re.IGNORECASE)
IGNORE_RE = re.compile(r"^ignore\s*:\s*(.*)$", re.IGNORECASE)
CANDIDATE_START_RE = re.compile(r"^C(\d+)\s*\|", re.IGNORECASE)
PAGE_FIELD_RE = re.compile(r"^p\.\s*(\d+)(?:\s*[-–—]\s*(\d+))?$", re.IGNORECASE)
DUE_FIELD_RE = re.compile(r"^due\s+(.+)$", re.IGNORECASE)
QUOTE_TITLE_RE = re.compile(r'^["“„](.*)["”“]\s*\|\s*title\s*:(.*)$', re.IGNORECASE)
TITLE_REST_RE = re.compile(
    r"^\s*(.*?)\s*\|\s*about\s*:\s*(.*?)\s*\|\s*work\s*:\s*(.*?)\s*$", re.IGNORECASE,
)
OLD_ACTION_RE = re.compile(r"\|\s*action\s*:", re.IGNORECASE)
DUE_HIT_RE = re.compile(r"^(p\d+\s*-\s*h\d+)(?:\.(\d+))?$", re.IGNORECASE)
DUE_RELATIVE_RE = re.compile(r"^relative\s*:\s*(.*\S)$", re.IGNORECASE)
DUE_SEEN_RE = re.compile(r"^seen\s*:\s*(.*\S)$", re.IGNORECASE)
FACT_RE = re.compile(
    r'^fact\s+([a-z_]+)\s*\|\s*(.+?)\s*\|\s*p\.\s*(\d+)\s*\|\s*["“„](.*)["”“]\s*$',
    re.IGNORECASE,
)

# Dashes and quote marks folded to ASCII before comparing.
PUNCTUATION = str.maketrans({
    "‐": "-", "‑": "-", "‒": "-", "–": "-",
    "—": "-", "−": "-",
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"',
})
SOFT_HYPHEN_RE = re.compile(r"-\s*\n\s*")
SPACE_RE = re.compile(r"\s+")


class UsageError(Exception):
    """Bad arguments or unreadable input. Exit code 2."""


def fold(text):
    """Case, quote marks, dashes and whitespace folded. First quote comparison."""
    text = unicodedata.normalize("NFKC", text).translate(PUNCTUATION).lower()
    return SPACE_RE.sub(" ", text).strip()


def squash(text):
    """Soft hyphens joined and all whitespace removed. Fallback quote comparison."""
    text = unicodedata.normalize("NFKC", text).translate(PUNCTUATION).lower()
    text = SOFT_HYPHEN_RE.sub("", text)
    return SPACE_RE.sub("", text)


def quote_found(quote, page_texts):
    joined = "\n".join(page_texts)
    if fold(quote) in fold(joined):
        return True
    return squash(quote) in squash(joined)


def page_span(first, last):
    """'p.4' for one page, 'p.4-5' for a range."""
    return f"p.{first}" if first == last else f"p.{first}-{last}"


def hit_id(raw):
    """'P4 - H1' becomes 'p4-h1'."""
    return re.sub(r"\s+", "", raw).lower()


class Checker:
    """Reads the digest lines in order, collects every error and warning, then builds digest.json."""

    def __init__(self, scan, mode, semester=None):
        self.scan = scan
        self.mode = mode
        self.semester = semester
        self.source = scan["source"]
        self.total = scan["pages_total"]
        self.is_lecture = bool(scan.get("is_lecture_deck"))
        self.pages = {
            page["page"]: page for page in scan["pages"]
            if isinstance(page, dict) and "page" in page
        }
        self.vision = sorted(set(scan["vision_pages"]))
        self.vision_read = sorted(set(scan.get("vision_read", self.vision)))
        self.vision_skipped = sorted(set(scan.get("vision_skipped") or []))
        self.effort = scan.get("effort")
        self.boilerplate = set(scan.get("boilerplate") or [])
        self.hits = scan["hits"]
        self.hit_by_id = {hit["id"]: hit for hit in self.hits}
        self.hit_order = {hit["id"]: index for index, hit in enumerate(self.hits)}
        self.errors = []
        self.warnings = []
        self.summary = None        # (line no, text)
        self.summary_text = None   # text as it goes into digest.json
        self.topics = None         # (line no, text)
        self.topic_items = None
        self.page_lines = {}       # vision_read page -> (line no, text)
        self.hit_lines = {}        # hit id -> (line no, "C<n>" or None, ignore reason or None)
        self.candidates = {}       # "C<n>" -> dict, in digest order
        self.facts = []

    # --- messages ------------------------------------------------------------

    def error(self, message, line_no=None):
        self.errors.append(self._prefix("error", message, line_no))

    def warn(self, message, line_no=None):
        self.warnings.append(self._prefix("warning", message, line_no))

    @staticmethod
    def _prefix(kind, message, line_no):
        if line_no is None:
            return f"{kind}: {message}"
        return f"{kind}: {line_no}: {message}"

    # --- page and quote checks ----------------------------------------------

    def check_page_range(self, line_no, label, first, last):
        ok = True
        if last < first:
            self.error(f"{label}page range {page_span(first, last)} is reversed", line_no)
            ok = False
        for page in (first, last):
            if not 1 <= page <= self.total:
                self.error(f"{label}page {page} is outside the document (1-{self.total})", line_no)
                ok = False
                break
        return ok

    def body_text(self, page):
        """The page text without boilerplate lines (scan.json boilerplate, scan.py normalisation)."""
        text = self.pages.get(page, {}).get("text", "")
        kept = []
        for raw in text.split("\n"):
            line = raw.strip()
            if line and normalise(line) in self.boilerplate:
                continue
            kept.append(line)
        return "\n".join(kept)

    def check_quote(self, line_no, label, quote, first, last, pages_ok):
        if len(quote.strip()) < QUOTE_MIN_CHARS:
            self.error(f"{label}quote is shorter than {QUOTE_MIN_CHARS} characters", line_no)
            return
        if not pages_ok:
            return
        cited = list(range(first, last + 1))
        if any(page in self.vision for page in cited):
            return  # vision pages carry no text to check against
        plain = [self.pages[page].get("text", "") for page in cited if page in self.pages]
        body = [self.body_text(page) for page in cited if page in self.pages]
        if not (quote_found(quote, plain) or quote_found(quote, body)):
            self.error(
                f'{label}quote not found on {page_span(first, last)}: "{quote[:60]}"',
                line_no,
            )

    # --- due values ---------------------------------------------------------

    def resolve_due(self, line_no, label, spec, first, last, pages_ok):
        """Return (due, hit id). Both None when the spec is none or has an error."""
        if spec is None or spec.lower() == "none":
            return None, None

        match = DUE_SEEN_RE.match(spec)
        if match:
            return self.resolve_seen(line_no, label, match.group(1), first, last, pages_ok), None

        match = DUE_RELATIVE_RE.match(spec)
        if match:
            return {"relative": match.group(1)}, None

        match = DUE_HIT_RE.match(spec)
        if match:
            return self.resolve_hit(line_no, label, spec, hit_id(match.group(1)),
                                    int(match.group(2) or 1), first, last)

        self.error(
            f'{label}due spec "{spec}" is not known; use due pN-hN, due pN-hN.K, '
            "due seen: <date>, due relative: <text> or due none",
            line_no,
        )
        return None, None

    def resolve_hit(self, line_no, label, spec, hid, index, first, last):
        hit = self.hit_by_id.get(hid)
        if hit is None:
            self.error(f"{label}due refers to unknown hit {hid}", line_no)
            return None, None
        if first is not None and not first <= hit["page"] <= last:
            self.error(
                f"{label}due {spec}: hit {hid} is on p.{hit['page']}, "
                f"which is not one of the cited pages {page_span(first, last)}",
                line_no,
            )
            return None, None
        dates = hit.get("dates") or []
        if not 1 <= index <= len(dates):
            self.error(f"{label}due {spec}: hit {hid} has {len(dates)} date(s), no date {index}", line_no)
            return None, None
        date = dates[index - 1]
        if not date.get("date"):
            self.error(
                f"{label}due {spec}: the date '{date.get('text', '')}' is ambiguous; "
                "use due relative: or due none",
                line_no,
            )
            return None, None
        due = {
            "date": date["date"],
            "time": date.get("time"),
            "year_inferred": bool(date.get("year_inferred")),
            "seen": False,
        }
        return due, hid

    def resolve_seen(self, line_no, label, text, first, last, pages_ok):
        """due seen: a date printed on a vision page, parsed by scan.py's date parser."""
        if pages_ok and not all(page in self.vision for page in range(first, last + 1)):
            self.error(f"{label}due seen: needs every cited page to be a vision page", line_no)
            return None
        records = find_dates(text, self.semester)
        if not records:
            self.error(f'{label}due seen: no date in "{text}"', line_no)
            return None
        if len(records) > 1:
            self.error(f'{label}due seen: more than one date in "{text}"; give one', line_no)
            return None
        record = records[0]
        if record["date"] is None:
            self.error(f'{label}due seen: "{record["text"]}" is ambiguous; add the year', line_no)
            return None
        return {
            "date": record["date"],
            "time": record["time"],
            "year_inferred": record["year_inferred"],
            "seen": True,
        }

    # --- line handlers -----------------------------------------------------

    def add_summary(self, line_no, text):
        if self.summary is not None:
            self.error(f"second summary line (first at line {self.summary[0]})", line_no)
            return
        self.summary = (line_no, text.strip())

    def add_topics(self, line_no, text):
        if self.topics is not None:
            self.error(f"second topics line (first at line {self.topics[0]})", line_no)
            return
        self.topics = (line_no, text.strip())

    def add_page(self, line_no, line):
        match = PAGE_LINE_RE.match(line)
        if match is None:
            self.error("page line must be 'page <N> | blank' or 'page <N> | <what the page shows>'", line_no)
            return
        page = int(match.group(1))
        text = match.group(2).strip()
        if page not in self.vision:
            self.error(f"page {page} is not a vision page; only vision pages get a page line", line_no)
            return
        if page not in self.vision_read:
            self.warn(f"page {page} was not selected for reading; its page line is ignored", line_no)
            return
        if page in self.page_lines:
            self.error(f"page {page} given twice (first at line {self.page_lines[page][0]})", line_no)
            return
        if not text:
            self.error(f"page {page} has no text", line_no)
            return
        self.page_lines[page] = (line_no, text)

    def add_hit(self, line_no, line):
        match = HIT_RE.match(line)
        if match is None:
            self.error("hit line must be 'hit <id> -> C<n>' or 'hit <id> -> ignore: <reason>'", line_no)
            return
        first = hit_id(match.group(1))
        last = hit_id(match.group(2)) if match.group(2) else None
        target = match.group(3).strip()

        reason = None
        target_id = None
        target_match = TARGET_RE.match(target)
        ignore_match = IGNORE_RE.match(target)
        if target_match:
            if last is not None:
                self.error(f"a range can only be ignored: {first}..{last} -> ignore: <reason>", line_no)
                return
            target_id = f"C{target_match.group(1)}"
        elif ignore_match:
            reason = ignore_match.group(1).strip()
            if not reason:
                self.error("hit ignore needs a reason: hit <id> -> ignore: <reason>", line_no)
                return
        else:
            self.error(f'hit target "{target}" must be C<n> or ignore: <reason>', line_no)
            return

        if last is None:
            if first not in self.hit_by_id:
                self.error(f"unknown hit id {first}", line_no)
                return
            if first in self.hit_lines:
                self.error(f"hit {first} given twice (first at line {self.hit_lines[first][0]})", line_no)
                return
            self.hit_lines[first] = (line_no, target_id, reason)
            return

        for bad in (first, last):
            if bad not in self.hit_by_id:
                self.error(f"unknown hit id {bad} in range {first}..{last}", line_no)
                return
        start, end = self.hit_order[first], self.hit_order[last]
        if end < start:
            self.error(f"range {first}..{last} is reversed", line_no)
            return
        for hit in self.hits[start:end + 1]:
            hid = hit["id"]
            if hid in self.hit_lines:
                self.error(f"hit {hid} given twice (first at line {self.hit_lines[hid][0]})", line_no)
                continue
            self.hit_lines[hid] = (line_no, None, reason)

    def add_candidate(self, line_no, line):
        cid = f"C{CANDIDATE_START_RE.match(line).group(1)}"
        label = f"{cid}: "
        if OLD_ACTION_RE.search(line):
            self.error(
                f"{label}action: is replaced by title:, about: and work:; write "
                "| title: <Verb> <Thing> | about: <one sentence> | work: group|individual|split|unknown",
                line_no,
            )
            return
        parts = [part.strip() for part in line.split("|", 4)]
        if len(parts) < 5:
            self.error(
                f"{label}has {len(parts)} of 8 fields; expected C<n> | <type> | p.<a>[-<b>] | "
                'due <spec> | "<quote>" | title: <title> | about: <about> | work: <work>',
                line_no,
            )
            return
        if cid in self.candidates:
            self.error(f"duplicate candidate {cid} (first at line {self.candidates[cid]['line']})", line_no)
            return

        ctype = parts[1].lower()
        if ctype == "lecture-review":
            self.error(f"{label}lecture-review is planned by the rule; the reader must not write it", line_no)
        elif ctype not in CANDIDATE_TYPES:
            self.error(f'{label}type field "{parts[1]}" must be one of {", ".join(CANDIDATE_TYPES)}', line_no)

        first = last = None
        pages_ok = False
        page_match = PAGE_FIELD_RE.match(parts[2])
        if page_match is None:
            self.error(f'{label}page field "{parts[2]}" must look like p.4 or p.4-5', line_no)
        else:
            first = int(page_match.group(1))
            last = int(page_match.group(2)) if page_match.group(2) else first
            pages_ok = self.check_page_range(line_no, label, first, last)

        due_spec = None
        due_match = DUE_FIELD_RE.match(parts[3])
        if due_match is None:
            self.error(f'{label}due field "{parts[3]}" must start with "due"', line_no)
        else:
            due_spec = due_match.group(1).strip()

        quote = title = about = work = None
        tail = QUOTE_TITLE_RE.match(parts[4])
        if tail is None:
            if parts[4][:1] in QUOTE_MARKS:
                self.error(f"{label}title field must follow the quote as | title: <title>", line_no)
            else:
                self.error(f"{label}quote field must be in double quotes", line_no)
        else:
            quote = tail.group(1)
            rest = TITLE_REST_RE.match(tail.group(2))
            if rest is None:
                self.error(
                    f"{label}title, about and work must follow as "
                    "| title: <title> | about: <about> | work: <work>",
                    line_no,
                )
            else:
                title, about, work = rest.group(1).strip(), rest.group(2).strip(), rest.group(3).strip().lower()

        if quote is not None:
            self.check_quote(line_no, label, quote, first, last, pages_ok)
        due, due_hit = (None, None)
        if due_spec is not None:
            due, due_hit = self.resolve_due(line_no, label, due_spec, first, last, pages_ok)

        if title is not None:
            title = self.check_title(line_no, label, title)
        if about is not None:
            if not about:
                self.error(f"{label}about is empty", line_no)
            elif len(about) > ABOUT_MAX_CHARS:
                self.warn(
                    f"{label}about is {len(about)} characters; kept the first {ABOUT_MAX_CHARS} and added …",
                    line_no,
                )
                about = about[:ABOUT_MAX_CHARS] + "…"
        if work is not None and work not in WORK_VALUES:
            self.error(f'{label}work field "{work}" must be group, individual, split or unknown', line_no)

        self.candidates[cid] = {
            "line": line_no,
            "id": cid,
            "type": ctype,
            "pages": [first, last],
            "due": due,
            "due_hit": due_hit,
            "quote": quote,
            "title": title,
            "about": about,
            "work": work,
        }

    def check_title(self, line_no, label, title):
        """The verb list and the length. Returns the title with its verb in canonical case."""
        word = title.split(" ", 1)[0]
        canonical = {verb.lower(): verb for verb in VERBS}.get(word.lower())
        if canonical is None or " " not in title:
            self.error(
                f'{label}title must start with one of {", ".join(VERBS)} followed by a space '
                f'(got "{title[:30]}")',
                line_no,
            )
            return title
        title = canonical + title[len(word):]
        if len(title) > TITLE_MAX_CHARS:
            self.warn(
                f"{label}title is {len(title)} characters; kept the first {TITLE_MAX_CHARS} and added …",
                line_no,
            )
            title = title[:TITLE_MAX_CHARS] + "…"
        return title

    def add_fact(self, line_no, line):
        if self.mode != "intro":
            self.error("fact lines are only allowed in intro mode", line_no)
            return
        match = FACT_RE.match(line)
        if match is None:
            self.error('fact line must be \'fact <field> | <value> | p.<N> | "<quote>"\'', line_no)
            return
        field = match.group(1).lower()
        value = match.group(2)
        page = int(match.group(3))
        quote = match.group(4)
        if field not in FACT_FIELDS:
            self.error(f"unknown fact field '{field}'; use one of {', '.join(FACT_FIELDS)}", line_no)
        if not value.strip():
            self.error("fact value is empty", line_no)
        pages_ok = self.check_page_range(line_no, "", page, page)
        self.check_quote(line_no, "", quote, page, page, pages_ok)
        self.facts.append({
            "field": field,
            "value": value.strip(),
            "pages": [page, page],
            "quote": quote,
        })

    # --- driver ------------------------------------------------------------

    def read(self, lines):
        for line_no, raw in enumerate(lines, start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            summary = SUMMARY_RE.match(line)
            topics = TOPICS_RE.match(line)
            if summary:
                self.add_summary(line_no, summary.group(1))
            elif topics:
                self.add_topics(line_no, topics.group(1))
            elif re.match(r"^page\s", line, re.IGNORECASE):
                self.add_page(line_no, line)
            elif re.match(r"^hit\s", line, re.IGNORECASE):
                self.add_hit(line_no, line)
            elif re.match(r"^fact\s", line, re.IGNORECASE):
                self.add_fact(line_no, line)
            elif CANDIDATE_START_RE.match(line):
                self.add_candidate(line_no, line)
            else:
                self.error(f"line matches no form in reading.md section 3: {line[:80]}", line_no)

    def finish(self):
        """Coverage and cross-reference checks, after every line is read."""
        if self.summary is None:
            self.error("missing summary line")
        else:
            line_no, text = self.summary
            words = text.split()
            if not words:
                self.error("summary is empty", line_no)
            elif len(words) > SUMMARY_MAX_WORDS:
                self.warn(
                    f"summary has {len(words)} words; kept the first {SUMMARY_MAX_WORDS} and added …",
                    line_no,
                )
                self.summary_text = " ".join(words[:SUMMARY_MAX_WORDS]) + "…"
            else:
                self.summary_text = text

        if self.topics is None:
            self.error("missing topics line")
        else:
            line_no, text = self.topics
            items = [item.strip() for item in text.split(";")] if text else []
            if not items:
                self.error("topics is empty", line_no)
            elif "" in items:
                self.error("topics has an empty item", line_no)
            else:
                self.topic_items = items
                low, high = (LECTURE_TOPICS_MIN, TOPICS_MAX) if self.is_lecture else (1, TOPICS_MAX)
                if not low <= len(items) <= high:
                    kind = "a lecture deck" if self.is_lecture else "this input"
                    self.warn(f"topics has {len(items)} items; {kind} should have {low} to {high}", line_no)

        for page in self.vision_read:
            if page not in self.page_lines:
                self.error(f"vision page {page} has no page line")
        for hit in self.hits:
            if hit.get("needs_line", True) and hit["id"] not in self.hit_lines:
                self.error(f"hit {hit['id']} has no hit line")
        for hid, (line_no, target, _) in self.hit_lines.items():
            if target is not None and target not in self.candidates:
                self.error(f"hit {hid} points to {target}, which is not a candidate", line_no)

    def candidate_effort(self, first, last):
        """The Do effort from the cited pages alone, with the scan.py rules."""
        cited = [self.pages[page].get("text", "") for page in range(first, last + 1) if page in self.pages]
        tasks = {normalise(line) for text in cited for line in text.split("\n") if is_task_line(line.strip())}
        return estimate_effort(True, last - first + 1, len(tasks), "\n".join(cited))

    def build(self):
        """The digest.json document. Only called when there are no errors."""
        blank = sorted(
            page for page in self.vision_read
            if self.page_lines[page][1].lower() == "blank"
        )
        reasons = []
        if blank:
            reasons.append(", ".join(f"p.{page} blank" for page in blank))
        if self.vision_skipped:
            reasons.append(
                f"images not sampled: {len(self.vision_skipped)} of {len(self.vision)}"
            )
        pages_skipped = len(blank) + len(self.vision_skipped)
        pages_read = len(self.scan["text_pages"]) + len(self.vision_read) - len(blank)

        candidates = []
        for candidate in self.candidates.values():
            hit_ids = [
                hid for hid, (_, target, _) in self.hit_lines.items()
                if target == candidate["id"]
            ]
            if candidate["due_hit"] and candidate["due_hit"] not in hit_ids:
                hit_ids.append(candidate["due_hit"])
            hit_ids.sort(key=lambda hid: self.hit_order[hid])
            first, last = candidate["pages"]
            is_do_ticket = candidate["type"] == "deliverable" and str(candidate["title"]).startswith("Do ")
            effort = self.candidate_effort(first, last) if is_do_ticket and self.effort is not None else None
            candidates.append({
                "id": candidate["id"],
                "type": candidate["type"],
                "pages": [first, last],
                "source": f"{self.source} {page_span(first, last)}",
                "due": candidate["due"],
                "quote": candidate["quote"],
                "title": candidate["title"],
                "about": candidate["about"],
                "work": candidate["work"],
                "effort": effort,
                "hits": hit_ids,
            })

        ignored = [
            {"hit": hid, "reason": reason}
            for hid, (_, target, reason) in sorted(
                self.hit_lines.items(), key=lambda item: self.hit_order[item[0]]
            )
            if target is None
        ]

        digest = {
            "version": 1,
            "source": self.source,
            "kind": self.scan["kind"],
            "format": self.scan["format"],
            "pages_total": self.total,
            "pages_read": pages_read,
            "pages_skipped": pages_skipped,
        }
        if reasons:
            digest["skipped_reason"] = "; ".join(reasons)
        digest.update({
            "vision_read": self.vision_read,
            "effort": self.effort,
            "summary": self.summary_text,
            "topics": self.topic_items,
            "is_slide_deck": bool(self.scan.get("is_slide_deck")),
            "is_lecture_deck": self.is_lecture,
            "lecture_no": self.scan.get("lecture_no"),
            "title": self.scan.get("title"),
            "vision_notes": [
                {"page": page, "text": self.page_lines[page][1]}
                for page in self.vision_read if page not in blank
            ],
            "candidates": candidates,
            "ignored": ignored,
            "facts": self.facts,
            "urls": self.scan.get("urls") or [],
        })
        return digest


def check(scan, lines, mode, semester=None):
    """Return (errors, warnings, digest). digest is None when there are errors."""
    checker = Checker(scan, mode, semester)
    checker.read(lines)
    checker.finish()
    if checker.errors:
        return checker.errors, checker.warnings, None
    return [], checker.warnings, checker.build()


def load_scan(path):
    try:
        with open(path, encoding="utf-8") as handle:
            scan = json.load(handle)
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise UsageError(f"{path} is not valid JSON: {exc}")
    if not isinstance(scan, dict):
        raise UsageError(f"{path} must contain a JSON object")
    missing = [key for key in SCAN_REQUIRED if key not in scan]
    if missing:
        raise UsageError(f"{path} is missing {', '.join(missing)}")
    return scan


def read_digest(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc.strerror or exc}")
    except UnicodeDecodeError as exc:
        raise UsageError(f"{path} is not valid UTF-8: {exc.reason}")


def parse_semester(start_text, end_text):
    """(start, end) as dates, or None. Both or neither."""
    if start_text is None and end_text is None:
        return None
    if start_text is None or end_text is None:
        raise UsageError("give both --semester-start and --semester-end, or neither")
    try:
        start = datetime.date.fromisoformat(start_text)
        end = datetime.date.fromisoformat(end_text)
    except ValueError:
        raise UsageError("--semester-start and --semester-end must be YYYY-MM-DD dates")
    if end < start:
        raise UsageError("--semester-end is before --semester-start")
    return start, end


def write_json(path, document):
    """Write atomically: temp file in the same folder, then os.replace."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".digest-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(document, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_path, path)
    except BaseException:
        if os.path.lexists(tmp_path):
            os.unlink(tmp_path)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check digest.txt against scan.json and write digest.json.",
        epilog="Exit codes: 0 valid (warnings allowed), 1 digest errors (nothing written), 2 usage or read error.",
    )
    parser.add_argument("scan", help="scan.json from scripts/scan.py")
    parser.add_argument("digest", help="digest.txt written by the reader")
    parser.add_argument("--out", required=True, help="where to write digest.json")
    parser.add_argument("--mode", choices=["normal", "intro"], default="normal")
    parser.add_argument("--semester-start", help="YYYY-MM-DD; with --semester-end, for dates without a year")
    parser.add_argument("--semester-end", help="YYYY-MM-DD")
    args = parser.parse_args(argv)

    try:
        semester = parse_semester(args.semester_start, args.semester_end)
        scan = load_scan(args.scan)
        lines = read_digest(args.digest)
        errors, warnings, digest = check(scan, lines, args.mode, semester)
        if errors:
            for line in errors + warnings:
                print(line)
            return 1
        write_json(args.out, digest)
    except UsageError as exc:
        sys.stderr.write(f"digest_check.py: {exc}\n")
        return 2
    except OSError as exc:
        sys.stderr.write(f"digest_check.py: cannot write {args.out}: {exc.strerror or exc}\n")
        return 2

    for line in warnings:
        print(line)
    print(f"ok pages_read={digest['pages_read']}/{digest['pages_total']} candidates={len(digest['candidates'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
