"""Tests for the contractor demo (docs/plans/contractor-demo.md).

Gablewright is a made-up seller of a CRM for roofing, window and siding
contractors. Its rules are in buyers/contractor-demo/weights.yaml.

Every number here comes from the plan, not from the rules file: trade 25,
review growth 15, job posting 15, new location 15, review volume 10, franchise
or location change 10, competitor software 10; tiers A 75, B 55, C 35, D 0.
Ages are counted from 2026-12-19, so 90 days ago is 2026-09-20 and 365 days ago
is 2025-12-19.
"""
import csv
from datetime import date
from pathlib import Path

import pytest

from scoring.csv_input import load_buyer, read_accounts, score_accounts

DEMO = Path(__file__).resolve().parent.parent / "buyers" / "contractor-demo"
AS_OF = date(2026, 12, 19)
HEADERS = [
    "Account ID", "Company", "Trade", "Employees", "HQ State", "Reviews", "Review growth %", "Job posting",
    "New location opened", "Franchise or location change", "Software in use", "Website", "Data",
]

# A contractor that earns nothing: the wrong trade, few reviews, slow growth,
# three dates 500 days before 2026-12-19, and no competitor software.
EARNS_NOTHING = {
    "Company": "Test Contractor",
    "Trade": "landscaping",
    "Employees": "30",
    "HQ State": "Texas",
    "Reviews": "40",
    "Review growth %": "5",
    "Job posting": "2025-08-06",
    "New location opened": "2025-08-06",
    "Franchise or location change": "2025-08-06",
    "Software in use": "spreadsheets",
    "Website": "test-contractor.example",
    "Data": "Made up",
}
ALL_SEVEN = {
    "Trade": "roofing",
    "Reviews": "320",
    "Review growth %": "40",
    "Job posting": "2026-12-09",
    "New location opened": "2026-11-09",
    "Franchise or location change": "2026-09-10",
    "Software in use": "contractor CRM",
}
NO_SIGNALS = {
    "Reviews": "",
    "Review growth %": "",
    "Job posting": "",
    "New location opened": "",
    "Franchise or location change": "",
    "Software in use": "",
}


def score_rows(tmp_path, *changes):
    """Score one contractor for each set of changes to EARNS_NOTHING. Returns the results in the order given."""
    path = tmp_path / "accounts.csv"
    with open(path, "w", newline="", encoding="utf-8") as accounts_file:
        writer = csv.DictWriter(accounts_file, fieldnames=HEADERS)
        writer.writeheader()
        for number, change in enumerate(changes, start=1):
            writer.writerow({**EARNS_NOTHING, "Account ID": "T-{}".format(number), **change})
    rules = load_buyer(DEMO)
    accounts, missing = read_accounts(path, rules, AS_OF)
    assert missing == []
    by_id = {result["id"]: result for result in score_accounts(accounts, rules, AS_OF)}
    return [by_id["T-{}".format(number)] for number in range(1, len(changes) + 1)]


def test_a_contractor_with_nothing_to_show_scores_zero(tmp_path):
    (result,) = score_rows(tmp_path, {})
    assert result["score"] == 0
    assert result["tier"] == "D"
    assert result["reasons"] == ["No rules matched"]
    assert result["why_now"] == "No trigger yet."
    assert result["unknown"] == []


@pytest.mark.parametrize("trade", ["roofing", "windows", "siding"])
def test_a_core_trade_earns_25(tmp_path, trade):
    (result,) = score_rows(tmp_path, {"Trade": trade})
    assert result["score"] == 25
    assert result["reasons"] == ["Core trade: roofing, windows or siding"]


@pytest.mark.parametrize("trade", ["hvac", "plumbing", "landscaping"])
def test_another_trade_earns_nothing(tmp_path, trade):
    core, other = score_rows(tmp_path, {"Trade": "roofing"}, {"Trade": trade})
    assert core["score"] == 25
    assert other["score"] == 0


def test_150_reviews_earn_10_and_149_earn_nothing(tmp_path):
    on_the_limit, just_under = score_rows(tmp_path, {"Reviews": "150"}, {"Reviews": "149"})
    assert on_the_limit["score"] == 10
    assert on_the_limit["reasons"] == ["150 or more online reviews"]
    assert just_under["score"] == 0


