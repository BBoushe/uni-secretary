#!/usr/bin/env python3
"""Scan a converted input and write scan.json (contract: reference/reading.md, section 2).

Usage:
  scan.py <converted-file> --source <original> --kind document|message|image --out <json>
          [--semester-start YYYY-MM-DD --semester-end YYYY-MM-DD]
  scan.py --source <image> --kind image --out <json>
  scan.py --formats

Exit codes: 0 ok; 1 an input cannot be read, or the output cannot be written;
2 usage error (bad arguments, unsupported extension, extension does not match --kind).
Error messages go to stderr. Standard library only.

Choices made where the spec leaves room:
- The format is the source extension, lowercased. --kind must be the kind that
  --formats lists for that extension, otherwise it is a usage error.
- Images take no positional converted file; every other kind requires one.
- A missing source or converted file is exit 1. A PDF or PPTX converted file with
  no page markers is exit 1.
- Boilerplate (repeated lines, and page-number lines) applies only to documents
  with 3 or more pages. A page-number line is a line of digits, #, /, -, spaces
  that has at least one digit.
- Headings also need a word boundary before the word and no digit after the
  number, so "Subassignment 3" and "Lecture 123" do not match.
- Month-name dates take 4-digit years only. Numeric dates (14.11.26) take 2- or
  4-digit years, read as 20yy.
- A year-less date must be a real date in some year: 29.02. is valid (checked in
  a leap year), 31.02. is not a date at all.
- Year inference tries the years of the semester start and end. The window is
  start - 30 days to end + 30 days.
- A date takes the first time on its line (HH:MM, "14 Uhr", "2pm") that starts at or
  after the end of the date; if there is none, the line's first time. Times without
  a date are ignored.
- Text inside URLs is masked before dates, triggers and headings are searched, so
  a URL alone never makes a hit. Trailing ".,;:)" is not part of a URL.
- Title (from pdfinfo, or the first content line of page 1) is cut to 120
  characters. A pdfinfo title loses a leading Microsoft PowerPoint / Microsoft
  Word / PowerPoint Presentation prefix and a trailing .pptx/.ppt/.docx/.pdf.
- is_lecture_deck: a slide deck whose file name and title contain none of the
  non-lecture words in _NON_LECTURE_WORDS (lab, exercise, tutorial, ...; whole
  word). lecture_no is kept only for lecture decks.
- Dates: no date on a line with four or more dots or ellipsis characters
  (table-of-contents leaders). Dotted dates with a year outside one year of the
  semester are rejected when a semester is given (version numbers). A year-less
  d.m. date counts only when its line also has a time, a trigger, a weekday
  (full names; Mon/Tue/Wed/Thu/Fri/Sat/Sun and Mo/Di/Mi/Do/Fr/Sa/So, capitalised)
  or a context word (am, bis, ab, vom, until, by, on, from, before, vor, due,
  deadline). A d.m. at line start followed by a space and a letter is a section
  number, not a date. Ranges (14.-16. November, 26.-30.10.) give both dates.
  May and Mai count only capitalised. A date directly after a letter is no match.
- vision_read: image pages the reader looks at. Lecture decks cap at 10, other
  documents at 20; above the cap, an even spread over the sorted image pages that
  always includes the first and last (indices round(i*(n-1)/(cap-1))).
  vision_skipped is the rest of vision_pages.
- needs_line: a hit with a usable date (not ambiguous) and a trigger, a heading, or
  at least three words besides the date and time tokens. The view shows the others
  as [hint ...] lines.
- tasks and effort: distinct normalised task lines (not TOC leaders, not lines that
  start with a date) and the effort estimate from the constants at the top of this
  file. effort is null for slide decks, images and messages.
- Boilerplate: a line with a date or a trigger is boilerplate only when its exact
  text repeats on at least half of the pages, after page-number tokens are removed
  (see _strip_page_tokens); other lines use the normalised rule.
  The first copy of a boilerplate line with a usable date is still a hit (a deadline
  in every page header); later copies are only boilerplate. Boilerplate characters
  are never counted.
  An ISO date is never a page number. The page-1 fallback skips boilerplate lines.
- lecture_no from a heading reads all lines of pages 1 and 2, boilerplate
  included, so a footer such as "IDSE Lecture 5" counts.
- Output is written to a temp file in the same folder and renamed with
  os.replace, so a reader never sees a partial scan.json.
- On success the only stdout line is the summary from section 2 (pages_total,
  vision_pages, vision_read, effort, hits (needing a line), hints, no_text,
  is_lecture_deck, source_date, view=<X.txt>, file=<abs path of X.json>). The reader view X.txt is written next to --out,
  with .json replaced by .txt; --out may not end in .txt.
- no_text: true for a PPTX whose slides are all low-text, or a DOCX or message
  with no non-whitespace text. PDF and image are always false.
- source_date: the file name prefix YYYY-MM-DD followed by _, space or - when it
  is a real date (any kind). For a message, otherwise the first Date:/Sent:/Gesendet:/Datum: line within the first
  30 lines that holds a date (RFC 2822 via email.utils, or the section 2.4 parser
  for a dated value). A year-less date does not count.
"""

import argparse
import datetime
import email.utils
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

