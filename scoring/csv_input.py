"""Read any buyer's rules and any CSV of accounts, and score them.

A buyer is a company that sells something. Its folder (for example
buyers/northwind-demo/) holds a weights.yaml with the same shape as the main
one, plus four keys that tell this file how to read a CSV:

- id_field and name_field: which fields are the account's id and name.
- fields: the type of every field the rules read (whole_number, yes_no, text).
  A CSV cell is always text, so the type says how to read it.
- columns (optional): which CSV header holds which field.

Scoring itself is the existing engine (score_account), so segments, every
reason, tiers and Needs review work exactly as they do for the sample data.

Input is treated as hostile until checked. Every problem found is collected,
and the caller gets them all at once as an InputProblem, before anything is
scored or written.
"""
import csv
import math
import re
from pathlib import Path

import yaml

from scoring.engine import load_rules, score_account, segment_problem

FIELD_TYPES = ("whole_number", "yes_no", "text")
KNOWN_CHECKS = ("at_least", "at_most", "is_true", "in_list")
# The field type each check can run on. in_list works on any type.
CHECK_NEEDS = {"at_least": "whole_number", "at_most": "whole_number", "is_true": "yes_no"}
# The shape each section of weights.yaml must have, and how to say it.
SECTION_SHAPES = {
    "fields": (dict, "a list of name: value lines"),
    "columns": (dict, "a list of name: value lines"),
    "countries_by_region": (dict, "a list of name: value lines"),
    "segments": (list, "a list"),
    "rules": (list, "a list"),
    "tiers": (list, "a list"),
}
MAX_ROWS = 50_000
MAX_QUOTED = 40  # characters of a bad cell shown in a problem message
YES = {"yes", "y", "true", "1"}
NO = {"no", "n", "false", "0"}
WHOLE_NUMBER = re.compile(r"^-?(\d{1,3}(,\d{3})+|\d+)$")  # 1200 or 1,200; below zero is refused later
REQUIRED_KEYS = (
    "version", "id_field", "name_field", "fields", "segment_field", "segments",
    "region_field", "countries_by_region", "rules", "tiers", "max_reasons", "no_match_reason",
)


class InputProblem(Exception):
    """One or more problems with a buyer's rules or a CSV. Nothing was scored."""

    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


def quoted(value):
    """A cell value, cut short, for a problem message."""
    return value if len(value) <= MAX_QUOTED else value[:MAX_QUOTED] + "..."


def is_number(value):
    """True for a whole number or a real decimal (YAML can also write infinity and "not a number")."""
    return is_whole_number(value) or (isinstance(value, float) and math.isfinite(value))


def is_whole_number(value):
    """True for a whole number. In Python, True and False count as numbers, so rule them out by name."""
    return isinstance(value, int) and not isinstance(value, bool)


def load_buyer(buyer_dir):
    """Read and check a buyer's weights.yaml. Raises InputProblem if it can't be used."""
    rules_path = Path(buyer_dir) / "weights.yaml"
    if not rules_path.is_file():
        raise InputProblem(["No weights.yaml in the buyer folder {}.".format(buyer_dir)])
    try:
        rules = load_rules(rules_path)
    except (yaml.YAMLError, ValueError) as error:  # ValueError: not UTF-8, or an impossible date or number
        mark = getattr(error, "problem_mark", None)
        where = "check line {}".format(mark.line + 1) if mark else str(error)
        raise InputProblem(["weights.yaml can't be read: {}.".format(where)])
    if not isinstance(rules, dict):
        raise InputProblem(["{} is not a rules file.".format(rules_path)])

    problems = ['weights.yaml is missing "{}".'.format(key) for key in REQUIRED_KEYS if key not in rules]
    for key, (shape, described) in SECTION_SHAPES.items():
        if key not in rules or (key == "columns" and rules[key] is None):
            continue  # a missing section is reported above, and columns is optional
        if not isinstance(rules[key], shape):
            problems.append('"{}" in weights.yaml must be {}.'.format(key, described))
        elif key in ("segments", "tiers") and not rules[key]:
            problems.append('"{}" in weights.yaml is empty.'.format(key))
    if problems:
        raise InputProblem(problems)  # the checks below need every section in place

    problems = field_problems(rules) + rule_problems(rules) + segment_band_problems(rules["segments"])
    problems += tier_problems(rules) + other_problems(rules)
    if problems:
        raise InputProblem(problems)
    return rules