def test_review_growth_of_25_percent_earns_15_and_24_earns_nothing(tmp_path):
    on_the_limit, just_under = score_rows(tmp_path, {"Review growth %": "25"}, {"Review growth %": "24"})
    assert on_the_limit["score"] == 15
    assert on_the_limit["reasons"] == ["Reviews grew 25% or more in 12 months"]
    assert just_under["score"] == 0


def test_a_job_posting_90_days_old_earns_15_and_91_days_earns_nothing(tmp_path):
    on_the_limit, just_past = score_rows(tmp_path, {"Job posting": "2026-09-20"}, {"Job posting": "2026-09-19"})
    assert on_the_limit["score"] == 15
    assert on_the_limit["reasons"] == ["Job posting in the last 90 days"]
    assert on_the_limit["why_now"] == "Job posting, reported 2026-09-20."
    assert just_past["score"] == 0
    assert just_past["why_now"] == "No trigger yet."


def test_a_new_location_365_days_old_earns_15_and_366_days_earns_nothing(tmp_path):
    on_the_limit, just_past = score_rows(
        tmp_path, {"New location opened": "2025-12-19"}, {"New location opened": "2025-12-18"}
    )
    assert on_the_limit["score"] == 15
    assert on_the_limit["reasons"] == ["Opened a new location in the last 12 months"]
    assert on_the_limit["why_now"] == "Opened a new location, reported 2025-12-19."
    assert just_past["score"] == 0
    assert just_past["why_now"] == "No trigger yet."


def test_a_franchise_or_location_change_365_days_old_earns_10_and_366_days_earns_nothing(tmp_path):
    on_the_limit, just_past = score_rows(
        tmp_path, {"Franchise or location change": "2025-12-19"}, {"Franchise or location change": "2025-12-18"}
    )
    assert on_the_limit["score"] == 10
    assert on_the_limit["reasons"] == ["Franchise or location change in the last 12 months"]
    assert on_the_limit["why_now"] == "Franchise or location change, reported 2025-12-19."
    assert just_past["score"] == 0
    assert just_past["why_now"] == "No trigger yet."


@pytest.mark.parametrize("software", ["contractor CRM", "field service app"])
def test_competitor_software_earns_10(tmp_path, software):
    (result,) = score_rows(tmp_path, {"Software in use": software})
    assert result["score"] == 10
    assert result["reasons"] == ["Uses competitor software"]


@pytest.mark.parametrize("software", ["general CRM", "spreadsheets"])
def test_other_software_earns_nothing(tmp_path, software):
    competitor, other = score_rows(tmp_path, {"Software in use": "contractor CRM"}, {"Software in use": software})
    assert competitor["score"] == 10
    assert other["score"] == 0


def test_a_contractor_matching_all_seven_rules_scores_100(tmp_path):
    (result,) = score_rows(tmp_path, ALL_SEVEN)
    assert result["score"] == 100
    assert result["tier"] == "A"
    # Highest points first; rules worth the same keep the order of the plan's table.
    assert result["reasons"] == [
        "Core trade: roofing, windows or siding",
        "Reviews grew 25% or more in 12 months",
        "Job posting in the last 90 days",
        "Opened a new location in the last 12 months",
        "150 or more online reviews",
        "Franchise or location change in the last 12 months",
        "Uses competitor software",
    ]
    assert result["unknown"] == []


def test_the_why_now_line_names_all_three_triggers_newest_15_pointer_first(tmp_path):
    job_newer, location_newer = score_rows(
        tmp_path,
        ALL_SEVEN,
        {**ALL_SEVEN, "Job posting": "2026-11-09", "New location opened": "2026-12-09"},
    )
    assert job_newer["why_now"] == (
        "Job posting, reported 2026-12-09. Also: opened a new location, reported 2026-11-09; "
        "franchise or location change, reported 2026-09-10."
    )
    assert location_newer["why_now"] == (
        "Opened a new location, reported 2026-12-09. Also: job posting, reported 2026-11-09; "
        "franchise or location change, reported 2026-09-10."
    )