MIN_CHARS = 40
VERSION = 1
# Image pages the reader looks at (plan section 1): lecture decks get fewer.
LECTURE_VISION_CAP = 10
DOCUMENT_VISION_CAP = 20
# Effort estimate (plan section 2). Constants; "days" is meant to be rare.
TASKS_DAYS = 25
PAGES_DAYS = 12
TASKS_SHORT = 3
PAGES_SHORT = 2
TITLE_MAX = 120
SEMESTER_MARGIN = datetime.timedelta(days=30)
TRIGGERS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reference", "triggers.json")

FORMATS = {
    "document": ("pdf", "pptx", "docx"),
    "message": ("md", "txt", "eml"),
    "image": ("png", "jpg", "jpeg", "webp"),
}
KIND_OF_EXT = {ext: kind for kind, exts in FORMATS.items() for ext in exts}

EXIT_OK, EXIT_UNREADABLE, EXIT_USAGE = 0, 1, 2

MONTHS = {
    "jan": 1, "januar": 1, "january": 1,
    "feb": 2, "februar": 2, "february": 2,
    "mar": 3, "märz": 3, "maerz": 3, "march": 3,
    "apr": 4, "april": 4,
    "mai": 5, "may": 5,
    "jun": 6, "juni": 6, "june": 6,
    "jul": 7, "juli": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "okt": 10, "oct": 10, "oktober": 10, "october": 10,
    "nov": 11, "november": 11,
    "dez": 12, "dec": 12, "dezember": 12, "december": 12,
}
# "may" and "mai" count only with a capital first letter, so "you may 3 times" is not a date.
_MONTH_ALT = "|".join(sorted((m for m in MONTHS if m not in ("may", "mai")), key=len, reverse=True))
_MONTH_ALT += "|(?-i:May|Mai)"

PDF_MARKER_RE = re.compile(r"=== page (\d+) ===")
SLIDE_MARKER_RE = re.compile(r"<!-- Slide number: (\d+) -->")

# Dates. Each pattern yields candidates; see _date_spans. A date may not be preceded by a letter.
_ISO_RE = re.compile(r"(?<![\dA-Za-z])(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})(?!\d)")
_NUM_YEAR_RE = re.compile(r"(?<![\dA-Za-z.])(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{4}|\d{2})(?!\d)(?!\.\d)")
_NUM_NOYEAR_RE = re.compile(r"(?<![\dA-Za-z.])(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?![\d.])")
# Numeric ranges: 26.-30.10., 26-30.10.2026. The first day needs a dot or a dash right after it,
# so "Lab 3 - 14.11." is a label and a date, not a range.
_NUM_RANGE_RE = re.compile(
    r"(?<![\dA-Za-z./])(?P<d1>\d{1,2})(?:\.\s*|(?=[-–/]))[-–/]\s*(?P<d2>\d{1,2})\.(?P<m>\d{1,2})\."
    r"(?:(?P<y>\d{4}|\d{2})(?!\d)(?!\.\d)|(?![\d.]))")
# Month-name ranges: 14.-16. November, 14./15. November, 14.-16. November 2026
_MONTH_RANGE_RE = re.compile(
    r"(?<![\dA-Za-z])(?P<d1>\d{1,2})(?:\.\s*|(?=[-–/]))[-–/]\s*(?P<d2>\d{1,2})(?:st|nd|rd|th|\.)?\s+(?:of\s+)?"
    r"(?P<mon>" + _MONTH_ALT + r")\b\.?(?:,?\s+(?P<y>\d{4})(?!\d))?",
    re.IGNORECASE,
)
# Table-of-contents dot leaders and ellipses: no dates on such a line.
_LEADER_RE = re.compile(r"\.{4,}|…{4,}")
# A dotted date with a year must lie within this many days of the semester when one is given.
VERSION_MARGIN = datetime.timedelta(days=365)
_DAY_MONTH_RE = re.compile(
    r"(?<![\dA-Za-z])(?P<d>\d{1,2})(?:st|nd|rd|th|\.)?\s+(?:of\s+)?(?P<mon>" + _MONTH_ALT + r")\b\.?"
    r"(?:,?\s+(?P<y>\d{4})(?!\d))?",
    re.IGNORECASE,
)
_MONTH_DAY_RE = re.compile(
    r"\b(?P<mon>" + _MONTH_ALT + r")\b\.?\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?(?!\d)"
    r"(?:,?\s+(?P<y>\d{4})(?!\d))?",
    re.IGNORECASE,
)
# Context for year-less d.m. dates: a weekday, or a context word on the same line.
_WEEKDAY_RE = re.compile(
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|montag|dienstag|mittwoch"
    r"|donnerstag|freitag|samstag|sonnabend|sonntag)\b", re.IGNORECASE)
# Short weekday names are capitalised, so "do" and "sat" in ordinary prose do not count.
_WEEKDAY_SHORT_RE = re.compile(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun|Mo|Di|Mi|Do|Fr|Sa|So)\b")
_CONTEXT_WORD_RE = re.compile(
    r"\b(?:am|bis|ab|vom|until|by|on|from|before|vor|due|deadline)\b", re.IGNORECASE)

# Times. The first match on a line (earliest position) is used.
_TIME_24_RE = re.compile(r"(?<![\d:])(?P<h>[01]?\d|2[0-3]):(?P<min>[0-5]\d)(?![\d:])")
_TIME_UHR_RE = re.compile(r"(?<![\d:])(?P<h>[01]?\d|2[0-3])\s*Uhr\b", re.IGNORECASE)
_TIME_AMPM_RE = re.compile(r"(?<![\d:])(?P<h>1[0-2]|0?[1-9])\s?(?P<ap>[ap])\.?m\b", re.IGNORECASE)

