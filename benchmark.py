"""Compares the engine's order with two plain sorted lists, book by book.

A BDR without the engine works their book in some plain order. This script
takes each sample BDR's book of accounts, orders it three ways and counts what
each order puts first, the accounts that BDR would work first:

  - Engine score: highest score first, the order run_local.py ranks in
  - Biggest first: most employees first
  - Most recently engaged first: fewest days since the last engagement first

In the two plain sorts, an account with the field blank goes last, and equal
values go by account id, so every run gives the same order.

What it shows: how differently the three orders line up a BDR's work under
the rules in weights.yaml. What it does not show: that the engine books more
meetings. The sample has no wins, losses or meetings, and the engine is
counted with its own tiers and signals, so part of the gap is built in.

It only prints. It writes no file, sends nothing to Salesforce and needs no
.env.

Run from the project folder:  python benchmark.py
"""
import json
import sys

from run_local import ACCOUNTS_PATH, score_all
from scoring.engine import load_roster, load_rules, rule_matches

WORKED_FIRST = 10  # the first 10 accounts of a book are the ones worked first

ENGINE = "Engine score"
BIGGEST = "Biggest first"
ENGAGED = "Most recently engaged first"

# The rules that say "now" rather than "good fit". Their thresholds (such as
# 14 days) come from weights.yaml.
TIMING_FIELDS = ("hiring_surge", "new_hr_leader", "days_since_engaged")


def _is_number(value):
    # In Python, True and False count as numbers, so rule them out by name.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def biggest_first(book):
    """The book with the most employees first. No employee count goes last; ties go by id."""
    return sorted(
        book,
        key=lambda account: (
            not _is_number(account.get("employees")),
            -account["employees"] if _is_number(account.get("employees")) else 0,
            account["id"],
        ),
    )


def most_recently_engaged_first(book):
    """The book with the fewest days since engagement first. Never engaged goes last; ties go by id."""
    return sorted(
        book,
        key=lambda account: (
            not _is_number(account.get("days_since_engaged")),
            account["days_since_engaged"] if _is_number(account.get("days_since_engaged")) else 0,
            account["id"],
        ),
    )


def engine_order(book, results):
    """The book in the engine's ranking order.

    `results` is what score_all returned, already in ranking order: highest
    score first, ties by id, accounts that need review last.
    """
    position = {result["id"]: place for place, result in enumerate(results)}
    return sorted(book, key=lambda account: position[account["id"]])


def has_timing_signal(account, rules):
    """True when the account matches at least one of the timing rules in weights.yaml."""
    for rule in rules["rules"]:
        if rule["field"] in TIMING_FIELDS:
            value = account.get(rule["field"])
            if value is not None and rule_matches(rule, value):
                return True
    return False


def compare(accounts, rules, roster, worked_first=WORKED_FIRST):
    """Score every account, order each BDR's book three ways and count each order's first accounts.

    Returns the number of books and their size (None when they differ), the
    number of places worked first, how many
    Tier A or B and Tier A accounts exist in all, and for each order the
    counts among the accounts it puts first.
    """
    results = score_all(accounts, rules, roster, scored_at="benchmark")
    result_by_id = {result["id"]: result for result in results}
    outside = rules["territory_statuses"]["outside"]

    books = {}
    for account in accounts:
        books.setdefault(account.get(rules["bdr_field"]), []).append(account)

    orders = {
        ENGINE: lambda book: engine_order(book, results),
        BIGGEST: biggest_first,
        ENGAGED: most_recently_engaged_first,
    }
    counts = {}
    for name, order in orders.items():
        first = [account for book in books.values() for account in order(book)[:worked_first]]
        counts[name] = {
            "tier_a_or_b": sum(1 for a in first if result_by_id[a["id"]]["tier"] in ("A", "B")),
            "tier_a": sum(1 for a in first if result_by_id[a["id"]]["tier"] == "A"),
            "no_timing_signal": sum(1 for a in first if not has_timing_signal(a, rules)),
            "outside_territory": sum(1 for a in first if result_by_id[a["id"]]["territory_status"] == outside),
        }

    sizes = {len(book) for book in books.values()}
    return {
        "books": len(books),
        "accounts_per_book": sizes.pop() if len(sizes) == 1 else None,
        "places": sum(min(len(book), worked_first) for book in books.values()),
        "tier_a_or_b_total": sum(1 for r in results if r["tier"] in ("A", "B")),
        "tier_a_total": sum(1 for r in results if r["tier"] == "A"),
        "orders": counts,
    }


def print_comparison(comparison):
    if comparison["accounts_per_book"] is None:
        books = "{} books of different sizes".format(comparison["books"])
    else:
        books = "{} books of {} accounts".format(comparison["books"], comparison["accounts_per_book"])
    print("What each order puts first in a BDR's book")
    print(
        "{}. The first {} of each book are the accounts worked first ({} places).".format(
            books, WORKED_FIRST, comparison["places"]
        )
    )
    print()
    columns = ["Tier A or B", "Tier A", "No timing signal", "Outside territory"]
    totals = [
        "(of {})".format(comparison["tier_a_or_b_total"]),
        "(of {})".format(comparison["tier_a_total"]),
        "",
        "",
    ]
    print("{:<30}".format("Order") + "".join("{:>19}".format(column) for column in columns))
    print("{:<30}".format("") + "".join("{:>19}".format(total) for total in totals))
    for name, counts in comparison["orders"].items():
        values = [counts["tier_a_or_b"], counts["tier_a"], counts["no_timing_signal"], counts["outside_territory"]]
        print("{:<30}".format(name) + "".join("{:>19}".format(value) for value in values))
    print()
    print("What this shows: how differently each order lines up a BDR's work under the rules in weights.yaml.")
    print("What it does not show: that the engine books more meetings. The sample has no wins, losses or")
    print("meetings, and the engine is counted with its own tiers and signals, so part of the gap is built in.")
    print("Outside territory is a fact, not a score: the engine flags those accounts but does not move them down.")


if __name__ == "__main__":
    if not ACCOUNTS_PATH.exists():
        sys.exit("data/accounts.json is missing. Create it with: python data/generate_sample.py")

    with open(ACCOUNTS_PATH) as accounts_file:
        accounts = json.load(accounts_file)
    rules = load_rules()
    roster = load_roster(rules)
    comparison = compare(accounts, rules, roster)
    print_comparison(comparison)
