#!/usr/bin/env python3
"""Validate a secretary config or run file against reference/*.schema.json.

Usage:
    python3 scripts/validate_config.py --kind global|semester|run|schedule <path>

Exit codes:
    0  valid (prints "<path>: valid")
    1  invalid (one line per problem on stdout: "<dotted.path>: <message>",
       or "<path>: <message>" when the file itself cannot be read or parsed)
    2  usage error (bad arguments, missing file, missing dependency), on stderr

Global and semester files are YAML and need PyYAML. Duplicate YAML keys are
rejected. Run and schedule files are JSON. Schema validation needs jsonschema.
"""

import argparse
import datetime
import json
import os
import re
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(SCRIPTS_DIR)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)  # the priority rule and the module folder rule live in their own scripts
CONFIG_SCHEMA = os.path.join(PLUGIN_ROOT, "reference", "config.schema.json")
RUN_SCHEMA = os.path.join(PLUGIN_ROOT, "reference", "run-file.schema.json")
SCHEDULE_SCHEMA = os.path.join(PLUGIN_ROOT, "reference", "schedule.schema.json")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def usage_error(message):
    sys.stderr.write(f"validate_config.py: {message}\n")
    sys.exit(2)


def import_or_exit():
    try:
        import yaml  # noqa: F401
        import jsonschema  # noqa: F401
    except ImportError as exc:
        usage_error(
            f"missing Python package ({exc.name}). "
            "Install with: pip install pyyaml jsonschema"
        )


def make_yaml_loader():
    """YAML loader for the config files.

    - ISO dates stay strings. Plain PyYAML would turn 2026-10-19 into a date
      object and fail the schema's string type.
    - Duplicate keys in one mapping are an error. PyYAML silently keeps the last.
    """
    import yaml
    from yaml.constructor import ConstructorError

    class ConfigLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            seen = set()
            for key_node, _ in node.value:
                key = self.construct_object(key_node, deep=True)
                if key in seen:
                    raise ConstructorError(
                        None, None,
                        f"duplicate key '{key}'",
                        key_node.start_mark,
                    )
                seen.add(key)
            return super().construct_mapping(node, deep=deep)

    ConfigLoader.yaml_implicit_resolvers = {
        first_char: [
            (tag, regexp)
            for tag, regexp in resolvers
            if tag != "tag:yaml.org,2002:timestamp"
        ]
        for first_char, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }
    return ConfigLoader


def load_document(path, kind):
    """Return the parsed document. Raises ValueError with a one-line message."""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()

    if kind in ("run", "schedule"):
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"not valid JSON: {exc.msg} (line {exc.lineno})")

    import yaml

    try:
        return yaml.load(text, Loader=make_yaml_loader())
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or str(exc).split("\n")[0]
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark is not None else ""
        raise ValueError(f"not valid YAML: {problem}{where}")


def build_validator(kind):
    import jsonschema
    from jsonschema import Draft202012Validator

    if kind in ("run", "schedule"):
        path = RUN_SCHEMA if kind == "run" else SCHEDULE_SCHEMA
        with open(path, encoding="utf-8") as handle:
            schema = json.load(handle)
    else:
        with open(CONFIG_SCHEMA, encoding="utf-8") as handle:
            full = json.load(handle)
        # Wrap the chosen definition so its internal $ref paths still resolve.
        schema = {
            "$schema": full["$schema"],
            "$ref": f"#/$defs/{kind}",
            "$defs": full["$defs"],
        }

    return Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


def format_path(parts):
    """Turn ['courses', 2, 'detail_level'] into 'courses[2].detail_level'."""
    out = ""
    for part in parts:
        if isinstance(part, int):
            out += f"[{part}]"
        elif out:
            out += f".{part}"
        else:
            out = str(part)
    return out or "(root)"


def config_defs():
    with open(CONFIG_SCHEMA, encoding="utf-8") as handle:
        return json.load(handle)["$defs"]