_HEADING_RE = re.compile(
    r"\b(Lecture|Vorlesung|Lab|Praktikum|Labor|Homework|Hausaufgabe|Übungsblatt|Uebungsblatt"
    r"|Exercise sheet|Assignment|Project|Projekt)\s*(\d{1,2})(?!\d)",
    re.IGNORECASE,
)
_LECTURE_HEADING_RE = re.compile(r"\b(Lecture|Vorlesung)\s*(\d{1,2})(?!\d)", re.IGNORECASE)
_LECTURE_NAME_RE = re.compile(
    r"(?:^|[^A-Za-z])(?:L|VL|Lecture|Vorlesung)[ _-]?(\d{1,2})(?!\d)", re.IGNORECASE)
# ITESD_04_DesignUML: a word, a separator, then the number (checked on the file name without extension).
_LECTURE_NUMBERED_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*[ _-](\d{1,2})(?:[ _-]|$)")
# Words that mark a slide deck as not a lecture (whole words, case-insensitive).
_NON_LECTURE_WORDS = ("lab", "labor", "praktikum", "exercise", "übung", "uebung", "assignment",
                      "aufgabe", "tasks", "homework", "hausaufgabe", "tutorial", "test", "exam",
                      "klausur", "schedule", "requirements")
_NON_LECTURE_RE = re.compile(
    r"(?<![A-Za-z])(?:" + "|".join(sorted(_NON_LECTURE_WORDS, key=len, reverse=True)) + r")(?![A-Za-z])",
    re.IGNORECASE)
# A line that starts with a date is not a numbered task ("14. November ...").
_LEADING_DATE_RE = re.compile(
    r"^\s*(?:\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{2,4}(?!\d)"
    r"|\d{1,2}\.?\s+(?:of\s+)?(?:" + _MONTH_ALT + r")\b"
    r"|(?:" + _MONTH_ALT + r")\s+\d{1,2}(?!\d))",
    re.IGNORECASE)
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_PAGE_NUMBER_RE = re.compile(r"[\d#/\- ]*\d[\d#/\- ]*")
_PDF_PAGE_SIZE_RE = re.compile(r"^Page size:\s+([\d.]+) x ([\d.]+)", re.MULTILINE)
_TASK_PATTERNS = (
    re.compile(r"^\s*\d{1,2}\.\d{1,2}\.?\s+\S"),
    re.compile(r"^\s*(?:Task|Aufgabe|Exercise|Question|Frage|Übung)\s*\d+", re.IGNORECASE),
    re.compile(r"^\s*\d{1,2}[.)]\s+[A-ZÄÖÜ]"),
)
_EFFORT_WORDS_RE = re.compile(
    r"\b(?:project|report|projekt|bericht|documentation|dokumentation)\b", re.IGNORECASE)
_PDF_TITLE_RE = re.compile(r"^Title:[ \t]*(.*?)[ \t]*$", re.MULTILINE)
_FILE_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[_ -]")
_TITLE_PREFIX_RE = re.compile(r"^(?:Microsoft PowerPoint|Microsoft Word|PowerPoint Presentation)\s+-\s*",
                              re.IGNORECASE)
_TITLE_SUFFIX_RE = re.compile(r"\.(?:pptx|ppt|docx|pdf)$", re.IGNORECASE)
_MAIL_DATE_LINE_RE = re.compile(r"^(Date|Sent|Gesendet|Datum)\s*:\s*(.*?)\s*$", re.IGNORECASE)
MAIL_HEADER_LINES = 30


class ScanError(Exception):
    """An input cannot be read or parsed (exit 1)."""


# --- formats -----------------------------------------------------------------

def format_table():
    return "\n".join(f"{kind}: {' '.join(exts)}" for kind, exts in FORMATS.items())


# --- triggers ----------------------------------------------------------------

def load_triggers(path=TRIGGERS_PATH):
    """Return [(group, compiled regex)] in file order, compiled case-insensitively."""
    try:
        with open(path, encoding="utf-8") as handle:
            groups = json.load(handle)["groups"]
        return [(group, re.compile(pattern, re.IGNORECASE))
                for group, patterns in groups.items() for pattern in patterns]
    except (OSError, ValueError, KeyError, TypeError, re.error) as error:
        raise ScanError(f"cannot load {path}: {error}")


@functools.lru_cache(maxsize=None)
def compiled_triggers():
    return tuple(load_triggers())


def find_triggers(text, patterns=None):
    """One record per (group, matched text) on the line."""
    if patterns is None:
        patterns = compiled_triggers()
    records, seen = [], set()
    for group, regex in patterns:
        for match in regex.finditer(text):
            key = (group, match.group(0))
            if key not in seen:
                seen.add(key)
                records.append({"group": group, "text": match.group(0)})
    return records


# --- dates and times ---------------------------------------------------------

def _real_date(year, month, day):
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return None


