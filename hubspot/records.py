"""Shapes scored accounts into HubSpot companies. Nothing in this file talks to HubSpot.

It does three jobs:

1. Builds the fields to send for each account. An account that needs review
   gets a note, and its score, tier, segment, reasons and why-now line are
   emptied, so an old score can't stay behind. A region that is unknown is left
   out, so HubSpot keeps the one it has.
2. Checks every company BEFORE anything is sent: text lengths, numbers, the
   choices of each dropdown, and no sample id twice, even with other capitals.
3. Compares what HubSpot saved with what was sent.
"""
from datetime import datetime

from scoring.csv_input import is_number, quoted

NAME = "name"  # HubSpot's own company name
NAME_LABEL = "Company name"
MAX_TEXT_LENGTH = 65_536  # HubSpot's documented limit for a text field
REASON_SEPARATOR = "; "


def build_records(results, scored_at):
    """Turn the scored accounts into companies, in the same order.

    Returns {"id", "name", "fields"} for each. The name is kept apart because
    only a new company is sent one.
    """
    records = []
    for result in results:
        fields = {
            "engine_score": empty_if_none(result["score"]),
            "engine_tier": empty_if_none(result["tier"]),
            "engine_segment": empty_if_none(result["segment"]),
            "engine_top_reasons": REASON_SEPARATOR.join(result["reasons"]),
            "engine_why_now": result["why_now"],
            "engine_review_note": result["note"],
            "engine_last_scored": scored_at,
        }
        if result["region"] is not None:
            fields["engine_region"] = result["region"]
        records.append({"id": str(result["id"]), "name": str(result["name"]), "fields": fields})
    return records


def empty_if_none(value):
    """HubSpot clears a field when it is sent empty text."""
    return "" if value is None else value


def record_problems(records, definition):
    """Check every company before anything is sent. Empty list means all good."""
    properties = {wanted["name"]: wanted for wanted in definition["properties"]}
    problems = []
    first_spelling = {}
    for record in records:
        sample_id = record["id"]
        found = [text_problem("Sample ID", sample_id), text_problem(NAME_LABEL, record["name"])]
        found += [value_problem(properties[name], value) for name, value in record["fields"].items()]
        problems += ['Sample id "{}": {}.'.format(quoted(sample_id), problem) for problem in found if problem]
        # HubSpot counts X-1 and x-1 as two companies, but such a pair is almost always a mistake.
        other = first_spelling.setdefault(sample_id.casefold(), sample_id)
        if other != sample_id:
            problems.append('Sample ids "{}" and "{}" differ only in capitals.'.format(quoted(other), quoted(sample_id)))
    return problems


def text_problem(label, value):
    if len(value) > MAX_TEXT_LENGTH:
        return "{} is {:,} characters; HubSpot takes {:,}".format(label, len(value), MAX_TEXT_LENGTH)
    return None


def value_problem(wanted, value):
    """Why HubSpot would refuse this value for this property, or None."""
    if value == "":
        return None  # empties the field
    if "choices" in wanted:
        return None if value in wanted["choices"] else '{} "{}" is not one of its choices'.format(wanted["label"], quoted(str(value)))
    if wanted["type"] == "number":
        return None if is_number(value) else "{} is not a number".format(wanted["label"])
    return text_problem(wanted["label"], value)


def differences(sent, saved, definition):
    """The labels of the fields HubSpot holds another value for than was sent."""
    properties = {wanted["name"]: wanted for wanted in definition["properties"]}
    return [
        properties[name]["label"] if name in properties else NAME_LABEL
        for name, value in sent.items()
        if not same_value(properties.get(name, {}).get("type"), value, saved.get(name))
    ]


def same_value(kind, sent, saved):
    """Compare as what the value is: 85 and "85.0" are one number, and one moment can be written several ways."""
    if sent == "":
        return saved in (None, "")  # HubSpot writes an empty field either way
    try:
        if kind == "number":
            return float(saved) == float(sent)
        if kind == "datetime":
            return datetime.fromisoformat(saved) == datetime.fromisoformat(sent)
    except (TypeError, ValueError):  # empty, or not a number or time at all
        return False
    return saved == sent
