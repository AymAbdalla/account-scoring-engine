"""Makes 250 made-up accounts for Northwind Ops, with dates that are always fresh.

Every date is counted back from today (or from --as-of), so the demo never goes
stale: the same companies get the same scores and tiers on any day, and only
the dates move. The seed below fixes the "random" choices. Every name comes
from Faker, a fake-data library, so any match with a real company is a
coincidence.

No date is within two days of an age limit in weights.yaml, or newer than
three days. So a run that crosses midnight, or a computer in another time zone,
gives the same scores.

So that each special case appears:
  - every 40th account (NW-1040, NW-1080, ... 6 in all) has a headquarters
    country that is not in the country table, so its region is unknown;
  - every 50th account counting from number 25 (NW-1025, NW-1075, ... 5 in all)
    fits no segment and needs review. They take turns between no employee
    count and fewer than 50 employees.

The ids start at NW-1001, so none is the same as one of the 20 hand-checked
accounts in accounts.csv, which are NW-001 to NW-020.

Run from the project folder:  python buyers/northwind-demo/make_accounts.py
It writes output/northwind-demo-accounts.csv, which git ignores.
"""
import argparse
import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from faker import Faker

BUYER_FOLDER = Path(__file__).resolve().parent
PROJECT_FOLDER = BUYER_FOLDER.parent.parent
sys.path.insert(0, str(PROJECT_FOLDER))  # so the line below works when this file is run on its own

from scoring.csv_input import load_buyer, read_date  # noqa: E402

SEED = 42
NUMBER_OF_ACCOUNTS = 250
FIRST_ID = 1001
OUTPUT_PATH = PROJECT_FOLDER / "output" / "northwind-demo-accounts.csv"

LARGEST_COMPANY = 20_000  # the top segment has no upper limit, so the sample needs one
OPERATIONS_INDUSTRIES = ["logistics", "construction", "field services", "manufacturing"]
OTHER_INDUSTRIES = ["software", "retail", "healthcare", "professional services"]
CHANCE_OPERATIONS_INDUSTRY = 0.60
UNKNOWN_COUNTRY, UNKNOWN_COUNTRY_EVERY = "Iceland", 40
NEEDS_REVIEW_EVERY, NEEDS_REVIEW_FIRST = 50, 25

# How often each date is recent enough to count, and how often it is empty.
# The rest are too old. These are made-up rates, chosen so all four tiers appear.
DATE_CHANCES = {
    "funded_recently": (0.35, 0.40),
    "new_ops_leader": (0.30, 0.45),
    "hiring_surge": (0.30, 0.45),
    "days_since_engaged": (0.40, 0.25),
}
GAP = 3  # days a date stays away from its age limit, and from today
OLDEST_PAST_LIMIT = 300  # how far past its limit a date can be


def today():
    return date.today()


def pick_days_ago(choose, limit, chance_recent, chance_empty):
    """How many days ago something happened, or None when it is not known."""
    roll = choose.random()
    if roll < chance_empty:
        return None
    if roll < chance_empty + chance_recent:
        return choose.randint(GAP, limit - GAP)
    return choose.randint(limit + GAP, limit + OLDEST_PAST_LIMIT)


def make_accounts(as_of):
    """Return the 250 accounts, each a dictionary of field: value."""
    rules = load_buyer(BUYER_FOLDER)
    # The size bands, countries and age limits are written down once, in weights.yaml.
    segments = rules["segments"]
    countries = [country for listed in rules["countries_by_region"].values() for country in listed]
    age_limits = {rule["field"]: rule["value"] for rule in rules["rules"] if rule["field"] in DATE_CHANCES}

    choose = random.Random(SEED)
    fake = Faker("en_US")
    fake.seed_instance(SEED)

    accounts = []
    for number in range(1, NUMBER_OF_ACCOUNTS + 1):
        segment = choose.choice(segments)
        in_operations = choose.random() < CHANCE_OPERATIONS_INDUSTRY
        account = {
            "id": "NW-{}".format(FIRST_ID + number - 1),
            "name": fake.unique.company(),
            "employees": choose.randint(segment["min"], segment["max"] or LARGEST_COMPANY),
            "hq_country": choose.choice(countries),
            "countries": choose.randint(1, 4),
            "industry": choose.choice(OPERATIONS_INDUSTRIES if in_operations else OTHER_INDUSTRIES),
        }
        for field, (chance_recent, chance_empty) in DATE_CHANCES.items():
            days = pick_days_ago(choose, age_limits[field], chance_recent, chance_empty)
            account[field] = None if days is None else as_of - timedelta(days=days)
        if number % UNKNOWN_COUNTRY_EVERY == 0:
            account["hq_country"] = UNKNOWN_COUNTRY
        if number % NEEDS_REVIEW_EVERY == NEEDS_REVIEW_FIRST:
            turn = number // NEEDS_REVIEW_EVERY
            account["employees"] = None if turn % 2 == 0 else 10 * turn + 5  # none, 15, none, 35, none
        accounts.append(account)
    return accounts


def write_accounts(path, as_of):
    """Write the accounts to a CSV, under the headers weights.yaml maps to each field."""
    accounts = make_accounts(as_of)
    header_of = {field: header for header, field in load_buyer(BUYER_FOLDER)["columns"].items()}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as out_file:
        writer = csv.writer(out_file)
        writer.writerow([header_of[field] for field in accounts[0]])
        for account in accounts:
            writer.writerow(["" if value is None else value for value in account.values()])
    return len(accounts)


def main(argv=None, path=OUTPUT_PATH):
    """Run the script. `path` is only passed in by the tests."""
    parser = argparse.ArgumentParser(description="Make 250 made-up accounts for the Northwind demo.")
    parser.add_argument("--as-of", help="the day the dates are counted back from, written like 2026-12-05; default today")
    args = parser.parse_args(argv)
    as_of = today()
    if args.as_of is not None:
        as_of, problem = read_date(args.as_of)
        if problem:
            print('Nothing was written: --as-of "{}" {}.'.format(args.as_of, problem))
            return 1
    count = write_accounts(path, as_of)
    print("Wrote {} accounts to {}, dated back from {}".format(count, "/".join(Path(path).parts[-2:]), as_of))
    return 0


if __name__ == "__main__":
    sys.exit(main())
