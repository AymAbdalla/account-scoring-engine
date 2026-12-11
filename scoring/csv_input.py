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
import re
from pathlib import Path

from scoring.engine import load_rules, score_account, segment_problem

FIELD_TYPES = ("whole_number", "yes_no", "text")
KNOWN_CHECKS = ("at_least", "at_most", "is_true", "in_list")
# The field type each check can run on. in_list works on any type.
CHECK_NEEDS = {"at_least": "whole_number", "at_most": "whole_number", "is_true": "yes_no"}
MAX_ROWS = 50_000
MAX_QUOTED = 40  # characters of a bad cell shown in a problem message
YES = {"yes", "y", "true", "1"}
NO = {"no", "n", "false", "0"}
WHOLE_NUMBER = re.compile(r"^-?(\d{1,3}(,\d{3})+|\d+)$")  # 1200 or 1,200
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


def load_buyer(buyer_dir):
    """Read and check a buyer's weights.yaml. Raises InputProblem if it can't be used."""
    rules_path = Path(buyer_dir) / "weights.yaml"
    if not rules_path.is_file():
        raise InputProblem(["No weights.yaml in the buyer folder {}.".format(buyer_dir)])
    rules = load_rules(rules_path)
    if not isinstance(rules, dict):
        raise InputProblem(["{} is not a rules file.".format(rules_path)])

    problems = ['weights.yaml is missing "{}".'.format(key) for key in REQUIRED_KEYS if key not in rules]
    if problems:
        raise InputProblem(problems)

    fields = rules["fields"]
    for field, kind in fields.items():
        if kind not in FIELD_TYPES:
            problems.append('Field "{}" has type "{}"; use one of {}.'.format(field, kind, ", ".join(FIELD_TYPES)))
    for key in ("id_field", "name_field", "segment_field", "region_field"):
        if rules[key] not in fields:
            problems.append('{} is "{}", which has no type under fields.'.format(key, rules[key]))
    for rule in rules["rules"]:
        if rule.get("field") not in fields:
            problems.append('Rule "{}" reads field "{}", which has no type under fields.'.format(rule.get("reason"), rule.get("field")))
        if rule.get("check") not in KNOWN_CHECKS:
            problems.append('Rule "{}" has an unknown check "{}".'.format(rule.get("reason"), rule.get("check")))
        needed = CHECK_NEEDS.get(rule.get("check"))
        kind = fields.get(rule.get("field"))
        if needed and kind and kind != needed:
            problems.append('Rule "{}" uses check "{}", which needs a {} field; "{}" is {}.'.format(
                rule.get("reason"), rule["check"], needed, rule["field"], kind))
    for header, field in (rules.get("columns") or {}).items():
        if field not in fields:
            problems.append('Column "{}" points to field "{}", which has no type under fields.'.format(header, field))
    if problems:
        raise InputProblem(problems)
    return rules


def read_cell(text, kind):
    """Turn one CSV cell into a value of its type. Returns (value, problem)."""
    text = text.strip()
    if text == "":
        return None, None  # empty means unknown, never "no"
    if kind == "whole_number":
        if WHOLE_NUMBER.match(text):
            return int(text.replace(",", "")), None
        return None, "is not a whole number"
    if kind == "yes_no":
        if text.lower() in YES:
            return True, None
        if text.lower() in NO:
            return False, None
        return None, "is not yes or no"
    return text, None


def read_accounts(csv_path, rules):
    """Read a CSV into accounts the engine can score. Raises InputProblem with every problem found."""
    fields = rules["fields"]
    header_to_field = {field: field for field in fields}
    header_to_field.update(rules.get("columns") or {})

    with open(csv_path, newline="", encoding="utf-8-sig") as csv_file:  # utf-8-sig drops Excel's BOM
        reader = csv.DictReader(csv_file)
        headers = reader.fieldnames or []
        used = {header: header_to_field[header] for header in headers if header in header_to_field}

        id_field = rules["id_field"]
        if id_field not in used.values():
            looked_for = sorted(header for header, field in header_to_field.items() if field == id_field)
            raise InputProblem(['The CSV has no column for the id field "{}" (looked for: {}).'.format(id_field, ", ".join(looked_for))])

        problems = []
        accounts = []
        first_row_of_id = {}
        for row_number, row in enumerate(reader, start=2):  # row 1 is the header
            if row_number - 1 > MAX_ROWS:
                raise InputProblem(["The CSV has more than {:,} rows; split it first.".format(MAX_ROWS)])
            account = {field: None for field in fields}
            for header, field in used.items():
                raw = (row.get(header) or "").strip()
                value, problem = read_cell(raw, fields[field])
                if problem:
                    problems.append('Row {}, column "{}": "{}" {}.'.format(row_number, header, quoted(raw), problem))
                account[field] = value
            account_id = account[id_field]
            if account_id is None:
                problems.append("Row {}: the id is empty.".format(row_number))
            elif account_id in first_row_of_id:
                problems.append('Row {}: id "{}" is already used on row {}.'.format(row_number, quoted(account_id), first_row_of_id[account_id]))
            else:
                first_row_of_id[account_id] = row_number
            account["id"] = account_id  # the engine's results always carry "id"
            accounts.append(account)

    if problems:
        raise InputProblem(problems)
    return accounts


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

    A cell that starts with =, +, - or @ (or a tab or carriage return) can run
    as a formula when the CSV is opened in Excel or Google Sheets, so it gets a
    leading apostrophe. Scores are never negative, so numbers are untouched.
    """
    text = "" if value is None else str(value)
    if text and text[0] in "=+-@\t\r":
        return "'" + text
    return text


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
