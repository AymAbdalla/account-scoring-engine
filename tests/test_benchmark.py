"""Tests for the benchmark: the engine's order against two plain sorted lists.

Every expected value below is worked out by hand from the rules in SPEC.md and
weights.yaml (25 + 25 fit points, 20 + 15 + 15 timing points; Tier A from 75,
B from 55, C from 35), not by running the code.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import benchmark
from run_local import score_all
from scoring.engine import load_roster, load_rules

RULES = load_rules()
PROJECT_FOLDER = Path(__file__).resolve().parent.parent
ROSTER = {
    "Pat": {"segment": "SMB", "region": "North America"},
    "Sam": {"segment": "SMB", "region": "North America"},
}


def make_account(account_id, **changes):
    """An SMB account in the United States that matches no rule. Each test changes only what it needs."""
    account = {
        "id": account_id,
        "name": account_id,
        "hq_country": "United States",
        "bdr": "Pat",
        "employees": 100,
        "countries": 1,
        "industry": "software",
        "hiring_surge": False,
        "new_hr_leader": False,
        "days_since_engaged": 60,
    }
    account.update(changes)
    return account


def ids(accounts):
    return [account["id"] for account in accounts]


def test_biggest_first_puts_most_employees_first_blanks_last_and_ties_by_id():
    book = [
        make_account("ACC-0004", employees=120),
        make_account("ACC-0002", employees=None),
        make_account("ACC-0003", employees=900),
        make_account("ACC-0001", employees=120),
    ]
    assert ids(benchmark.biggest_first(book)) == ["ACC-0003", "ACC-0001", "ACC-0004", "ACC-0002"]


def test_most_recently_engaged_first_puts_fewest_days_first_blanks_last_and_ties_by_id():
    book = [
        make_account("ACC-0005", days_since_engaged=30),
        make_account("ACC-0001", days_since_engaged=None),
        make_account("ACC-0003", days_since_engaged=2),
        make_account("ACC-0002", days_since_engaged=30),
        make_account("ACC-0004", days_since_engaged=0),  # engaged today comes first, not last
    ]
    assert ids(benchmark.most_recently_engaged_first(book)) == [
        "ACC-0004",
        "ACC-0003",
        "ACC-0002",
        "ACC-0005",
        "ACC-0001",
    ]


def test_engine_order_is_highest_score_first_with_needs_review_last():
    # Deliberately out of order. By hand: ACC-0001 scores 45, ACC-0002 and
    # ACC-0004 score 20 (tie, so by id), ACC-0003 scores 0, and ACC-0000 has
    # 30 employees, fits no segment and needs review, so it goes last.
    book = [
        make_account("ACC-0000", employees=30, hiring_surge=True),
        make_account("ACC-0003"),
        make_account("ACC-0004", hiring_surge=True),
        make_account("ACC-0002", hiring_surge=True),
        make_account("ACC-0001", industry="retail", hiring_surge=True),
    ]
    results = score_all(book, RULES, ROSTER, scored_at="2026-12-16T00:00:00Z")
    assert ids(benchmark.engine_order(book, results)) == [
        "ACC-0001",
        "ACC-0002",
        "ACC-0004",
        "ACC-0003",
        "ACC-0000",
    ]


def two_books():
    """Two books, five accounts and four, scored by hand.

    Pat's book:
      P1  150 employees, 3 countries, retail, hiring surge, new HR leader -> 85, Tier A
      P2  190 employees, engaged 5 days ago                               -> 15, Tier D
      P3  180 employees, 3 countries, retail, HQ Germany (outside)        -> 50, Tier C, no timing signal
      P4   60 employees, 3 countries, retail, hiring surge                -> 70, Tier B
      P5  195 employees, HQ Iceland (not in the country table)            ->  0, Tier D, no timing signal, Not checked
    Sam's book:
      S1  199 employees, never engaged                                    ->  0, Tier D, no timing signal
      S2  120 employees, 3 countries, logistics, surge, engaged 10 days ago, HQ Brazil (outside) -> 85, Tier A
      S3   30 employees, engaged 1 day ago                                -> needs review, not scored
      S4  100 employees, 3 countries, healthcare, new HR leader           -> 65, Tier B
    """
    return [
        make_account("P1", employees=150, countries=3, industry="retail", hiring_surge=True, new_hr_leader=True),
        make_account("P2", employees=190, days_since_engaged=5),
        make_account("P3", employees=180, countries=3, industry="retail", hq_country="Germany"),
        make_account("P4", employees=60, countries=3, industry="retail", hiring_surge=True),
        make_account("P5", employees=195, hq_country="Iceland"),
        make_account("S1", bdr="Sam", employees=199, days_since_engaged=None),
        make_account(
            "S2", bdr="Sam", employees=120, countries=3, industry="logistics",
            hiring_surge=True, days_since_engaged=10, hq_country="Brazil",
        ),
        make_account("S3", bdr="Sam", employees=30, days_since_engaged=1),
        make_account("S4", bdr="Sam", employees=100, countries=3, industry="healthcare", new_hr_leader=True),
    ]


def test_compare_counts_what_each_order_puts_first_in_each_book():
    comparison = benchmark.compare(two_books(), RULES, ROSTER, worked_first=2)

    assert comparison["books"] == 2
    assert comparison["accounts_per_book"] is None  # five and four
    assert comparison["places"] == 4
    assert comparison["tier_a_or_b_total"] == 4  # P1, P4, S2, S4
    assert comparison["tier_a_total"] == 2  # P1, S2
    # Engine:  Pat P1, P4; Sam S2, S4.
    # Biggest: Pat P5, P2; Sam S1, S2. P5 is Not checked and S3 needs review:
    #          neither counts as outside territory, only S2 does.
    # Engaged: Pat P2, then P1 (P1, P3, P4 and P5 tie at 60 days, so by id); Sam S3, S2.
    assert comparison["orders"] == {
        "Engine score": {"tier_a_or_b": 4, "tier_a": 2, "no_timing_signal": 0, "outside_territory": 1},
        "Biggest first": {"tier_a_or_b": 1, "tier_a": 1, "no_timing_signal": 2, "outside_territory": 1},
        "Most recently engaged first": {"tier_a_or_b": 2, "tier_a": 2, "no_timing_signal": 0, "outside_territory": 1},
    }


def run_in_a_clean_process(*arguments):
    """Run Python in the project folder with no Salesforce settings in its environment."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("SF_")}
    return subprocess.run(
        [sys.executable, *arguments],
        cwd=PROJECT_FOLDER,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_the_benchmark_loads_none_of_the_salesforce_code():
    # A fresh process, because other tests in this run may already have loaded it.
    finished = run_in_a_clean_process(
        "-c",
        "import sys, benchmark; "
        "print(sorted(m for m in sys.modules if m.split('.')[0] in ('salesforce', 'write_back', 'check_salesforce', 'dotenv')))",
    )
    assert finished.returncode == 0, finished.stderr
    assert finished.stdout.strip() == "[]"


def test_the_command_prints_the_comparison_for_the_sixty_sample_books():
    finished = run_in_a_clean_process("benchmark.py")
    assert finished.returncode == 0, finished.stderr
    output = finished.stdout
    assert "60 books of 30 accounts" in output
    assert "600 places" in output
    for order in ("Engine score", "Biggest first", "Most recently engaged first"):
        assert order in output
    assert "does not show" in output


README_SECTION = "## How it compares with a plain sorted list"


def readme_benchmark_section():
    """The README's benchmark section, from its heading to the next heading, or "" when it is missing."""
    text = (PROJECT_FOLDER / "README.md").read_text()
    if README_SECTION not in text:
        return ""
    after = text.split(README_SECTION, 1)[1]
    return after.split("\n## ", 1)[0]


def readme_table_row(section, label):
    """The numbers in the README table row that starts with this label."""
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and cells[0] == label:
            return [int(cell.replace(",", "")) for cell in cells[1:]]
    return None


def test_the_readme_table_shows_exactly_what_the_script_counts_on_the_sample():
    # The README's numbers must come from the code, so a change to the rules or
    # the sample that moves them fails here until the README is updated.
    with open(PROJECT_FOLDER / "data" / "accounts.json") as accounts_file:
        accounts = json.load(accounts_file)
    comparison = benchmark.compare(accounts, RULES, load_roster(RULES))

    section = readme_benchmark_section()
    assert section, "README.md has no section headed '{}'".format(README_SECTION)
    assert "(of {})".format(comparison["tier_a_or_b_total"]) in section
    assert "(of {})".format(comparison["tier_a_total"]) in section
    for order, counts in comparison["orders"].items():
        expected = [counts["tier_a_or_b"], counts["tier_a"], counts["no_timing_signal"]]
        assert readme_table_row(section, order) == expected, order
    assert "python benchmark.py" in section
    assert "meetings" in section  # the caveat: it does not show meetings booked


def sample_comparison():
    with open(PROJECT_FOLDER / "data" / "accounts.json") as accounts_file:
        accounts = json.load(accounts_file)
    return benchmark.compare(accounts, RULES, load_roster(RULES))


def test_the_numbers_in_the_readme_prose_are_what_the_script_counts():
    comparison = sample_comparison()
    engine = comparison["orders"]["Engine score"]
    biggest = comparison["orders"]["Biggest first"]
    engaged = comparison["orders"]["Most recently engaged first"]
    section = readme_benchmark_section()

    assert "each of the {} sample books of {} accounts".format(
        comparison["books"], comparison["accounts_per_book"]
    ) in section
    assert "in the first {}, the accounts a BDR works first ({} places in all)".format(
        benchmark.WORKED_FIRST, comparison["places"]
    ) in section
    assert "only {} of the {} Tier A and B accounts".format(
        biggest["tier_a_or_b"], comparison["tier_a_or_b_total"]
    ) in section
    assert "({} with no timing signal, against the engine's {})".format(
        engaged["no_timing_signal"], engine["no_timing_signal"]
    ) in section
    # The prose says most recently engaged first "wins one column". Keep that true.
    assert engaged["no_timing_signal"] < engine["no_timing_signal"]


def test_the_numbers_in_the_changelog_line_are_what_the_script_counts():
    comparison = sample_comparison()
    engine = comparison["orders"]["Engine score"]
    biggest = comparison["orders"]["Biggest first"]
    engaged = comparison["orders"]["Most recently engaged first"]
    changelog = (PROJECT_FOLDER / "CHANGELOG.md").read_text()
    line = next((l for l in changelog.splitlines() if l.startswith("- `python benchmark.py`")), "")

    assert line, "CHANGELOG.md has no line starting '- `python benchmark.py`'"
    assert "each of the {} sample books".format(comparison["books"]) in line
    assert "in the first {},".format(benchmark.WORKED_FIRST) in line
    assert (
        "the engine puts {} of the {} Tier A and B accounts first, "
        "biggest first {} and most recently engaged first {};".format(
            engine["tier_a_or_b"], comparison["tier_a_or_b_total"], biggest["tier_a_or_b"], engaged["tier_a_or_b"]
        )
    ) in line
    assert "({}, against the engine's {})".format(engaged["no_timing_signal"], engine["no_timing_signal"]) in line
