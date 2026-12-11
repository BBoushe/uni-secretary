#!/usr/bin/env python3
"""Build the invented demo Courses/ folder that the session GIFs are recorded in.

Usage: python3 assets/demo/make_courses.py <empty target dir>
Creates <target>/Courses with one semester (s1_w2026, Todoist project "Demo S1 W2026"),
three courses (DBS, NET, SWE) and two inputs in s1_w2026/in/. Needs Google Chrome for the PDF.
"""
import datetime
import json
import os
import subprocess
import sys

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
COURSES = [  # folder, code, full name, professor, weekday, start, end, component
    ("MOD1-01_DBS", "DBS", "Database Systems", "Prof. Dr. Lena Hartmann", 0, "10:00", "11:30", "lecture"),
    ("MOD1-02_NET", "NET", "Computer Networks", "Prof. Dr. Tomasz Wilk", 1, "14:00", "17:00", "lab"),
    ("MOD1-03_SWE", "SWE", "Software Engineering", "Dr. Amira Haddad", 3, "08:30", "10:00", "lecture"),
]
FACTS = {
    "DBS": ("written exam 90 min (100%)", "weekly exercise sheets, due Friday 23:59", "individual — everyone submits their own sheet", "PDF upload on Moodle"),
    "NET": ("lab portfolio 40% + written exam 60%", "one lab report per lab, due the Sunday after the lab", "group — groups of two, one report per group, both members graded the same", "one PDF per group on Moodle"),
    "SWE": ("project 50% + written exam 50%", "homework every two weeks", "individual — own work, own submission", "Git repository link on Moodle"),
}
GLOBAL = """version: 1
output_language: en
default_detail_level: balanced
semesters:
  - id: s1_w2026
    folder: s1_w2026
    start: 2026-10-19
    end: 2027-02-13
"""
LAB_SHEET = """<html><body style="font-family: Helvetica; margin: 60px; line-height: 1.5">
<h1>Computer Networks: Lab 3</h1><h2>Routing with OSPF</h2>
<p>Prof. Dr. Tomasz Wilk · Winter 2026/27</p>
<h3>Preparation</h3><p>Read chapter 5 of the course book before the lab session on 15.12.2026.</p>
<h3>Tasks</h3><ol><li>Build the three-router topology from the lab template.</li>
<li>Configure OSPF with two areas and verify the routing tables.</li>
<li>Break one link and record how long the network takes to converge.</li></ol>
<h3>Submission</h3><p>Groups of two. Upload one report per group as a PDF to Moodle by Sunday, 20.12.2026, 23:59.</p>
<h3>Acceptance</h3><p>Each group demonstrates its working topology to the tutor in the lab session on 22.12.2026.</p>
</body></html>"""
MESSAGE = """From: Dr. Amira Haddad (Moodle, Software Engineering)
Date: 2026-12-10

Dear all,

because of the holidays, the deadline for Homework 4 is moved from 18.12.2026 to 08.01.2027, 23:59.

Registration for the SWE exam in the campus portal is open until 15.01.2027.

Best regards,
Amira Haddad
"""


def schedule():
    events, day, n = [], datetime.date(2026, 11, 30), 1
    while day <= datetime.date(2027, 1, 29):
        if not datetime.date(2026, 12, 23) <= day <= datetime.date(2027, 1, 3):
            for folder, code, name, prof, weekday, start, end, comp in COURSES:
                if day.weekday() == weekday:
                    events.append({"id": f"E{n:03d}", "date": day.isoformat(), "weekday": day.strftime("%a"),
                                   "start": start, "end": end, "course_id": code, "course_code": folder.split("_")[0],
                                   "component": comp, "lecturer": prof, "mode": "in_person", "time_basis": "exact",
                                   "confidence": "high", "context": "regular_week"})
                    n += 1
        day += datetime.timedelta(days=1)
    return {"schema_version": "1.0", "description": "Invented demo schedule.",
            "time_slots_EF": [{"hour": 1, "start": "08:30", "end": "10:00"}],
            "courses": [{"id": c[1], "code": c[0].split("_")[0], "name": c[2], "lecturer": c[3]} for c in COURSES],
            "periods": [{"id": "P01", "kind": "break", "name": "Christmas break", "start": "2026-12-23",
                         "end": "2027-01-03", "lectures": False}],
            "events": events, "open_questions": []}


def readme(folder, code, name, prof):
    assessment, deliverables, work, submission = FACTS[code]
    return f"""# {code}: {name}

## Facts

- **Full name:** {name}
- **Code / Todoist section:** {code} / {code}
- **Folder:** {folder}
- **Professor(s):** {prof}
- **Contact / office hours:** none
- **Platform:** Moodle course page
- **Assessment:** {assessment}
- **Admission requirements:** none
- **Attendance:** none

## Key dates

| Date | What | Key | Source |
|------|------|-----|--------|

## Recurring rules

- **Deliverables:** {deliverables}
- **Acceptance:** none
- **Tools to install:** none
- **Group work:** {work}
- **Submission:** {submission}

## Terminology

- none

## What I know so far

none

## Open questions

- none
"""


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    root = os.path.join(os.path.abspath(sys.argv[1]), "Courses")
    sem = os.path.join(root, "s1_w2026")
    write(os.path.join(root, "secretary.yaml"), GLOBAL)
    lines = ["version: 1", "semester: s1_w2026", "schedule: misc/schedule/schedule.json",
             "todoist:", '  project: "Demo S1 W2026"', "filing:", "  mode: confirm", "courses:"]
    for folder, code, name, prof, *_ in COURSES:
        lines += [f"  - folder: {folder}", f"    code: {code}", f"    todoist_section: {code}", "    detail_level: inherit"]
        for sub in ("books", "homework/finished", "labs/finished", "lectures", "misc/random_notes"):
            os.makedirs(os.path.join(sem, folder, sub), exist_ok=True)
        write(os.path.join(sem, folder, "README.md"), readme(folder, code, name, prof))
    write(os.path.join(sem, "secretary.yaml"), "\n".join(lines + ["routing_overrides: {}"]) + "\n")
    write(os.path.join(sem, "misc", "schedule", "schedule.json"), json.dumps(schedule(), indent=2) + "\n")
    for d in ("out/daily_briefs", "misc/random_notes", "in"):
        os.makedirs(os.path.join(sem, d), exist_ok=True)
    for n, (_, code, *_) in enumerate(COURSES, 1):  # closed onboard runs, so the demo is mid-semester
        run_id = f"2026-11-0{n}T1000_s1_{code}"
        run = {"run_id": run_id, "mode": "onboard", "scope": "Courses/s1_w2026/in", "semesters": ["s1_w2026"],
               "projects": {"s1_w2026": "Demo S1 W2026"}, "lookup_since": "2026-10-19", "phase": "closed",
               "inputs": [], "todoist_ops": [], "file_ops": [], "questions": []}
        write(os.path.join(sem, "out", f"{run_id}.run.json"), json.dumps(run, indent=2) + "\n")
    write(os.path.join(sem, "in", "2026-12-10_moodle_swe.md"), MESSAGE)
    html = os.path.join(root, ".lab3.html")
    write(html, LAB_SHEET)
    subprocess.run([CHROME, "--headless=new", "--no-pdf-header-footer",
                    f"--print-to-pdf={os.path.join(sem, 'in', 'NET_Lab_3.pdf')}", "file://" + html],
                   check=True, capture_output=True)
    os.remove(html)
    print(root)


if __name__ == "__main__":
    main()