def field_problems(rules):
    """Check the field types, the fields named at the top of the file, and the column map."""
    problems = []
    fields = rules["fields"]
    for field, kind in fields.items():
        if kind not in FIELD_TYPES:
            problems.append('Field "{}" has type "{}"; use one of {}.'.format(field, kind, ", ".join(FIELD_TYPES)))
    for key in ("id_field", "name_field", "segment_field", "region_field"):
        if not is_declared(rules[key], fields):
            problems.append('{} is "{}", which has no type under fields.'.format(key, rules[key]))
        elif key == "segment_field" and fields[rules[key]] != "whole_number":
            problems.append('segment_field "{}" is {}; it must be whole_number, because segments are size bands.'.format(
                rules[key], fields[rules[key]]))
    for header, field in (rules.get("columns") or {}).items():
        if not is_declared(field, fields):
            problems.append('Column "{}" points to field "{}", which has no type under fields.'.format(header, field))
    return problems


def is_declared(field, fields):
    return isinstance(field, str) and field in fields


def rule_problems(rules):
    """Check that each rule has every part it needs and reads a field of the right type."""
    problems = []
    fields = rules["fields"]
    for number, rule in enumerate(rules["rules"], start=1):
        if not isinstance(rule, dict):
            problems.append("Rule {} is not a rule; it needs field, check, points and reason.".format(number))
            continue
        field, check, value, points, reason = (rule.get(key) for key in ("field", "check", "value", "points", "reason"))
        if not isinstance(reason, str):
            problems.append("Rule {} has no reason.".format(number))
            reason = number
        if not is_declared(field, fields):
            problems.append('Rule "{}" reads field "{}", which has no type under fields.'.format(reason, field))
        if check not in KNOWN_CHECKS:
            problems.append('Rule "{}" has an unknown check "{}".'.format(reason, check))
        elif is_declared(field, fields) and check in CHECK_NEEDS and fields[field] != CHECK_NEEDS[check]:
            problems.append('Rule "{}" uses check "{}", which needs a {} field; "{}" is {}.'.format(
                reason, check, CHECK_NEEDS[check], field, fields[field]))
        if check in ("at_least", "at_most", "in_list") and value is None:
            problems.append('Rule "{}" has no value.'.format(reason))
        elif check in ("at_least", "at_most") and not is_number(value):
            problems.append('Rule "{}" has value "{}"; {} needs a number.'.format(reason, value, check))
        elif check == "in_list" and not isinstance(value, list):
            # Plain text would match any part of itself: "log" is in "logistics".
            problems.append('Rule "{0}" has value "{1}"; in_list needs a list, such as [{1}].'.format(reason, value))
        if points is None:
            problems.append('Rule "{}" has no points.'.format(reason))
        elif not is_number(points):
            problems.append('Rule "{}" has points "{}", which is not a number.'.format(reason, points))
    return problems


def segment_band_problems(segments):
    """Check that the size bands meet edge to edge, so every company above the smallest fits exactly one."""
    problems = []
    for number, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict) or segment.get("name") is None:
            problems.append("Segment {} has no name.".format(number))
        elif not is_whole_number(segment.get("min")):
            problems.append('Segment "{}" needs a whole number for min.'.format(segment["name"]))
        elif "max" not in segment or not (segment["max"] is None or is_whole_number(segment["max"])):
            problems.append('Segment "{}" needs a whole number for max, or null for no limit.'.format(segment["name"]))
        elif segment["max"] is not None and segment["max"] < segment["min"]:
            problems.append('Segment "{}" has a max below its min.'.format(segment["name"]))
    if problems:
        return problems  # bands can only be compared once each one is whole

    bands = sorted(segments, key=lambda segment: segment["min"])
    for lower, upper in zip(bands, bands[1:]):
        both = 'Segments "{}" and "{}"'.format(lower["name"], upper["name"])
        if lower["max"] is None:
            problems.append("{} overlap: {} and up fits both.".format(both, upper["min"]))
        elif upper["min"] > lower["max"] + 1:
            problems.append("{} leave a gap: {} to {} fits neither.".format(both, lower["max"] + 1, upper["min"] - 1))
        elif upper["min"] <= lower["max"]:
            end = lower["max"] if upper["max"] is None else min(lower["max"], upper["max"])
            problems.append("{} overlap: {} to {} fits both.".format(both, upper["min"], end))
    if bands[-1]["max"] is not None:
        problems.append('The largest segment, "{}", stops at {}; set its max to null so a bigger company still fits.'.format(
            bands[-1]["name"], bands[-1]["max"]))
    return problems