def schema_errors(validator, document, kind):
    """Errors as (dotted path, message).

    A course is a leaf or a container (oneOf). When neither matches, the oneOf
    error alone hides the field that is wrong, so the errors of the branch the
    course's shape points to are reported instead: container when it has
    'modules', leaf otherwise.
    """
    from jsonschema import Draft202012Validator

    results = []
    defs = None
    for error in validator.iter_errors(document):
        instance = error.instance
        is_course = isinstance(instance, dict) and "folder" in instance and "code" in instance
        if error.validator == "oneOf" and kind in ("global", "semester") and is_course:
            if defs is None:
                defs = config_defs()
            branch = "containerCourse" if "modules" in instance else "leafCourse"
            sub = Draft202012Validator(
                {"$schema": "https://json-schema.org/draft/2020-12/schema",
                 "$ref": f"#/$defs/{branch}", "$defs": defs},
                format_checker=validator.format_checker,
            )
            for sub_error in sub.iter_errors(instance):
                location = list(error.absolute_path) + list(sub_error.absolute_path)
                results.append((format_path(location), sub_error.message))
            continue
        results.append((format_path(error.absolute_path), error.message))
    return results


def names_file(text, name):
    """True if text names the file as a whole token (same rule as move_files.py)."""
    pattern = re.compile(
        r"(?<![A-Za-z0-9_.\-])" + re.escape(name) + r"(?![A-Za-z0-9_\-]|\.[A-Za-z0-9])",
        re.IGNORECASE,
    )
    return pattern.search(text) is not None


def is_iso_date(value):
    return isinstance(value, str) and DATE_RE.fullmatch(value) is not None


def check_semester_folder(path, document):
    folder = os.path.basename(os.path.dirname(os.path.abspath(path)))
    value = document.get("semester")
    if isinstance(value, str) and value != folder:
        return [("semester", f"'{value}' does not match the folder name '{folder}'")]
    return []


def check_global_ranges(document):
    problems = []
    for index, item in enumerate(document.get("semesters") or []):
        if not isinstance(item, dict):
            continue
        start, end = item.get("start"), item.get("end")
        if not (is_iso_date(start) and is_iso_date(end)):
            continue  # the schema already reports malformed dates
        if start > end:
            problems.append(
                (f"semesters[{index}].end", f"'{end}' is before the start '{start}'")
            )
    return problems


def parse_date(value):
    """date for an ISO string, or None if it is not a real calendar date."""
    if not is_iso_date(value):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def is_clock_time(value):
    return isinstance(value, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value) is not None


def check_schedule(document):
    """Semantic checks the JSON schema cannot express for a schedule file.

    Event date ranges are not checked: the schedule file has no semester range,
    and the range lives in the global config.
    """
    problems = []
    course_ids = {
        course.get("id") for course in document.get("courses") or []
        if isinstance(course, dict)
    }

    for index, event in enumerate(document.get("events") or []):
        if not isinstance(event, dict):
            continue
        where = f"events[{index}]"

        course_id = event.get("course_id")
        if isinstance(course_id, str) and course_id not in course_ids:
            problems.append((f"{where}.course_id", f"'{course_id}' is not an id in courses"))

        day = parse_date(event.get("date"))
        weekday = event.get("weekday")
        if day is not None and isinstance(weekday, str):
            actual = WEEKDAYS[day.weekday()]
            if actual != weekday:
                problems.append(
                    (f"{where}.weekday",
                     f"'{weekday}' does not match {event['date']} (a {actual})")
                )

        start, end = event.get("start"), event.get("end")
        if is_clock_time(start) and is_clock_time(end) and start >= end:
            problems.append((f"{where}.end", f"'{end}' is not after the start '{start}'"))

        for option_index, option in enumerate(event.get("group_options") or []):
            if not isinstance(option, dict):
                continue
            option_start, option_end = option.get("start"), option.get("end")
            if is_clock_time(option_start) and is_clock_time(option_end) and option_start >= option_end:
                problems.append(
                    (f"{where}.group_options[{option_index}].end",
                     f"'{option_end}' is not after the start '{option_start}'")
                )

    for index, period in enumerate(document.get("periods") or []):
        if not isinstance(period, dict):
            continue
        first, last = parse_date(period.get("start")), parse_date(period.get("end"))
        if first is not None and last is not None and first > last:
            problems.append(
                (f"periods[{index}].end", f"'{period['end']}' is before the start '{period['start']}'")
            )
    return problems