def _resolve(day, month, year, semester):
    """(iso or None, year_inferred, ambiguous), or None when day and month are not a real date."""
    if year is not None:
        found = _real_date(year, month, day)
        return None if found is None else (found.isoformat(), False, False)
    if _real_date(2000, month, day) is None:  # 2000 is a leap year, so 29.02. is real
        return None
    if semester is not None:
        start, end = semester
        fits = set()
        for candidate_year in {start.year, end.year}:
            found = _real_date(candidate_year, month, day)
            if found is not None and start - SEMESTER_MARGIN <= found <= end + SEMESTER_MARGIN:
                fits.add(found)
        if len(fits) == 1:
            return fits.pop().isoformat(), True, False
    return None, False, True


def _numeric_year(y):
    return int(y) if len(y) == 4 else 2000 + int(y)


def _month_year(y):
    return int(y) if y else None


def _date_spans(text):
    """Candidates (start, end, text, parts, dotted, numeric_noyear).

    parts lists one (day, month, year or None) per date in the match (two for a range).
    dotted: a numeric date with a year; each part is range-checked against the semester.
    numeric_noyear: a day.month. date without a year; it needs context on its line.
    """
    for m in _ISO_RE.finditer(text):
        yield (m.start(), m.end(), m.group(0),
               [(int(m.group("d")), int(m.group("m")), int(m.group("y")))], False, False)
    for m in _NUM_RANGE_RE.finditer(text):
        if int(m.group("d1")) >= int(m.group("d2")):
            continue  # "26/27 - 03.11." is a label and a date, not a range
        year = _numeric_year(m.group("y")) if m.group("y") else None
        month = int(m.group("m"))
        yield (m.start(), m.end(), m.group(0),
               [(int(m.group("d1")), month, year), (int(m.group("d2")), month, year)],
               True, year is None)
    for m in _NUM_YEAR_RE.finditer(text):
        yield (m.start(), m.end(), m.group(0),
               [(int(m.group("d")), int(m.group("m")), _numeric_year(m.group("y")))], True, False)
    for m in _NUM_NOYEAR_RE.finditer(text):
        yield (m.start(), m.end(), m.group(0),
               [(int(m.group("d")), int(m.group("m")), None)], False, True)
    for m in _MONTH_RANGE_RE.finditer(text):
        if int(m.group("d1")) >= int(m.group("d2")):
            continue
        month, year = MONTHS[m.group("mon").lower()], _month_year(m.group("y"))
        yield (m.start(), m.end(), m.group(0),
               [(int(m.group("d1")), month, year), (int(m.group("d2")), month, year)], False, False)
    for m in _DAY_MONTH_RE.finditer(text):
        yield (m.start(), m.end(), m.group(0),
               [(int(m.group("d")), MONTHS[m.group("mon").lower()], _month_year(m.group("y")))],
               False, False)
    for m in _MONTH_DAY_RE.finditer(text):
        yield (m.start(), m.end(), m.group(0),
               [(int(m.group("d")), MONTHS[m.group("mon").lower()], _month_year(m.group("y")))],
               False, False)


def _times(text):
    """Every time on the line as (start, HH:MM), in position order."""
    found = []
    for m in _TIME_24_RE.finditer(text):
        found.append((m.start(), "%02d:%s" % (int(m.group("h")), m.group("min"))))
    for m in _TIME_UHR_RE.finditer(text):
        found.append((m.start(), "%02d:00" % int(m.group("h"))))
    for m in _TIME_AMPM_RE.finditer(text):
        hour = int(m.group("h")) % 12
        if m.group("ap").lower() == "p":
            hour += 12
        found.append((m.start(), "%02d:00" % hour))
    return sorted(found)


def first_time(text):
    """The earliest time on the line as HH:MM, or None."""
    found = _times(text)
    return found[0][1] if found else None


def _near_semester(year, month, day, semester):
    """True when the dotted date lies within VERSION_MARGIN of the semester (rejects 2.2.61)."""
    found = _real_date(year, month, day)
    start, end = semester
    return found is not None and start - VERSION_MARGIN <= found <= end + VERSION_MARGIN


def _has_context(text):
    """True when the line has a time, a trigger, a weekday or a context word."""
    return bool(first_time(text) or _WEEKDAY_RE.search(text) or _WEEKDAY_SHORT_RE.search(text)
                or _CONTEXT_WORD_RE.search(text) or find_triggers(text))


def _is_section_number(text, start, end):
    """A d.m. at line start (after spaces or a bullet) followed by a space and a letter is a section number."""
    return (re.fullmatch(r"[\s•\-*]*", text[:start]) is not None
            and re.match(r"\s+[^\W\d_]", text[end:]) is not None)


def find_dates(text, semester=None):
    """Date records for one line. semester is (start, end) as datetime.date, or None."""
    if _LEADER_RE.search(text):
        return []
    times = _times(text)
    fallback = times[0][1] if times else None
    context = None
    spans = []
    for start, end, raw, parts, dotted, numeric_noyear in _date_spans(text):
        if numeric_noyear:
            if context is None:
                context = _has_context(text)
            if not context or _is_section_number(text, start, end):
                continue
        results = []
        for day, month, year in parts:
            if (dotted and year is not None and semester is not None
                    and not _near_semester(year, month, day, semester)):
                results = None
                break
            resolved = _resolve(day, month, year, semester)
            if resolved is None:
                results = None
                break
            results.append(resolved)
        if results:
            spans.append((start, end, raw, results))
    spans.sort(key=lambda span: (span[0], -(span[1] - span[0])))
    dates, last_end = [], -1
    for start, end, raw, results in spans:
        if start < last_end:
            continue
        last_end = end
        time = next((value for start_at, value in times if start_at >= end), fallback)
        for iso, inferred, ambiguous in results:
            dates.append({"text": raw, "date": iso, "time": time,
                          "year_inferred": inferred, "ambiguous": ambiguous})
    return dates


