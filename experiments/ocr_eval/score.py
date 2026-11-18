#!/usr/bin/env python3
"""Score the extraction arms against questions.json.

Usage: score.py            prints one table per test
  presence: is the fact in the extracted text of its page at all? (no LLM)
  qa:       did the answering agent, given only that arm's text, answer right?
            (out/<arm>/answers.json, {"<id>": "<answer>"})
"""
import html
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ARMS = ["pdftotext", "uocr", "agent"]
DOCS = ["schedule", "lab", "lectureA", "lectureB"]


def ok(q, text):
    text = re.sub(r"\s+", " ", html.unescape(text))
    return all(re.search(rx, text, re.I) for rx in q["all"])


def page_text(arm, q):
    with open(os.path.join(HERE, "out", arm, q["doc"] + ".txt")) as f:
        text = f.read()
    if "page" not in q:
        return text
    m = re.search(rf"=== page {q['page']} ===\n(.*?)(?==== page \d+ ===|\Z)", text, re.S)
    return m.group(1) if m else ""


def table(title, results):
    print(f"\n{title}\n{'doc':10}" + "".join(f"{a:>12}" for a in ARMS))
    for doc in DOCS + ["total"]:
        row = f"{doc:10}"
        for arm in ARMS:
            r = [v for (a, d, _), v in results.items() if a == arm and doc in (d, "total")]
            row += f"{sum(r):>8}/{len(r):<3}" if r else f"{'-':>12}"
        print(row)
    for arm in ARMS:
        missed = sorted(i for (a, _, i), v in results.items() if a == arm and not v)
        print(f"  {arm} missed: {' '.join(missed) or 'none'}")


def main():
    with open(os.path.join(HERE, "questions.json")) as f:
        questions = json.load(f)
    presence, qa = {}, {}
    for arm in ARMS:
        apath = os.path.join(HERE, "out", arm, "answers.json")
        answers = json.load(open(apath)) if os.path.exists(apath) else None
        for q in questions:
            if q.get("presence") and os.path.exists(os.path.join(HERE, "out", arm, q["doc"] + ".txt")):
                presence[arm, q["doc"], q["id"]] = ok(q, page_text(arm, q))
            if answers is not None:
                qa[arm, q["doc"], q["id"]] = ok(q, str(answers.get(q["id"], "")))
    table("presence: fact is in the extracted text", presence)
    table("qa: agent answers from the extracted text", qa)


if __name__ == "__main__":
    main()
