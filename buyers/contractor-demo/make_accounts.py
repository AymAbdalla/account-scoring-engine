"""Makes the contractor sample: 250 made-up contractors in buyers/contractor-demo/accounts.csv.

Gablewright, the seller, is made up, and so is every contractor. So nobody
takes a row for a real business, every row carries three marks:
  - its id starts with FAKE-CTR-;
  - its Website ends in .example, a web ending kept for examples (the
    internet standard RFC 2606 reserves it), so it can never be a real site;
  - its Data column says "Made up".
The names are built from the two lists of invented word parts below, not from
surnames or a fake-data library. Each of the 250 words was looked up on the web
on 2026-12-19; the one found in real use is swapped for another (see
WORDS_IN_REAL_USE). No column holds a person, a phone number, an email or a
street address.

Every date is counted back from AS_OF, a fixed day, and the seed below fixes
the "random" choices. So this script writes exactly the same file every time
it runs, and the file is saved in git. Score it as of the same day:

    python score_csv.py --buyer buyers/contractor-demo --csv buyers/contractor-demo/accounts.csv --as-of 2026-12-19

Most accounts are drawn at the made-up rates below, chosen so all four tiers
appear. These 23 are placed by hand, so every case can be checked:
  - FAKE-CTR-0001 to 0010 are five edge pairs, one pair for each rule with a
    limit: review volume, review growth, job posting, new location, franchise
    or location change. The first of a pair sits exactly on the limit and the
    second just past it. The two are twins in every other cell the engine
    reads, so their scores differ by exactly that rule's points.
  - FAKE-CTR-0011 matches all seven rules and scores 100.
  - FAKE-CTR-0012 matches none and scores 0.
  - FAKE-CTR-0013 is a roofer with every signal cell empty.
  - every 50th account (0050, 0100, ... 5 in all) has its headquarters in
    Alaska, which is not in the state table, so its region is unknown;
  - every 50th account counting from number 25 (0025, 0075, ... 5 in all) fits
    no segment and needs review. They take turns between fewer than 10
    employees (0025, 0125, 0225) and no employee count (0075, 0175).

The size bands, the states and every limit are read from weights.yaml, so they
are written down in one place only.

Run from the project folder:  python buyers/contractor-demo/make_accounts.py
"""
import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

BUYER_FOLDER = Path(__file__).resolve().parent
PROJECT_FOLDER = BUYER_FOLDER.parent.parent
sys.path.insert(0, str(PROJECT_FOLDER))  # so the line below works when this file is run on its own

from scoring.csv_input import load_buyer  # noqa: E402

SEED = 42
AS_OF = date(2026, 12, 19)  # the day every date is counted back from
NUMBER_OF_ACCOUNTS = 250
OUTPUT_PATH = BUYER_FOLDER / "accounts.csv"

# An invented word is one part from each list, such as Brindlewick. 25 x 20
# gives 500, so each of the 250 accounts gets its own.
FIRST_PARTS = [
    "Brindle", "Quibble", "Thimble", "Wobble", "Twiddle", "Fizzle", "Gribble", "Whiffle", "Dapple", "Crumple",
    "Jumble", "Mizzle", "Wimble", "Fuddle", "Nibble", "Piffle", "Razzle", "Tootle", "Snuffle", "Frumple",
    "Quaggle", "Pippin", "Tansy", "Sorrel", "Fennel",
]
SECOND_PARTS = [
    "wick", "nook", "quill", "whistle", "sprout", "doodle", "puddle", "wink", "plume", "twig",
    "button", "feather", "pickle", "mitten", "tuft", "thistle", "moss", "fern", "bobbin", "clover",
]
# A web search found this invented word already in use for something real, so
# the account that drew it gets the word on the right instead. That word was
# looked up too, and it is not one of the 250 the seed draws.
WORDS_IN_REAL_USE = {"Wobblesprout": "Quagglebobbin"}
# What follows the invented word in a name, by trade.
TRADE_WORDS = {
    "roofing": ["Roofing", "Roofing Co", "Roof Works"],
    "windows": ["Windows", "Window Co", "Window & Door"],
    "siding": ["Siding", "Siding Co", "Exteriors"],
    "hvac": ["Heating & Air"],
    "plumbing": ["Plumbing"],
    "landscaping": ["Landscaping"],
}
CORE_TRADES = ["roofing", "windows", "siding"]  # the seller's market
OTHER_TRADES = ["hvac", "plumbing", "landscaping"]  # in the sample as poor fits
CHANCE_CORE_TRADE = 0.80