# --- headings, URLs and lines ------------------------------------------------

def find_headings(text):
    return [{"word": m.group(1), "number": int(m.group(2))} for m in _HEADING_RE.finditer(text)]


def mask_urls(line):
    """Replace URLs with spaces of the same length. Returns (masked line, urls)."""
    urls = []

    def replace(match):
        url = match.group(0).rstrip(".,;:)")
        urls.append(url)
        return " " * len(url) + match.group(0)[len(url):]

    return _URL_RE.sub(replace, line), urls


def normalise(line):
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", line.strip()))


def is_page_number(line):
    """Digits, #, /, -, spaces with at least one digit. A line with an ISO date is never a page number."""
    if _ISO_RE.search(line):
        return False
    return _PAGE_NUMBER_RE.fullmatch(line) is not None


def _has_date_or_trigger(line):
    masked = mask_urls(line)[0]
    return bool(find_dates(masked) or find_triggers(masked))


# Page-number tokens removed before the exact-text comparison of date or trigger lines.
_PAGE_WORD_RE = re.compile(r"\b(?:Page|Seite)\s+\d{1,4}(?:\s+(?:of|von)\s+\d{1,4})?\b|\bp\.\s*\d{1,4}\b"
                           r"|\bS\.\s*\d{1,4}\b|<\s*\d{1,4}\s*>",
                           re.IGNORECASE)
_FRACTION_RE = re.compile(r"(?<![\d/])\d{1,3}\s*/\s*\d{1,3}(?![\d/])")
_START_INT_RE = re.compile(r"^\s*\d{1,3}(?![\w.:/])")
_END_INT_RE = re.compile(r"(?<![\w.:/])\d{1,3}\s*$")
_BETWEEN_INT_RE = re.compile(r"(?<=[-–|·])\s*(?<![\w.:/])\d{1,3}(?![\w.:/])\s*(?=[-–|·])")


def _strip_page_tokens(line):
    """Remove page-number tokens that are not part of a date, then collapse whitespace."""
    dates = [(start, end) for start, end, *_ in _date_spans(line)]
    removed = []
    for regex in (_PAGE_WORD_RE, _FRACTION_RE, _START_INT_RE, _END_INT_RE, _BETWEEN_INT_RE):
        for match in regex.finditer(line):
            start, end = match.span()
            if not any(start < date_end and date_start < end for date_start, date_end in dates):
                removed.append((start, end))
    kept, position = [], 0
    for start, end in sorted(removed):
        if start >= position:
            kept.append(line[position:start])
            position = end
    kept.append(line[position:])
    return " ".join("".join(kept).split())


def _exact_key(line):
    """The exact-comparison key of a date or trigger line: its stripped text without page tokens."""
    stripped = line.strip()
    return _strip_page_tokens(stripped) or stripped


def boilerplate_rule(pages):
    """(normalised, exact) strings repeated on at least half of the pages; None under 3 pages.

    normalised applies to lines with no date and no trigger. exact applies to lines with a
    date or a trigger. Their key is the stripped text without page-number tokens (see
    _strip_page_tokens), and it must match exactly: "Abgabe: 07.11.2026" on one page and
    "Abgabe: 14.11.2026" on another are not merged, while a footer that differs only by
    its page number ("... - 7" and "... - 8") is the same line.
    """
    if len(pages) < 3:
        return None
    norm_counts, exact_counts = {}, {}
    for _, text in pages:
        stripped = {line.strip() for line in text.split("\n")} - {""}
        for norm in {normalise(line) for line in stripped}:
            norm_counts[norm] = norm_counts.get(norm, 0) + 1
        for key in {_exact_key(line) for line in stripped if _has_date_or_trigger(line)}:
            exact_counts[key] = exact_counts.get(key, 0) + 1
    normalised = {n for n, c in norm_counts.items() if len(n) >= 3 and c * 2 >= len(pages)}
    exact = {t for t, c in exact_counts.items() if len(t) >= 3 and c * 2 >= len(pages)}
    return normalised, exact


def is_boilerplate(line, repeated):
    stripped = line.strip()
    if not stripped or repeated is None:
        return False
    if is_page_number(stripped):
        return True
    normalised, exact = repeated
    if _has_date_or_trigger(stripped):
        return _exact_key(stripped) in exact
    return normalise(stripped) in normalised


def boilerplate_key(line):
    """The string stored in scan.json: the exact text for a date or trigger line, else its normalised form."""
    stripped = line.strip()
    return _exact_key(stripped) if _has_date_or_trigger(stripped) else normalise(stripped)


def first_content_line(text, repeated):
    for raw in text.split("\n"):
        line = raw.strip()
        if line and not is_boilerplate(line, repeated):
            return line[:TITLE_MAX]
    return None


# --- pages -------------------------------------------------------------------

def split_pages(text, fmt):
    """[(page number, page text)] from the converted text."""
    if fmt == "pdf":
        marker = PDF_MARKER_RE
    elif fmt == "pptx":
        marker = SLIDE_MARKER_RE
    else:
        return [(1, text.strip())]

    pages, current, buffer = [], None, []
    for line in text.split("\n"):
        match = marker.fullmatch(line.strip())
        if match:
            if current is not None:
                pages.append((current, "\n".join(buffer).strip()))
            current, buffer = int(match.group(1)), []
        elif current is not None:
            buffer.append(line)
    if current is not None:
        pages.append((current, "\n".join(buffer).strip()))
    if not pages:
        raise ScanError(f"no page markers found in the {fmt} text")
    return pages