def check_run_priorities(document):
    """Priority rules for run ops, against the rule in priority.py for the run's date.

    - create: priority is required and must match the rule for its due date.
    - update with changes.due [old, new]: priority is required and must match the
      rule for the new due date (None means no due date, so p4).
    - priority-only update (changes is just priority): op.priority must equal
      changes.priority[1].
    """
    from priority import ParseError, parse_date, priority_for
    from move_files import is_priority_only_update

    problems = []
    try:
        run_day = parse_date(str(document.get("run_id", ""))[:10])
    except ParseError:
        run_day = None
    if run_day is None:
        return [("run_id", "run_id must start with the YYYY-MM-DD date of the run")]

    def due_rule(text):
        """Priority for a due string, or None when the text is not a valid date."""
        try:
            return priority_for(run_day, parse_date(text if isinstance(text, str) else ""))
        except ParseError:
            return None

    for index, op in enumerate(document.get("todoist_ops") or []):
        if not isinstance(op, dict):
            continue
        kind = op.get("op")
        changes = op.get("changes")
        location = f"todoist_ops[{index}].priority"

        if kind == "create":
            if not isinstance(op.get("due"), (str, type(None))):
                continue  # the schema reports a malformed due
            expected = due_rule(op.get("due"))
            if expected is None:
                continue
            if "priority" not in op:
                problems.append((location, f"missing; the rule gives {expected} for this run date"))
            elif op["priority"] != expected:
                problems.append((location, f"'{op['priority']}' does not match the rule, which gives {expected}"))

        elif kind == "update" and isinstance(changes, dict):
            if is_priority_only_update(op):
                new_priority = changes["priority"][1] if isinstance(changes["priority"], list) and len(changes["priority"]) == 2 else None
                if new_priority is None:
                    continue  # the schema reports a malformed changes.priority
                if "priority" not in op:
                    problems.append((location, f"missing; must equal changes.priority[1] '{new_priority}'"))
                elif op["priority"] != new_priority:
                    problems.append((location, f"'{op['priority']}' must equal changes.priority[1] '{new_priority}'"))
                continue

            due_change = changes.get("due")
            if isinstance(due_change, list) and len(due_change) == 2:
                expected = due_rule(due_change[1])
                if expected is None:
                    continue
                if "priority" not in op:
                    problems.append((location, f"missing; the due date changes, so the rule gives {expected}"))
                elif op["priority"] != expected:
                    problems.append((location, f"'{op['priority']}' does not match the rule, which gives {expected} for the new due date"))
    return problems


def check_run_pages(document):
    """Page coverage for every input: pages_total >= 1, pages_read <= pages_total,
    pages_read + pages_skipped == pages_total (pages_skipped defaults to 0), and a
    reason whenever pages_skipped is above 0."""
    problems = []
    for index, item in enumerate(document.get("inputs") or []):
        if not isinstance(item, dict):
            continue
        total = item.get("pages_total")
        read = item.get("pages_read")
        skipped = item.get("pages_skipped", 0)
        if not all(isinstance(value, int) and not isinstance(value, bool) for value in (total, read, skipped)):
            continue  # the schema reports missing or malformed page counts
        if total < 1:
            problems.append((f"inputs[{index}].pages_total", f"{total} is below 1; every input has at least one page"))
            continue
        if read > total:
            problems.append((f"inputs[{index}].pages_read", f"pages_read {read} is more than pages_total {total}"))
        if read + skipped != total:
            problems.append(
                (f"inputs[{index}].pages_read",
                 f"pages_read {read} + pages_skipped {skipped} must equal pages_total {total}")
            )
        reason = item.get("skipped_reason")
        if skipped > 0 and not (isinstance(reason, str) and reason.strip()):
            problems.append(
                (f"inputs[{index}].skipped_reason",
                 f"required and non-empty when pages_skipped is {skipped}")
            )
    return problems