SEGMENT_CHANCES = [0.35, 0.35, 0.20, 0.10]  # smallest band first; most contractors are small
LARGEST_COMPANY = 400  # the top segment has no upper limit, so the sample needs one
UNLISTED_STATE, UNLISTED_STATE_EVERY = "Alaska", 50
NEEDS_REVIEW_EVERY, NEEDS_REVIEW_FIRST = 50, 25

# For each number: how often it reaches the rule's limit, how often it is
# empty, and the lowest and highest value in the sample.
NUMBER_CHANCES = {
    "review_count": (0.40, 0.10, 5, 900),
    "review_growth_pct": (0.35, 0.15, 0, 120),
}
# For each date: how often it is recent enough to count, and how often it is
# empty. The rest are too old.
DATE_CHANCES = {
    "hiring_post": (0.30, 0.40),
    "new_location": (0.25, 0.50),
    "franchise_change": (0.20, 0.55),
}
OLDEST_PAST_LIMIT = 400  # how many days past its limit a date can be
SOFTWARE_CHANCES = {
    "contractor CRM": 0.20,
    "field service app": 0.15,
    "general CRM": 0.15,
    "spreadsheets": 0.20,
    None: 0.30,  # not known
}

# The first account of each edge pair, and the field that sits on its limit.
EDGE_PAIRS = {1: "review_count", 3: "review_growth_pct", 5: "hiring_post", 7: "new_location", 9: "franchise_change"}
SIGNALS = ["review_count", "review_growth_pct", "hiring_post", "new_location", "franchise_change", "software"]
# Three accounts written out in full. A number under a date is how many days
# before AS_OF it is.
WRITTEN_OUT = {
    11: {"trade": "roofing", "employees": 48, "hq_state": "Texas", "review_count": 320, "review_growth_pct": 40,
         "hiring_post": 10, "new_location": 40, "franchise_change": 100, "software": "contractor CRM"},
    12: {"trade": "landscaping", "employees": 30, "hq_state": "Ohio", "review_count": 40, "review_growth_pct": 5,
         "hiring_post": 500, "new_location": 500, "franchise_change": 500, "software": "spreadsheets"},
    13: {"trade": "roofing", "employees": 60, "hq_state": "Florida", **{signal: None for signal in SIGNALS}},
}


def days_before(days):
    """The date this many days before AS_OF, or None when the day is not known."""
    return None if days is None else AS_OF - timedelta(days=days)


def pick_number(choose, limit, chance_reached, chance_empty, lowest, highest):
    """A count that reaches the rule's limit, one that falls short, or None when it is not known."""
    roll = choose.random()
    if roll < chance_empty:
        return None
    if roll < chance_empty + chance_reached:
        return choose.randint(limit, highest)
    return choose.randint(lowest, limit - 1)


def pick_days_ago(choose, limit, chance_recent, chance_empty):
    """How many days ago something happened, or None when it is not known."""
    roll = choose.random()
    if roll < chance_empty:
        return None
    if roll < chance_empty + chance_recent:
        return choose.randint(1, limit)
    return choose.randint(limit + 1, limit + OLDEST_PAST_LIMIT)


