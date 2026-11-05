#!/usr/bin/env python3
"""Group scan.json files into reader batches (plan section 1; reading.md, section 2.7).

Usage: batch_inputs.py <scan.json> [<scan.json> ...]

Inputs are taken greedily, in the order given, into batches whose total text
characters (sum of the page texts) stay within MAX_CHARS and whose total
vision_read pages stay within MAX_VISION. An input over either limit forms its
own batch. Output, per batch:

  batch <n> effort=<low|medium|high> chars=<n> vision=<n> inputs=<k>
    <scan.json path>
    ...

effort is high for a single input over MAX_CHARS, low for at most LOW_CHARS
characters and LOW_VISION image pages, and medium otherwise.

Exit codes: 0 ok; 2 usage error or an unreadable or malformed scan.json.
Standard library only.
"""

import argparse
import json
import sys

MAX_CHARS = 150000
MAX_VISION = 20
LOW_CHARS = 40000
LOW_VISION = 5
EXIT_OK, EXIT_USAGE = 0, 2


class ScanReadError(Exception):
    """A scan.json cannot be read or lacks the fields batching needs (exit 2)."""


def load_input(path):
    """The batching facts of one scan.json: its path, text characters and vision_read count."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        chars = sum(len(page["text"]) for page in data["pages"])
        vision = len(data["vision_read"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ScanReadError(f"cannot read scan {path}: {error}")
    return {"path": path, "chars": chars, "vision": vision}


def make_batches(inputs):
    """Greedy batches: close the current batch when the next input would overflow it."""
    batches, current, chars, vision = [], [], 0, 0
    for item in inputs:
        if current and (chars + item["chars"] > MAX_CHARS or vision + item["vision"] > MAX_VISION):
            batches.append(current)
            current, chars, vision = [], 0, 0
        current.append(item)
        chars += item["chars"]
        vision += item["vision"]
    if current:
        batches.append(current)
    return batches


def batch_effort(items, chars, vision):
    if len(items) == 1 and chars > MAX_CHARS:
        return "high"
    if chars <= LOW_CHARS and vision <= LOW_VISION:
        return "low"
    return "medium"


def describe(batches):
    lines = []
    for number, items in enumerate(batches, start=1):
        chars = sum(item["chars"] for item in items)
        vision = sum(item["vision"] for item in items)
        effort = batch_effort(items, chars, vision)
        lines.append(f"batch {number} effort={effort} chars={chars} vision={vision} inputs={len(items)}")
        lines.extend(f"  {item['path']}" for item in items)
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="batch_inputs.py",
        description="Group scan.json files into reader batches (reading.md, section 2.7).")
    parser.add_argument("scans", nargs="+", metavar="scan.json")
    args = parser.parse_args(argv)
    try:
        inputs = [load_input(path) for path in args.scans]
    except ScanReadError as error:
        print(f"batch_inputs.py: {error}", file=sys.stderr)
        return EXIT_USAGE
    print(describe(make_batches(inputs)))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