def tier_problems(rules):
    """Check that every possible score reaches a tier, and that the tiers are in the order the engine reads them."""
    problems = []
    tiers = rules["tiers"]
    for number, tier in enumerate(tiers, start=1):
        if not isinstance(tier, dict) or tier.get("name") is None:
            problems.append("Tier {} has no name.".format(number))
        elif not is_number(tier.get("min_score")):
            problems.append('Tier "{}" needs a number for min_score.'.format(tier["name"]))
    if problems:
        return problems

    cutoffs = [tier["min_score"] for tier in tiers]
    if cutoffs != sorted(cutoffs, reverse=True):
        return ["List the tiers from the highest min_score to the lowest; the first one reached wins."]
    points = [rule.get("points") for rule in rules["rules"] if isinstance(rule, dict)]
    lowest_score = sum(p for p in points if is_number(p) and p < 0)  # 0 unless a rule takes points away
    if cutoffs[-1] > lowest_score:
        problems.append('The lowest tier, "{}", starts at {}, but an account can score {}. Add a tier that starts there.'.format(
            tiers[-1]["name"], cutoffs[-1], lowest_score))
    return problems


def other_problems(rules):
    """Check the country table, how many reasons to show and the wording for no match."""
    problems = []
    for region, countries in rules["countries_by_region"].items():
        if not isinstance(countries, list):
            problems.append('countries_by_region "{}" must be a list of countries.'.format(region))
    if not is_whole_number(rules["max_reasons"]) or rules["max_reasons"] < 1:
        problems.append('max_reasons is "{}"; it must be a whole number, 1 or more.'.format(rules["max_reasons"]))
    if not isinstance(rules["no_match_reason"], str):
        problems.append("no_match_reason must be text.")
    return problems


def read_cell(text, kind):
    """Turn one CSV cell into a value of its type. Returns (value, problem)."""
    text = text.strip()
    if text == "":
        return None, None  # empty means unknown, never "no"
    if kind == "whole_number":
        if not WHOLE_NUMBER.match(text):
            return None, "is not a whole number"
        if text.startswith("-"):
            return None, "is below zero"  # -5 days since engaged would otherwise earn points
        try:
            return int(text.replace(",", "")), None
        except ValueError:  # Python stops at 4,300 digits
            return None, "is too long to be a number"
    if kind == "yes_no":
        if text.lower() in YES:
            return True, None
        if text.lower() in NO:
            return False, None
        return None, "is not yes or no"
    return text, None


def match_columns(headers, rules):
    """Work out which column holds which field.

    Returns the matched columns as (position, header, field), and one line for
    each field with no column. Raises InputProblem when two columns hold the
    same field, because picking one would be a guess, or when no column holds
    the id.
    """
    fields = rules["fields"]
    header_to_field = {field: field for field in fields}
    header_to_field.update(rules.get("columns") or {})
    columns = [(position, header, header_to_field[header]) for position, header in enumerate(headers) if header in header_to_field]

    problems = []
    missing = []
    for field in fields:
        holding = [(position, header) for position, header, held in columns if held == field]
        looked_for = ", ".join(sorted(str(header) for header, held in header_to_field.items() if held == field))
        if len(holding) > 1:
            named = ", ".join('"{}" (column {})'.format(header, position + 1) for position, header in holding)
            problems.append('Two or more columns hold the field "{}": {}. Keep one.'.format(field, named))
        elif not holding and field == rules["id_field"]:
            problems.append('The CSV has no column for the id field "{}" (looked for: {}).'.format(field, looked_for))
        elif not holding:
            missing.append("{} (looked for: {})".format(field, looked_for))
    if problems:
        raise InputProblem(problems)
    return columns, missing