def check_run_digests(document):
    """An input with a digest: the file exists and parses, and its page counts and
    skipped_reason equal the input's (digest_check.py computes them, the run copies them)."""
    problems = []
    for index, item in enumerate(document.get("inputs") or []):
        if not isinstance(item, dict) or "digest" not in item:
            continue
        name = item.get("file", "?")
        location = f"inputs[{index}].digest"
        path = item["digest"]
        if not isinstance(path, str) or not os.path.isfile(path):
            problems.append((location, f"digest for input '{name}' does not exist: {path}"))
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                digest = json.load(handle)
        except (OSError, ValueError) as exc:
            problems.append((location, f"digest for input '{name}' cannot be read: {exc}"))
            continue
        if not isinstance(digest, dict):
            problems.append((location, f"digest for input '{name}' must be a JSON object"))
            continue

        for field in ("pages_total", "pages_read", "pages_skipped"):
            expected = item.get(field, 0)
            actual = digest.get(field, 0)
            if actual != expected:
                problems.append(
                    (f"inputs[{index}].{field}",
                     f"digest for input '{name}' has {field} {json.dumps(actual)}, the input has {json.dumps(expected)}")
                )
        expected_reason = item.get("skipped_reason")
        actual_reason = digest.get("skipped_reason")
        if actual_reason != expected_reason:
            problems.append(
                (f"inputs[{index}].skipped_reason",
                 f"digest for input '{name}' has skipped_reason {json.dumps(actual_reason, ensure_ascii=False)}, "
                 f"the input has {json.dumps(expected_reason, ensure_ascii=False)}")
            )
    return problems


def check_run_descriptions(document):
    """Every create op must carry exactly the description render_description.py produces.
    When rendering fails, the key-line check is skipped: the render error is the one report."""
    from render_description import render

    problems = []
    for index, op in enumerate(document.get("todoist_ops") or []):
        if not isinstance(op, dict) or op.get("op") != "create":
            continue
        location = f"todoist_ops[{index}].description"
        try:
            expected = render(op)
        except (KeyError, ValueError) as exc:
            problems.append((f"todoist_ops[{index}]", f"cannot render the description: {exc}"))
            continue
        if op.get("description") != expected:
            problems.append((location, "description not rendered by render_description.py; run it"))
        description = op.get("description")
        if isinstance(description, str) and f"key: {op['key']}" not in description.splitlines():
            problems.append((location, f"must contain a line 'key: {op['key']}'"))
    return problems


def check_run_intro(document):
    """An intro run only reads the course material and writes the README: no file moves."""
    if document.get("mode") == "intro" and document.get("file_ops"):
        return [("file_ops", "mode intro must not have file_ops")]
    return []


def check_run_consistency(document):
    """Cross-field checks that JSON Schema cannot express for run files."""
    from move_files import is_priority_only_update

    problems = []
    problems.extend(check_run_priorities(document))
    problems.extend(check_run_pages(document))
    problems.extend(check_run_digests(document))
    problems.extend(check_run_descriptions(document))
    problems.extend(check_run_intro(document))
    inputs = {}
    for index, item in enumerate(document.get("inputs") or []):
        if isinstance(item, dict) and isinstance(item.get("file"), str):
            inputs.setdefault(item["file"], item)
    names = list(inputs)

    create_keys = {}
    for index, op in enumerate(document.get("todoist_ops") or []):
        if not isinstance(op, dict):
            continue
        if op.get("op") == "create" and isinstance(op.get("key"), str):
            if op["key"] in create_keys:
                problems.append(
                    (f"todoist_ops[{index}].key",
                     f"second create for '{op['key']}' (first at todoist_ops[{create_keys[op['key']]}])")
                )
            else:
                create_keys[op["key"]] = index
        # A priority-only update is sourced 'reprioritize' and names no input.
        if op.get("op") in ("create", "update") and not is_priority_only_update(op):
            if isinstance(op.get("source"), str) and not any(names_file(op["source"], name) for name in names):
                problems.append(
                    (f"todoist_ops[{index}].source",
                     f"'{op['source']}' does not name an entry in inputs")
                )

    for index, op in enumerate(document.get("file_ops") or []):
        if not isinstance(op, dict):
            continue
        name = op.get("file")
        if not isinstance(name, str):
            continue
        location = f"file_ops[{index}].file"
        if inputs.get(name) is None:
            problems.append((location, f"'{name}' does not appear in inputs"))
    return problems