def make_accounts():
    """Return the 250 accounts, each a dictionary of field: value."""
    rules = load_buyer(BUYER_FOLDER)
    # The size bands, the states and the limits are written down once, in weights.yaml.
    segments = rules["segments"]
    states = [state for listed in rules["countries_by_region"].values() for state in listed]
    limits = {rule["field"]: rule["value"] for rule in rules["rules"] if rule["check"] != "in_list"}

    choose = random.Random(SEED)
    every_word = [first + second for first in FIRST_PARTS for second in SECOND_PARTS]
    words = choose.sample(every_word, NUMBER_OF_ACCOUNTS)  # no word is used twice
    words = [WORDS_IN_REAL_USE.get(word, word) for word in words]

    accounts = []
    for number in range(1, NUMBER_OF_ACCOUNTS + 1):
        segment = choose.choices(segments, weights=SEGMENT_CHANCES)[0]
        in_core_trade = choose.random() < CHANCE_CORE_TRADE
        account = {
            "id": "FAKE-CTR-{:04d}".format(number),
            "name": None,  # built last, because it names the trade
            "trade": choose.choice(CORE_TRADES if in_core_trade else OTHER_TRADES),
            "employees": choose.randint(segment["min"], segment["max"] or LARGEST_COMPANY),
            "hq_state": choose.choice(states),
        }
        for field, chances in NUMBER_CHANCES.items():
            account[field] = pick_number(choose, limits[field], *chances)
        for field, chances in DATE_CHANCES.items():
            account[field] = days_before(pick_days_ago(choose, limits[field], *chances))
        account["software"] = choose.choices(list(SOFTWARE_CHANCES), weights=list(SOFTWARE_CHANCES.values()))[0]
        name_style = choose.random()  # which of the trade's name endings this account gets

        # The accounts placed by hand. Each one replaces values drawn above, so
        # the draws stay in step and every other account stays as it was.
        if number in EDGE_PAIRS:
            field = EDGE_PAIRS[number]
            account[field] = days_before(limits[field]) if field in DATE_CHANCES else limits[field]
        if number - 1 in EDGE_PAIRS:
            field = EDGE_PAIRS[number - 1]
            first_of_pair = accounts[-1]
            for copied in ["trade", "employees", "hq_state"] + SIGNALS:
                account[copied] = first_of_pair[copied]
            # One step past the limit: a day older for a date, one fewer for a count.
            account[field] = days_before(limits[field] + 1) if field in DATE_CHANCES else limits[field] - 1
        if number in WRITTEN_OUT:
            for field, value in WRITTEN_OUT[number].items():
                account[field] = days_before(value) if field in DATE_CHANCES else value
        if number % UNLISTED_STATE_EVERY == 0:
            account["hq_state"] = UNLISTED_STATE
        if number % NEEDS_REVIEW_EVERY == NEEDS_REVIEW_FIRST:
            turn = number // NEEDS_REVIEW_EVERY
            account["employees"] = 3 + turn if turn % 2 == 0 else None  # 3, none, 5, none, 7

        endings = TRADE_WORDS[account["trade"]]
        account["name"] = "{} {}".format(words[number - 1], endings[int(name_style * len(endings))])
        accounts.append(account)
    return accounts


def website(name):
    """The name as a web address: small letters, a hyphen between words, "and" for "&", then .example."""
    return "-".join(name.lower().replace("&", "and").split()) + ".example"


def write_accounts(path=OUTPUT_PATH):
    """Write the accounts to a CSV, under the headers weights.yaml maps to each field."""
    accounts = make_accounts()
    header_of = {field: header for header, field in load_buyer(BUYER_FOLDER)["columns"].items()}
    with open(path, "w", newline="", encoding="utf-8") as out_file:
        writer = csv.writer(out_file, lineterminator="\n")
        writer.writerow([header_of[field] for field in accounts[0]] + ["Website", "Data"])
        for account in accounts:
            cells = ["" if value is None else value for value in account.values()]
            writer.writerow(cells + [website(account["name"]), "Made up"])
    return len(accounts)


if __name__ == "__main__":
    count = write_accounts()
    print("Wrote {} accounts to {}, dated back from {}".format(count, OUTPUT_PATH.relative_to(PROJECT_FOLDER), AS_OF))