def read_accounts(csv_path, rules):
    """Read a CSV into accounts the engine can score.

    Returns the accounts, and one line for each field that has no column, so
    the caller can warn about a missing or misspelled header. Raises
    InputProblem with every problem found.
    """
    fields = rules["fields"]
    id_field = rules["id_field"]
    problems = []
    accounts = []
    first_row_of_id = {}
    row_number = 0  # the last row read: the header is row 1, and blank lines count, as in a spreadsheet

    with open(csv_path, newline="", encoding="utf-8-sig") as csv_file:  # utf-8-sig drops Excel's BOM
        reader = csv.reader(csv_file)
        try:
            headers = next(reader, [])
            row_number = 1
            columns, missing = match_columns(headers, rules)
            for row_number, cells in enumerate(reader, start=2):
                if not cells:
                    continue  # a blank line holds no account
                if len(accounts) == MAX_ROWS:
                    raise InputProblem(["The CSV has more than {:,} rows; split it first.".format(MAX_ROWS)])
                account = {field: None for field in fields}
                for position, header, field in columns:
                    raw = cells[position].strip() if position < len(cells) else ""
                    value, problem = read_cell(raw, fields[field])
                    if problem:
                        problem = '"{}" {}'.format(quoted(raw), problem)
                    elif field == id_field and value is None:
                        problem = "the id is empty"
                    elif field == id_field and value in first_row_of_id:
                        problem = 'id "{}" is already used on row {}'.format(quoted(raw), first_row_of_id[value])
                    elif field == id_field:
                        first_row_of_id[value] = row_number
                    if problem:
                        problems.append('Row {}, column "{}": {}.'.format(row_number, header, problem))
                    account[field] = value
                account["id"] = account[id_field]  # the engine's results always carry "id"
                accounts.append(account)
        except UnicodeDecodeError:
            raise InputProblem(['The CSV is not saved as UTF-8. In Excel, use Save As and pick "CSV UTF-8 (Comma delimited)"; '
                                "in Google Sheets, download it as CSV."])
        except csv.Error as error:  # for example a cell over 131,072 characters; nothing after it can be read
            problems.append("Row {}: can't be read ({}).".format(row_number + 1, error))

    if problems:
        raise InputProblem(problems)
    return accounts, missing


def score_accounts(accounts, rules):
    """Score every account and return the results in ranking order.

    Highest score first, then by id. Accounts that fit no segment are not
    scored; they come last, by id, with a note saying why.
    """
    results = []
    for account in accounts:
        result = score_account(account, rules)
        results.append({
            "id": account["id"],
            "name": account.get(rules["name_field"]) or "",
            "tier": result["tier"],
            "score": result["score"],
            "segment": result["segment"],
            "region": result["region"],
            "reasons": result["top_reasons"],
            "unknown": result["unknown"],
            "note": segment_problem(account, rules) or "",
        })
    results.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0), r["id"]))
    return results


def safe_cell(value):
    """Stop a spreadsheet from running a cell as a formula.

    Text that starts with =, +, - or @ (or a tab or carriage return) can run
    as a formula when the CSV is opened in Excel or Google Sheets, so it gets a
    leading apostrophe. A number is written as it is: it can't be a formula,
    and a score can be below zero when a rule takes points away.
    """
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return str(value)


def write_scores_csv(results, path):
    """Write the ranked results to a CSV, one row per account."""
    columns = ["rank", "id", "name", "tier", "score", "segment", "region", "reasons", "unknown", "note"]
    with open(path, "w", newline="", encoding="utf-8") as out_file:
        writer = csv.writer(out_file)
        writer.writerow(columns)
        for rank, result in enumerate(results, start=1):
            writer.writerow([safe_cell(cell) for cell in (
                rank if result["score"] is not None else "",
                result["id"],
                result["name"],
                result["tier"],
                result["score"],
                result["segment"],
                result["region"],
                "; ".join(result["reasons"]),
                "; ".join(result["unknown"]),
                result["note"],
            )])
