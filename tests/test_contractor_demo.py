"""Tests for the contractor demo (docs/plans/contractor-demo.md).

Gablewright is a made-up seller of a CRM for roofing, window and siding
contractors. Its rules are in buyers/contractor-demo/weights.yaml.

Every number here comes from the plan, not from the rules file or the script
that makes the sample: trade 25, review growth 15, job posting 15, new location
15, review volume 10, franchise or location change 10, competitor software 10;
tiers A 75, B 55, C 35, D 0. Ages are counted from 2026-12-19, so 90 days ago
is 2026-09-20 and 365 days ago is 2025-12-19.

The first half scores small lists written inside each test. The second half
checks the saved sample, buyers/contractor-demo/accounts.csv: 250 made-up
contractors, 23 of them placed by hand so every case can be checked.
"""
import csv
import importlib.util
import re
from datetime import date
from pathlib import Path

import pytest

import score_csv
from scoring.csv_input import load_buyer, read_accounts, score_accounts

DEMO = Path(__file__).resolve().parent.parent / "buyers" / "contractor-demo"
SAMPLE = DEMO / "accounts.csv"
# The folder name has a hyphen, so Python can't import the script by name.
spec = importlib.util.spec_from_file_location("make_contractor_accounts", DEMO / "make_accounts.py")
maker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(maker)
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
    job_newer, location_newer, change_newest = score_rows(
        tmp_path,
        ALL_SEVEN,
        {**ALL_SEVEN, "Job posting": "2026-11-09", "New location opened": "2026-12-09"},
        {**ALL_SEVEN, "Franchise or location change": "2026-12-15"},
    )
    assert job_newer["why_now"] == (
        "Job posting, reported 2026-12-09. Also: opened a new location, reported 2026-11-09; "
        "franchise or location change, reported 2026-09-10."
    )
    assert location_newer["why_now"] == (
        "Opened a new location, reported 2026-12-09. Also: job posting, reported 2026-11-09; "
        "franchise or location change, reported 2026-09-10."
    )
    # Points come before dates: the 10-point trigger stays last even when it is the newest of the three.
    assert change_newest["why_now"] == (
        "Job posting, reported 2026-12-09. Also: opened a new location, reported 2026-11-09; "
        "franchise or location change, reported 2026-12-15."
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


# ---- The saved sample: buyers/contractor-demo/accounts.csv ----


def sample_rows():
    """The saved sample as it is written: {id: {header: cell}}, every cell text."""
    with open(SAMPLE, newline="", encoding="utf-8") as accounts_file:
        return {row["Account ID"]: row for row in csv.DictReader(accounts_file)}


def sample_results():
    """The saved sample scored by the engine: {id: result}."""
    rules = load_buyer(DEMO)
    accounts, missing = read_accounts(SAMPLE, rules, AS_OF)
    assert missing == []
    return {result["id"]: result for result in score_accounts(accounts, rules, AS_OF)}


def fake(number):
    return "FAKE-CTR-{:04d}".format(number)


def test_the_sample_has_250_contractors_numbered_in_order_with_their_own_names():
    rows = sample_rows()
    assert list(rows) == [fake(number) for number in range(1, 251)]
    assert len({row["Company"] for row in rows.values()}) == 250


def test_the_saved_file_is_exactly_what_the_script_makes(tmp_path):
    # Nobody edited the data by hand, and the script gives the same answer every time.
    maker.write_accounts(tmp_path / "one.csv")
    maker.write_accounts(tmp_path / "two.csv")
    assert (tmp_path / "one.csv").read_bytes() == (tmp_path / "two.csv").read_bytes()
    assert (tmp_path / "one.csv").read_bytes() == SAMPLE.read_bytes()


def test_the_header_row_is_exactly_the_13_agreed_columns():
    # So there is no column for a person, a phone number, an email or a street address.
    with open(SAMPLE, newline="", encoding="utf-8") as accounts_file:
        assert next(csv.reader(accounts_file)) == HEADERS


def test_every_row_carries_the_three_made_up_marks():
    rows = sample_rows()
    assert len(rows) == 250
    for account_id, row in rows.items():
        assert re.fullmatch(r"FAKE-CTR-[0-9]{4}", account_id), account_id
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*\.example", row["Website"]), account_id
        assert row["Data"] == "Made up", account_id
    assert len({row["Website"] for row in rows.values()}) == 250


def test_the_website_is_the_company_name_as_a_web_address():
    # Small letters, a hyphen between words, "and" for "&", then .example.
    for account_id, row in sample_rows().items():
        words = row["Company"].lower().replace("&", "and").split()
        assert row["Website"] == "-".join(words) + ".example", account_id


def test_no_cell_holds_an_email_address_or_a_phone_number():
    rows = sample_rows()
    assert len(rows) == 250
    for account_id, row in rows.items():
        for header, cell in row.items():
            assert "@" not in cell, (account_id, header)
            # A phone number written with marks (555-123-4567) or as ten digits in a row.
            assert not re.search(r"[0-9]{3}[-. )][0-9]{3}[-. ][0-9]{4}|[0-9]{10}", cell), (account_id, header)


# Invented words that a web search on 2026-12-19 found already in use for something real.
WORDS_IN_REAL_USE = ["Wobblesprout"]


def test_no_company_uses_a_word_found_in_real_use():
    names = [row["Company"] for row in sample_rows().values()]
    assert len(names) == 250
    for word in WORDS_IN_REAL_USE:
        assert not any(name.split()[0] == word for name in names), word


def test_software_is_one_of_the_four_categories_or_empty():
    found = {row["Software in use"] for row in sample_rows().values()}
    assert found == {"contractor CRM", "field service app", "general CRM", "spreadsheets", ""}


def test_every_trade_appears_and_the_core_trades_are_the_majority():
    trades = [row["Trade"] for row in sample_rows().values()]
    assert set(trades) == {"roofing", "windows", "siding", "hvac", "plumbing", "landscaping"}
    assert sum(1 for trade in trades if trade in ("roofing", "windows", "siding")) > 125


SCORED_CELLS = [
    "Trade", "Employees", "HQ State", "Reviews", "Review growth %", "Job posting",
    "New location opened", "Franchise or location change", "Software in use",
]


@pytest.mark.parametrize(
    "on_the_limit, just_past, column, on_cell, past_cell, points, reason",
    [
        (1, 2, "Reviews", "150", "149", 10, "150 or more online reviews"),
        (3, 4, "Review growth %", "25", "24", 15, "Reviews grew 25% or more in 12 months"),
        (5, 6, "Job posting", "2026-09-20", "2026-09-19", 15, "Job posting in the last 90 days"),
        (7, 8, "New location opened", "2025-12-19", "2025-12-18", 15, "Opened a new location in the last 12 months"),
        (9, 10, "Franchise or location change", "2025-12-19", "2025-12-18", 10,
         "Franchise or location change in the last 12 months"),
    ],
)
def test_each_edge_pair_sits_on_its_limit_and_just_past_it(on_the_limit, just_past, column, on_cell, past_cell, points, reason):
    rows, results = sample_rows(), sample_results()
    on_row, past_row = rows[fake(on_the_limit)], rows[fake(just_past)]
    assert on_row[column] == on_cell
    assert past_row[column] == past_cell
    # The two are twins: every other cell the engine reads is the same.
    assert [on_row[cell] for cell in SCORED_CELLS if cell != column] == [past_row[cell] for cell in SCORED_CELLS if cell != column]
    on_result, past_result = results[fake(on_the_limit)], results[fake(just_past)]
    assert reason in on_result["reasons"]
    assert reason not in past_result["reasons"]
    assert on_result["score"] - past_result["score"] == points


def test_account_11_matches_everything_and_scores_100():
    row, result = sample_rows()[fake(11)], sample_results()[fake(11)]
    assert [row[cell] for cell in SCORED_CELLS if cell not in ("Employees", "HQ State")] == [
        "roofing", "320", "40", "2026-12-09", "2026-11-09", "2026-09-10", "contractor CRM",
    ]
    assert result["score"] == 100
    assert result["tier"] == "A"
    assert len(result["reasons"]) == 7
    assert result["why_now"] == (
        "Job posting, reported 2026-12-09. Also: opened a new location, reported 2026-11-09; "
        "franchise or location change, reported 2026-09-10."
    )


def test_account_12_matches_nothing_and_scores_zero():
    row, result = sample_rows()[fake(12)], sample_results()[fake(12)]
    assert [row[cell] for cell in SCORED_CELLS if cell not in ("Employees", "HQ State")] == [
        "landscaping", "40", "5", "2025-08-06", "2025-08-06", "2025-08-06", "spreadsheets",
    ]
    assert result["score"] == 0
    assert result["tier"] == "D"
    assert result["reasons"] == ["No rules matched"]
    assert result["why_now"] == "No trigger yet."
    assert result["unknown"] == []


def test_account_13_is_a_roofer_with_every_signal_unknown():
    row, result = sample_rows()[fake(13)], sample_results()[fake(13)]
    assert [row[cell] for cell in SCORED_CELLS if cell not in ("Employees", "HQ State")] == ["roofing", "", "", "", "", "", ""]
    assert result["score"] == 25
    assert result["tier"] == "D"
    assert result["unknown"] == [
        "review_growth_pct", "hiring_post", "new_location", "review_count", "franchise_change", "software",
    ]


ALASKA_IDS = [fake(number) for number in (50, 100, 150, 200, 250)]
TOO_SMALL_IDS = [fake(number) for number in (25, 125, 225)]
NO_COUNT_IDS = [fake(number) for number in (75, 175)]


def test_five_accounts_in_alaska_are_scored_with_no_region():
    rows, results = sample_rows(), sample_results()
    assert sorted(account_id for account_id, row in rows.items() if row["HQ State"] not in REGION_OF_STATE) == ALASKA_IDS
    for account_id in ALASKA_IDS:
        assert rows[account_id]["HQ State"] == "Alaska"
        assert results[account_id]["region"] is None
        assert results[account_id]["score"] is not None
    assert sum(1 for result in results.values() if result["region"] is None) == 5


def test_five_accounts_need_review_three_too_small_and_two_with_no_count():
    rows, results = sample_rows(), sample_results()
    not_scored = sorted(account_id for account_id, result in results.items() if result["score"] is None)
    assert not_scored == sorted(TOO_SMALL_IDS + NO_COUNT_IDS)
    for account_id in TOO_SMALL_IDS:
        assert 0 < int(rows[account_id]["Employees"]) < 10
        assert results[account_id]["note"].endswith("is below the smallest segment, Small crew (10 to 24).")
    for account_id in NO_COUNT_IDS:
        assert rows[account_id]["Employees"] == ""
        assert results[account_id]["note"] == "Needs review: no employee count."
    assert all(int(row["Employees"]) >= 10 for account_id, row in rows.items() if account_id not in not_scored)


def test_every_tier_and_each_trigger_text_appears():
    results = sample_results().values()
    assert {result["tier"] for result in results} == {"A", "B", "C", "D", None}
    lines = [result["why_now"] for result in results]
    for first_words in ["Job posting, reported", "Opened a new location, reported", "Franchise or location change, reported"]:
        assert any(line.startswith(first_words) for line in lines), first_words
    assert "No trigger yet." in lines


def worked_out_by_hand(row):
    """One account's score and reasons from its raw cells, using the points in the plan.

    The seven rules are written out again here on purpose, in the order of the
    plan's table, so this does not read the rules file or call the engine.
    """
    def days_old(cell):
        return (AS_OF - date.fromisoformat(cell)).days

    earned = []
    if row["Trade"] in ("roofing", "windows", "siding"):
        earned.append((25, "Core trade: roofing, windows or siding"))
    if row["Review growth %"] and int(row["Review growth %"]) >= 25:
        earned.append((15, "Reviews grew 25% or more in 12 months"))
    if row["Job posting"] and days_old(row["Job posting"]) <= 90:
        earned.append((15, "Job posting in the last 90 days"))
    if row["New location opened"] and days_old(row["New location opened"]) <= 365:
        earned.append((15, "Opened a new location in the last 12 months"))
    if row["Reviews"] and int(row["Reviews"]) >= 150:
        earned.append((10, "150 or more online reviews"))
    if row["Franchise or location change"] and days_old(row["Franchise or location change"]) <= 365:
        earned.append((10, "Franchise or location change in the last 12 months"))
    if row["Software in use"] in ("contractor CRM", "field service app"):
        earned.append((10, "Uses competitor software"))
    score = sum(points for points, _ in earned)
    tier = "A" if score >= 75 else "B" if score >= 55 else "C" if score >= 35 else "D"
    return score, tier, [reason for _, reason in earned] or ["No rules matched"]


def test_every_score_tier_and_reason_can_be_worked_out_again_from_the_raw_cells():
    rows, results = sample_rows(), sample_results()
    checked = 0
    for account_id, row in rows.items():
        result = results[account_id]
        if account_id in TOO_SMALL_IDS + NO_COUNT_IDS:
            assert (result["score"], result["tier"], result["reasons"]) == (None, None, [])
            continue
        assert (result["score"], result["tier"], result["reasons"]) == worked_out_by_hand(row), account_id
        checked += 1
    assert checked == 245


def test_the_command_scores_the_sample_end_to_end(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(score_csv, "OUTPUT_FOLDER", tmp_path / "output")  # the command only saves inside its output folder
    assert score_csv.main(["--buyer", str(DEMO), "--csv", str(SAMPLE), "--as-of", "2026-12-19"]) == 0
    printed = capsys.readouterr().out
    counts = re.search(r"Scored 250 accounts: A ([0-9]+), B ([0-9]+), C ([0-9]+), D ([0-9]+), needs review 5\n", printed)
    assert counts, printed[:200]
    assert all(int(count) > 0 for count in counts.groups())
    assert sum(int(count) for count in counts.groups()) == 245
    assert "Saved 250 results to output/contractor-demo-scores.csv (rules version 1, as of 2026-12-19)" in printed
    with open(tmp_path / "output" / "contractor-demo-scores.csv", newline="", encoding="utf-8") as scores_file:
        saved = list(csv.DictReader(scores_file))
    assert len(saved) == 250
    assert (saved[0]["rank"], saved[0]["score"], saved[0]["tier"]) == ("1", "100", "A")
    assert [row["score"] for row in saved[-5:]] == [""] * 5  # the five that need review come last


# ---- The README ----

README = DEMO.parent.parent / "README.md"


def test_the_readme_gives_the_command_and_the_tier_counts_of_a_real_run():
    readme = README.read_text(encoding="utf-8")
    # The command the end-to-end test above runs, word for word.
    assert "python score_csv.py --buyer buyers/contractor-demo --csv buyers/contractor-demo/accounts.csv --as-of 2026-12-19" in readme
    tiers = [result["tier"] for result in sample_results().values()]
    counts = "A {}, B {}, C {}, D {}, needs review {}".format(*(tiers.count(tier) for tier in ["A", "B", "C", "D", None]))
    assert counts in readme


def test_the_readme_gives_the_limit_and_the_points_of_all_seven_rules():
    # Each row of the README's table, as the plan has it: the signal, the words that give its limit, the points.
    readme = README.read_text(encoding="utf-8")
    for signal, limit_words, points in [
        ("Trade", ["roofing, windows or siding"], 25),
        ("Review growth", ["25% or more", "12 months"], 15),
        ("Hiring", ["job posting", "last 90 days"], 15),
        ("New location", ["last 12 months"], 15),
        ("Review volume", ["150 or more"], 10),
        ("Franchise or location change", ["franchise", "owner", "moved or merged", "last 12 months"], 10),
        ("Competitor software", ["contractor CRM", "field service app"], 10),
    ]:
        row = re.search(r"^\| {} \| (.*) \| {} \|$".format(re.escape(signal), points), readme, re.MULTILINE)
        assert row, signal
        for words in limit_words:
            assert words in row.group(1), (signal, words)


def test_the_readme_quotes_the_top_account_s_real_why_now_line():
    readme = README.read_text(encoding="utf-8")
    assert '"{}"'.format(sample_results()[fake(11)]["why_now"]) in readme


def test_the_readme_says_the_dates_are_fixed_and_what_a_later_day_does():
    readme = README.read_text(encoding="utf-8")
    assert "Every date is counted back from December 19, 2026" in readme
    # Scored as of a later day the triggers age. The README gives the real count for June 10, 2027.
    rules = load_buyer(DEMO)
    later = date(2027, 6, 10)
    accounts, _ = read_accounts(SAMPLE, rules, later)
    tier_a = sum(1 for result in score_accounts(accounts, rules, later) if result["tier"] == "A")
    assert 0 < tier_a < 23
    assert "counted from June 10, 2027, {} accounts reach Tier A, not 23".format(tier_a) in readme


def test_the_changelog_names_the_contractor_demo():
    changelog = (README.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "A second market: contractors" in changelog
    assert "buyers/contractor-demo/" in changelog