def check_semester_units(document, path):
    """Uniqueness across the semester, compared case-insensitively:
    course folders, unit codes (leaves, containers and modules), Todoist sections,
    and module folders within each container. Module folders must pass the module
    folder rule. schedule_ids need a schedule field, must not be claimed by two
    modules, and must name course ids in the schedule file when it exists."""
    from move_files import is_module_folder

    problems = []
    seen_folders, seen_codes, seen_sections, claims = {}, {}, {}, {}

    def claim(table, value, location, label):
        if not isinstance(value, str) or not value:
            return
        key = value.casefold()
        if key in table:
            problems.append((location, f"{label} '{value}' is already used at {table[key]}"))
        else:
            table[key] = location

    courses = [course for course in (document.get("courses") or []) if isinstance(course, dict)]
    for index, course in enumerate(document.get("courses") or []):
        if not isinstance(course, dict):
            continue
        base = f"courses[{index}]"
        claim(seen_folders, course.get("folder"), f"{base}.folder", "course folder")
        claim(seen_codes, course.get("code"), f"{base}.code", "unit code")
        claim(seen_sections, course.get("todoist_section"), f"{base}.todoist_section", "Todoist section")

        module_folders = {}
        for m_index, module in enumerate(course.get("modules") or []):
            if not isinstance(module, dict):
                continue
            mbase = f"{base}.modules[{m_index}]"
            claim(seen_codes, module.get("code"), f"{mbase}.code", "unit code")
            claim(seen_sections, module.get("todoist_section"), f"{mbase}.todoist_section", "Todoist section")
            folder = module.get("folder")
            if isinstance(folder, str):
                if not is_module_folder(folder):
                    problems.append(
                        (f"{mbase}.folder",
                         f"'{folder}' is not a valid module folder (no leading dot, slash, backslash, control characters, or reserved name)")
                    )
                else:
                    claim(module_folders, folder, f"{mbase}.folder", "module folder")
            schedule_ids = module.get("schedule_ids") or []
            if schedule_ids and "schedule" not in document:
                problems.append(
                    (f"{mbase}.schedule_ids",
                     "schedule_ids are set but this semester has no schedule field")
                )
            for s_index, schedule_id in enumerate(schedule_ids):
                claim(claims, schedule_id, f"{mbase}.schedule_ids[{s_index}]", "schedule_id")

    schedule_name = document.get("schedule")
    if isinstance(schedule_name, str):
        schedule_path = os.path.join(os.path.dirname(os.path.abspath(path)), schedule_name)
        if os.path.isfile(schedule_path):
            try:
                with open(schedule_path, encoding="utf-8") as handle:
                    schedule = json.load(handle)
            except (OSError, ValueError):
                schedule = None  # the schedule kind reports its own errors; this check is skipped
            if isinstance(schedule, dict):
                ids = {c.get("id") for c in schedule.get("courses") or [] if isinstance(c, dict)}
                for index, course in enumerate(courses):
                    for m_index, module in enumerate(course.get("modules") or []):
                        if not isinstance(module, dict):
                            continue
                        for s_index, schedule_id in enumerate(module.get("schedule_ids") or []):
                            if schedule_id not in ids:
                                problems.append(
                                    (f"courses[{index}].modules[{m_index}].schedule_ids[{s_index}]",
                                     f"'{schedule_id}' is not a course id in the schedule")
                                )
    return problems


def validate(kind, path):
    document = load_document(path, kind)
    validator = build_validator(kind)
    problems = schema_errors(validator, document, kind)
    if isinstance(document, dict):
        if kind == "semester":
            problems.extend(check_semester_folder(path, document))
            problems.extend(check_semester_units(document, path))
        elif kind == "global":
            problems.extend(check_global_ranges(document))
        elif kind == "run":
            problems.extend(check_run_consistency(document))
        elif kind == "schedule":
            problems.extend(check_schedule(document))
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Validate a secretary config or run file.",
        epilog="Exit codes: 0 valid, 1 invalid, 2 usage error.",
    )
    parser.add_argument("--kind", required=True, choices=["global", "semester", "run", "schedule"])
    parser.add_argument("path", help="file to validate")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.path):
        usage_error(f"file not found: {args.path}")

    import_or_exit()

    try:
        problems = validate(args.kind, args.path)
    except OSError as exc:
        print(f"{args.path}: cannot read file ({exc.strerror or exc})")
        return 1
    except ValueError as exc:
        print(f"{args.path}: {exc}")
        return 1

    if not problems:
        print(f"{args.path}: valid")
        return 0

    for location, message in problems:
        print(f"{location}: {message}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