def is_task_line(line):
    """A numbered task line (1.1. / Task 3 / 1. Upper-case). Not a TOC dot-leader line, not a date."""
    if _LEADER_RE.search(line) or _LEADING_DATE_RE.match(line):
        return False
    return any(pattern.match(line) for pattern in _TASK_PATTERNS)


def needs_line_for(line, dates, triggers, headings):
    """A hit needs a line when it has a usable date and a trigger, a heading, or 3+ other words."""
    if not any(date["date"] is not None for date in dates):
        return False
    if triggers or headings:
        return True
    rest = line
    for date in dates:
        rest = rest.replace(date["text"], " ", 1)
    for regex in (_TIME_24_RE, _TIME_UHR_RE, _TIME_AMPM_RE):
        rest = regex.sub(" ", rest)
    words = [token for token in rest.split() if re.search(r"[^\W\d_]", token)]
    return len(words) >= 3


def analyse(pages, repeated, semester):
    """Return (page records, hits, urls, boilerplate strings, task line count) for the pages."""
    page_records, hits, urls, boilerplate = [], [], [], []
    task_keys = set()
    seen_urls = set()
    for page_no, text in pages:
        chars = 0
        hit_count = 0
        for raw in text.split("\n"):
            line = raw.strip()
            if not line:
                continue
            if is_boilerplate(line, repeated):
                key = boilerplate_key(line)
                first_copy = key not in boilerplate
                if first_copy:
                    boilerplate.append(key)
                # A deadline repeated in every page header keeps one hit: its first copy.
                if not first_copy or not any(date["date"] is not None
                                             for date in find_dates(mask_urls(line)[0], semester)):
                    continue
            else:
                chars += len(re.sub(r"\s", "", line))
                if is_task_line(line):
                    task_keys.add(normalise(line))
            masked, found_urls = mask_urls(line)
            for url in found_urls:
                if (page_no, url) not in seen_urls:
                    seen_urls.add((page_no, url))
                    urls.append({"page": page_no, "url": url})
            dates = find_dates(masked, semester)
            triggers = find_triggers(masked)
            headings = find_headings(masked)
            if dates or triggers or headings:
                hit_count += 1
                needs_line = needs_line_for(masked, dates, triggers, headings)
                hits.append({"id": f"p{page_no}-h{hit_count}", "page": page_no, "line": line,
                             "dates": dates, "triggers": triggers, "headings": headings,
                             "needs_line": needs_line})
        page_records.append({"page": page_no, "chars": chars, "text": text})
    return page_records, hits, urls, boilerplate, len(task_keys)


def estimate_effort(applies, pages_total, tasks, full_text):
    """'<1h', 'hours' or 'days' when applies (a non-slide document); None otherwise (plan section 2)."""
    if not applies:
        return None
    long_work = tasks >= TASKS_DAYS or _EFFORT_WORDS_RE.search(full_text) is not None
    if pages_total >= PAGES_DAYS and long_work:
        return "days"
    if tasks <= TASKS_SHORT and pages_total <= PAGES_SHORT:
        return "<1h"
    return "hours"


def select_vision_read(vision_pages, is_lecture_deck):
    """The image pages the reader looks at: all up to the cap, else an even spread incl. first and last."""
    cap = LECTURE_VISION_CAP if is_lecture_deck else DOCUMENT_VISION_CAP
    pages = sorted(vision_pages)
    count = len(pages)
    if count <= cap:
        return pages
    chosen = {pages[round(i * (count - 1) / (cap - 1))] for i in range(cap)}
    return sorted(chosen)


# --- deck facts --------------------------------------------------------------

def lecture_no_from_name(name):
    match = _LECTURE_NAME_RE.search(name)
    if match:
        return int(match.group(1))
    match = _LECTURE_NUMBERED_NAME_RE.search(os.path.splitext(name)[0])
    return int(match.group(1)) if match else None


def lecture_no_from_pages(pages):
    for _, text in pages[:2]:
        for line in text.split("\n"):
            match = _LECTURE_HEADING_RE.search(mask_urls(line)[0])
            if match:
                return int(match.group(2))
    return None


