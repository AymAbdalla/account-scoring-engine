"""Scores a list of accounts and writes the scores to a HubSpot developer test account.

It checks every company before it sends anything, then writes 100 at a time in
ranking order. After each 100 it asks HubSpot for the saved companies and
compares every field with what was sent. It stops at the first 100 with a
failure. The last line gives the counts:

- written: read back from HubSpot, and every field matches
- failed: in a group that was sent, but not matching
- not sent: in the groups after the one that failed

A company is found by its Sample ID, so running this again updates the same
companies and makes no duplicates. It never deletes a company, and never
changes the name of one that exists.

Run from the project folder, after setup_hubspot.py:
    python buyers/northwind-demo/make_accounts.py
    python write_hubspot.py --buyer buyers/northwind-demo --csv output/northwind-demo-accounts.csv
"""
import argparse
import sys
import time
from datetime import datetime, timezone

import requests

from check_hubspot import check
from hubspot.client import MAX_COMPANIES_PER_REQUEST, HubSpotError, load_definition, run_command
from hubspot.records import NAME, build_records, differences, record_problems
from score_csv import as_of_date, say
from scoring.csv_input import InputProblem, load_buyer, read_accounts, score_accounts

READ_AGAIN_WAITS = (1, 2, 4)  # seconds before each new look at a company that is missing or different
FAILURES_SHOWN = 10


def utc_now():
    """The time now, in the one format the engine sends: 2026-12-17T12:00:00Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Score a CSV of accounts and write the scores to HubSpot.")
    parser.add_argument("--buyer", required=True, help="the buyer's folder, holding its weights.yaml")
    parser.add_argument("--csv", required=True, help="the CSV of accounts to score")
    parser.add_argument("--as-of", help="the day ages are counted from, written like 2026-12-05; default today")
    return parser.parse_args(argv)


def main(argv=None, environ=None, http=requests, wait=time.sleep, now=utc_now):
    """Run the command. Every argument but `argv` is only passed in by the tests."""
    args = parse_args(argv)
    definition = load_definition()
    try:
        as_of = as_of_date(args)
        rules = load_buyer(args.buyer)
        accounts, missing = read_accounts(args.csv, rules, as_of)
        records = build_records(score_accounts(accounts, rules, as_of), now())
        problems = record_problems(records, definition)
        if problems:
            raise InputProblem(problems)
    except InputProblem as problem:
        say("Nothing was sent to HubSpot. Fix these and run it again:")
        for line in problem.problems:
            say("  " + line)
        return 1
    except OSError as error:  # for example a missing file, or one this user may not read
        say("Nothing was sent to HubSpot: {} can't be opened ({}).".format(error.filename, error.strerror))
        return 1

    say("Scored {} accounts as of {} (rules version {}).".format(len(records), as_of, rules["version"]))
    if missing:
        say("No column in the CSV for these fields, so they are unknown for every account:")
        for line in missing:
            say("  " + line)
    run_command("HubSpot write", lambda hubspot: write(hubspot, records, definition), environ, http, wait)
    return 0


def in_groups(items):
    return [items[start:start + MAX_COMPANIES_PER_REQUEST] for start in range(0, len(items), MAX_COMPANIES_PER_REQUEST)]


def write(hubspot, records, definition):
    """Write every company and prove it. Raises HubSpotError at the first group with a failure."""
    try:
        check(hubspot)
        existing = set()
        for group in in_groups(records):
            existing.update(hubspot.read_companies([record["id"] for record in group], []))
    except HubSpotError as error:
        raise HubSpotError("{} Nothing was written.".format(error))
    say("{} new companies, {} already there.".format(len(records) - len(existing), len(existing)))

    written = sent = 0
    try:
        for group in in_groups(records):
            # Only a new company is sent a name, so a name someone changed in HubSpot stays.
            fields = {
                record["id"]: record["fields"] if record["id"] in existing else {NAME: record["name"], **record["fields"]}
                for record in group
            }
            sent += len(group)
            failures, reason = write_group(hubspot, fields, definition)
            written += len(group) - len(failures)
            if failures:
                for line in failures[:FAILURES_SHOWN]:
                    say("  " + line)
                if len(failures) > FAILURES_SHOWN:
                    say("  and {} more".format(len(failures) - FAILURES_SHOWN))
                raise HubSpotError(reason or "HubSpot accepted the companies but does not hold what was sent.")
    finally:  # whatever stopped the run, say how far it got
        say("Written {}, failed {}, not sent {}.".format(written, sent - written, len(records) - sent))


def write_group(hubspot, fields, definition):
    """Send up to 100 companies and read them back. `fields` maps a sample id to what it is sent.

    Returns one line for each company that is not right, and what HubSpot
    refused, if anything. Only reading back decides what was written: a request
    that got no answer may still have been saved, and an accepted one may not.
    """
    reason = None
    try:
        reason = hubspot.upsert_companies(fields)
    except HubSpotError as error:
        reason = str(error)

    unproven = dict.fromkeys(fields, "not read back")
    names = sorted({name for sent in fields.values() for name in sent})
    for pause in READ_AGAIN_WAITS + (None,):
        try:
            saved = hubspot.read_companies(list(unproven), names)
        except HubSpotError as error:
            reason = reason or str(error)
            break
        unproven = {
            sample_id: problem for sample_id in unproven
            if (problem := what_is_wrong(fields[sample_id], saved.get(sample_id), definition))
        }
        if not unproven or pause is None:
            break
        hubspot.pause(pause)
    return ["{}: {}".format(sample_id, problem) for sample_id, problem in unproven.items()], reason


def what_is_wrong(sent, saved, definition):
    if saved is None:
        return "not in HubSpot"
    labels = differences(sent, saved, definition)
    return "{} {} not match".format(", ".join(labels), "does" if len(labels) == 1 else "do") if labels else None


if __name__ == "__main__":
    sys.exit(main())
