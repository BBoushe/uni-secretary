"""Helpers shared by the scripts in this folder. Not a CLI: scripts import it.

ReadError       a JSON file that cannot be read as a JSON object. Each script
                wraps it in its own error class and exit code.
load_json_object(path)      read a JSON object, or raise ReadError.
write_atomic(path, text)    replace a file in one step, keeping its mode.
parse_day(value, what)      a YYYY-MM-DD string as a date, or ValueError.
md_cell(value)              one markdown table cell.
"""

import datetime
import json
import os
import re
import stat
import tempfile

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
LINE_BREAKS = re.compile(r"[\r\n]+")
NEW_FILE_MODE = 0o644


class ReadError(Exception):
    """A JSON object file that cannot be read. str() gives the one-line reason."""


def load_json_object(path):
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle)
    except OSError as exc:
        raise ReadError(f"cannot read {path}: {exc.strerror or exc}")
    except UnicodeDecodeError as exc:
        raise ReadError(f"{path} is not valid UTF-8: {exc.reason}")
    except json.JSONDecodeError as exc:
        raise ReadError(f"{path} is not valid JSON: {exc.msg} (line {exc.lineno})")
    if not isinstance(value, dict):
        raise ReadError(f"{path} must contain a JSON object")
    return value


def write_atomic(path, text):
    """Write text to path through a temp file in the same folder, then os.replace.

    The file keeps its mode; a new file gets 0o644. The temp file is removed on any error.
    """
    directory = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except FileNotFoundError:
        mode = NEW_FILE_MODE
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".secretary-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except BaseException:
        if os.path.lexists(tmp_path):
            os.unlink(tmp_path)
        raise


def parse_day(value, what):
    """The date for a YYYY-MM-DD string. ValueError names what it was for."""
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        raise ValueError(f"{what} must be YYYY-MM-DD, got {value!r}")
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{what} is not a real calendar date: {value!r}")


def md_cell(value):
    """One markdown table cell: line breaks become spaces, pipes are escaped."""
    text = "" if value is None else str(value)
    return LINE_BREAKS.sub(" ", text).replace("|", "\\|").strip()