def pdf_info(path):
    """Output of pdfinfo for the file, or None when pdfinfo is missing or fails."""
    tool = shutil.which("pdfinfo")
    if tool is None:
        return None
    try:
        done = subprocess.run([tool, path], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", check=False)
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


# --- files -------------------------------------------------------------------

def header_date(value):
    """ISO date of a mail header value (RFC 2822 or a date the section 2.4 parser knows), or None."""
    try:
        parsed = email.utils.parsedate_to_datetime(value)
        if parsed is not None:
            return parsed.date().isoformat()
    except (TypeError, ValueError, IndexError, OverflowError):
        pass
    for found in find_dates(value):
        if found["date"]:
            return found["date"]
    return None


def find_source_date(name, kind, converted_text):
    """YYYY-MM-DD from the file name prefix, else from a mail date header; None if neither."""
    match = _FILE_DATE_RE.match(name)
    if match:
        try:
            return datetime.date.fromisoformat(match.group(1)).isoformat()
        except ValueError:
            pass
    if kind != "message" or converted_text is None:
        return None
    for line in converted_text.split("\n")[:MAIL_HEADER_LINES]:
        header = _MAIL_DATE_LINE_RE.match(line.strip())
        if header:
            found = header_date(header.group(2))
            if found:
                return found
    return None


def clean_pdf_title(raw):
    """pdfinfo Title without an office-app prefix or file extension, cut to TITLE_MAX; None if empty."""
    title = _TITLE_PREFIX_RE.sub("", raw.strip(), count=1)
    title = _TITLE_SUFFIX_RE.sub("", title).strip()
    return title[:TITLE_MAX] or None


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError as error:
        raise ScanError(f"cannot read {path}: {error.strerror or error}")


def build_scan(kind, fmt, source, converted, semester):
    source_name = os.path.basename(source)
    converted_text = None
    if kind == "image":
        pages = [(1, "")]
    else:
        converted_text = read_text(converted)
        pages = split_pages(converted_text, fmt)
    repeated = boilerplate_rule(pages) if kind == "document" else None

    page_records, hits, urls, boilerplate, tasks = analyse(pages, repeated, semester)
    pages_out = []
    for record in page_records:
        vision = kind == "image" or (fmt == "pdf" and record["chars"] < MIN_CHARS)
        pages_out.append({"page": record["page"], "chars": record["chars"],
                          "vision": vision, "text": record["text"]})
    text_pages = [p["page"] for p in pages_out if not p["vision"]]
    vision_pages = [p["page"] for p in pages_out if p["vision"]]
    low_text_pages = [p["page"] for p in pages_out if fmt == "pptx" and p["chars"] < MIN_CHARS]

    is_slide_deck = False
    pdf_title = None
    if fmt == "pptx":
        is_slide_deck = True
    elif fmt == "pdf":
        info = pdf_info(source)
        if info is not None:
            size = _PDF_PAGE_SIZE_RE.search(info)
            is_slide_deck = bool(size) and float(size.group(1)) > float(size.group(2))
            title = _PDF_TITLE_RE.search(info)
            if title and title.group(1):
                pdf_title = clean_pdf_title(title.group(1))

    lecture_no = lecture_no_from_name(source_name)
    if kind == "image":
        title = None
    else:
        title = pdf_title or first_content_line(pages[0][1], repeated)
        if lecture_no is None:
            lecture_no = lecture_no_from_pages(pages)
    # A slide deck is a lecture unless its file name or title says otherwise (plan section 2).
    is_lecture_deck = is_slide_deck and (
        _NON_LECTURE_RE.search(source_name) is None
        and (title is None or _NON_LECTURE_RE.search(title) is None))
    if not is_lecture_deck:
        lecture_no = None

    if fmt == "pptx":
        no_text = len(low_text_pages) == len(pages_out)
    elif fmt in ("docx", "md", "txt", "eml"):
        no_text = pages_out[0]["chars"] == 0
    else:
        no_text = False

    vision_read = select_vision_read(vision_pages, is_lecture_deck)
    vision_skipped = [number for number in vision_pages if number not in vision_read]
    effort = estimate_effort(kind == "document" and not is_lecture_deck, len(pages_out), tasks,
                             "\n".join(p["text"] for p in pages_out))

    return {
        "version": VERSION,
        "source": source_name,
        "source_path": os.path.abspath(source),
        "converted_path": os.path.abspath(converted) if converted else None,
        "kind": kind,
        "format": fmt,
        "pages_total": len(pages_out),
        "text_pages": text_pages,
        "vision_pages": vision_pages,
        "vision_read": vision_read,
        "vision_skipped": vision_skipped,
        "low_text_pages": low_text_pages,
        "is_slide_deck": is_slide_deck,
        "is_lecture_deck": is_lecture_deck,
        "lecture_no": lecture_no,
        "title": title,
        "no_text": no_text,
        "source_date": find_source_date(source_name, kind, converted_text),
        "tasks": tasks,
        "effort": effort,
        "boilerplate": boilerplate,
        "pages": pages_out,
        "hits": hits,
        "urls": urls,
    }


def view_path_for(json_path):
    """The reader view sits next to the JSON: scan.json -> scan.txt."""
    return os.path.splitext(os.path.abspath(json_path))[0] + ".txt"


def _view_dates(dates):
    if not dates:
        return "-"
    shown = []
    for date in dates:
        value = f"?({date['text']})" if date["ambiguous"] else date["date"]
        if date["time"]:
            value += f" {date['time']}"
        shown.append(value)
    return ", ".join(shown)


def render_view(scan):
    """The reader view (reading.md, section 2): each page's text, with its hits right after it."""
    read = set(scan["vision_read"])
    skipped = scan["vision_skipped"]
    image = ", ".join(str(number) for number in scan["vision_read"]) or "none"
    not_sampled = f"   (not sampled: {len(skipped)})" if skipped else ""
    if not scan["is_lecture_deck"]:
        lecture = "no"
    elif scan["lecture_no"] is not None:
        lecture = f"yes (lecture {scan['lecture_no']})"
    else:
        lecture = "yes (no number)"
    needs = sum(1 for hit in scan["hits"] if hit["needs_line"])
    lines = [
        f"source: {scan['source']}   pages: {scan['pages_total']}   image pages to read: {image}"
        f"{not_sampled}   lecture deck: {lecture}",
        f"hits needing a line: {needs}   hints: {len(scan['hits']) - needs}   "
        "(write one hit line per [hit …]; [hint …] lines are optional)",
        "",
    ]
    hits_by_page = {}
    for hit in scan["hits"]:
        hits_by_page.setdefault(hit["page"], []).append(hit)
    for page in scan["pages"]:
        number = page["page"]
        if number in read:
            lines.append(f"=== page {number} (vision: read this page as an image) ===")
        elif number in skipped:
            lines.append(f"=== page {number} (image, not sampled) ===")
        else:
            lines.append(f"=== page {number} ===")
        lines.extend(page["text"].split("\n"))
        for hit in hits_by_page.get(number, []):
            tag = "hit" if hit["needs_line"] else "hint"
            triggers = ", ".join(f"{t['group']}:{t['text']}" for t in hit["triggers"]) or "-"
            headings = ", ".join(f"{h['word']} {h['number']}" for h in hit["headings"]) or "-"
            lines.append(f"[{tag} {hit['id']}] dates: {_view_dates(hit['dates'])} | triggers: {triggers} "
                         f"| headings: {headings} | {hit['line']}")
        lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"


def write_atomic(path, text):
    target = os.path.abspath(path)
    directory = os.path.dirname(target)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".scan-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_outputs(json_path, scan):
    """Write scan.json and the reader view next to it. Returns the view path."""
    view_path = view_path_for(json_path)
    write_atomic(json_path, json.dumps(scan, ensure_ascii=False, indent=2) + "\n")
    write_atomic(view_path, render_view(scan))
    return view_path


# --- command line ------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="scan.py",
        description="Scan a converted input and write scan.json (reference/reading.md, section 2).",
    )
    parser.add_argument("converted", nargs="?", metavar="converted-file",
                        help="output of to_text.sh; omitted for images")
    parser.add_argument("--source", help="the original input file")
    parser.add_argument("--kind", choices=sorted(FORMATS))
    parser.add_argument("--out", help="path of the scan.json to write")
    parser.add_argument("--semester-start", metavar="YYYY-MM-DD")
    parser.add_argument("--semester-end", metavar="YYYY-MM-DD")
    parser.add_argument("--formats", action="store_true",
                        help="print the supported formats and exit")
    return parser