RECENT_JOB = {"Job posting": "2026-12-09"}
RECENT_LOCATION = {"New location opened": "2026-11-09"}
RECENT_CHANGE = {"Franchise or location change": "2026-09-10"}
ROOFER = {"Trade": "roofing"}
GROWING = {"Review growth %": "40"}
MANY_REVIEWS = {"Reviews": "320"}


@pytest.mark.parametrize(
    "changes, score, tier",
    [
        ({**ROOFER, **GROWING, **RECENT_JOB, **MANY_REVIEWS, **RECENT_CHANGE}, 75, "A"),  # 25+15+15+10+10
        ({**ROOFER, **GROWING, **RECENT_JOB, **RECENT_LOCATION}, 70, "B"),  # 25+15+15+15
        ({**ROOFER, **GROWING, **RECENT_JOB}, 55, "B"),  # 25+15+15
        ({**ROOFER, **GROWING, **MANY_REVIEWS}, 50, "C"),  # 25+15+10
        ({**ROOFER, **MANY_REVIEWS}, 35, "C"),  # 25+10: the most that trade and review volume earn together
        ({**GROWING, **RECENT_JOB}, 30, "D"),  # 15+15
    ],
)
def test_tiers_start_at_75_55_35_and_0(tmp_path, changes, score, tier):
    (result,) = score_rows(tmp_path, changes)
    assert result["score"] == score
    assert result["tier"] == tier


def test_an_empty_cell_is_listed_as_unknown_and_earns_nothing(tmp_path):
    (result,) = score_rows(tmp_path, {**ROOFER, **NO_SIGNALS})
    assert result["score"] == 25
    assert result["tier"] == "D"
    assert result["reasons"] == ["Core trade: roofing, windows or siding"]
    assert result["why_now"] == "No trigger yet."
    assert result["unknown"] == [
        "review_growth_pct", "hiring_post", "new_location", "review_count", "franchise_change", "software",
    ]


@pytest.mark.parametrize(
    "employees, segment",
    [
        ("10", "Small crew"), ("24", "Small crew"),
        ("25", "Growing"), ("74", "Growing"),
        ("75", "Established"), ("199", "Established"),
        ("200", "Large"), ("5000", "Large"),
    ],
)
def test_the_employee_count_decides_the_segment(tmp_path, employees, segment):
    (result,) = score_rows(tmp_path, {**ROOFER, "Employees": employees})
    assert result["segment"] == segment
    assert result["score"] == 25


def test_fewer_than_10_employees_or_no_count_needs_review(tmp_path):
    nine, no_count = score_rows(tmp_path, {**ALL_SEVEN, "Employees": "9"}, {**ALL_SEVEN, "Employees": ""})
    assert nine["score"] is None and nine["tier"] is None and nine["segment"] is None
    assert nine["note"] == "Needs review: 9 employees is below the smallest segment, Small crew (10 to 24)."
    assert nine["reasons"] == [] and nine["why_now"] == ""
    assert no_count["score"] is None and no_count["tier"] is None
    assert no_count["note"] == "Needs review: no employee count."


REGION_OF_STATE = {
    "New York": "Northeast", "Pennsylvania": "Northeast", "Massachusetts": "Northeast", "New Jersey": "Northeast",
    "Ohio": "Midwest", "Illinois": "Midwest", "Michigan": "Midwest", "Minnesota": "Midwest",
    "Texas": "South", "Florida": "South", "Georgia": "South", "North Carolina": "South", "Tennessee": "South",
    "Colorado": "West", "Arizona": "West", "Washington": "West", "California": "West",
}


def test_the_state_decides_the_region(tmp_path):
    states = list(REGION_OF_STATE)
    results = score_rows(tmp_path, *({**ROOFER, "HQ State": state} for state in states))
    assert {state: result["region"] for state, result in zip(states, results)} == REGION_OF_STATE


def test_a_state_outside_the_table_is_scored_with_no_region(tmp_path):
    (result,) = score_rows(tmp_path, {**ALL_SEVEN, "HQ State": "Alaska"})
    assert result["region"] is None
    assert result["score"] == 100
    assert result["tier"] == "A"
    assert result["note"] == ""