def parse_semester(parser, start, end):
    if (start is None) != (end is None):
        parser.error("--semester-start and --semester-end must be given together")
    if start is None:
        return None
    try:
        first = datetime.datetime.strptime(start, "%Y-%m-%d").date()
        last = datetime.datetime.strptime(end, "%Y-%m-%d").date()
    except ValueError:
        parser.error("semester dates must be YYYY-MM-DD")
    if first > last:
        parser.error("--semester-start is after --semester-end")
    return first, last


def _flag(value):
    return "true" if value else "false"


def summary_line(scan, out_path, view_path):
    """The one line scan.py prints on success (reference/reading.md, section 2)."""
    needs = sum(1 for hit in scan["hits"] if hit["needs_line"])
    return (f"pages_total={scan['pages_total']} vision_pages={len(scan['vision_pages'])} "
            f"vision_read={len(scan['vision_read'])} effort={scan['effort'] or 'null'} "
            f"hits={needs} hints={len(scan['hits']) - needs} no_text={_flag(scan['no_text'])} "
            f"is_lecture_deck={_flag(scan['is_lecture_deck'])} "
            f"source_date={scan['source_date'] or 'null'} view={view_path} "
            f"file={os.path.abspath(out_path)}")


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.formats:
        print(format_table())
        return EXIT_OK
    if not args.source or not args.kind or not args.out:
        parser.error("--source, --kind and --out are required")

    fmt = os.path.splitext(args.source)[1][1:].lower()
    expected_kind = KIND_OF_EXT.get(fmt)
    if expected_kind is None:
        parser.error(f"unsupported file type: '.{fmt}' ({os.path.basename(args.source)}); see --formats")
    if expected_kind != args.kind:
        parser.error(f"--kind {args.kind} does not match '.{fmt}' (expected --kind {expected_kind})")
    if args.kind == "image" and args.converted is not None:
        parser.error("images take no converted file")
    if args.kind != "image" and args.converted is None:
        parser.error(f"--kind {args.kind} needs the converted file")
    if os.path.splitext(args.out)[1].lower() == ".txt":
        parser.error("--out must not end in .txt: the reader view is written next to the JSON as X.txt")
    semester = parse_semester(parser, args.semester_start, args.semester_end)

    if not os.path.isfile(args.source):
        print(f"scan.py: cannot read input: {args.source}", file=sys.stderr)
        return EXIT_UNREADABLE
    if args.converted is not None and not os.path.isfile(args.converted):
        print(f"scan.py: cannot read converted file: {args.converted}", file=sys.stderr)
        return EXIT_UNREADABLE

    try:
        scan = build_scan(args.kind, fmt, args.source, args.converted, semester)
        view_path = write_outputs(args.out, scan)
    except ScanError as error:
        print(f"scan.py: {error}", file=sys.stderr)
        return EXIT_UNREADABLE
    except OSError as error:
        print(f"scan.py: cannot write {args.out}: {error.strerror or error}", file=sys.stderr)
        return EXIT_UNREADABLE
    print(summary_line(scan, args.out, view_path))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
