"""Tests for the 250 made-up accounts with fresh dates (slice hs-3 of docs/plans/hubspot.md).

The numbers come from the plan: 250 accounts, the same companies, scores and
tiers on any day, and no date within two days of an age limit.
"""
import csv
import importlib.util
from datetime import date, timedelta
from pathlib import Path

import pytest

from scoring.csv_input import load_buyer, read_accounts, score_accounts

DEMO = Path(__file__).resolve().parent.parent / "buyers" / "northwind-demo"
# The folder name has a hyphen, so Python can't import the script by name.
spec = importlib.util.spec_from_file_location("make_accounts", DEMO / "make_accounts.py")
maker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(maker)

DAY = date(2026, 12, 17)
AGE_LIMITS = {"Funding reported": 183, "New ops leader reported": 365, "Hiring surge reported": 183, "Last engaged": 30}


def rows_for(tmp_path, as_of):
    path = tmp_path / "{}.csv".format(as_of)
    maker.write_accounts(path, as_of)
    with open(path, newline="", encoding="utf-8") as accounts_file:
        return list(csv.DictReader(accounts_file))


def scores_for(tmp_path, made_on, scored_on):
    path = tmp_path / "{}.csv".format(made_on)
    maker.write_accounts(path, made_on)
    rules = load_buyer(DEMO)
    accounts, missing = read_accounts(path, rules, scored_on)
    assert missing == []
    return score_accounts(accounts, rules, scored_on)


def without_the_line(results):
    return [{key: value for key, value in result.items() if key != "why_now"} for result in results]


def test_there_are_250_accounts_with_their_own_ids_and_names(tmp_path):
    rows = rows_for(tmp_path, DAY)
    assert len(rows) == 250
    ids = {row["Account ID"].casefold() for row in rows}
    assert len(ids) == 250  # different even without capitals, because HubSpot counts those as two companies
    assert len({row["Company"] for row in rows}) == 250
    assert not any(i.startswith("probe-") for i in ids)
    with open(DEMO / "accounts.csv", newline="", encoding="utf-8") as accounts_file:
        small_example = {row["Account ID"].casefold() for row in csv.DictReader(accounts_file)}
    assert not ids & small_example  # or two different companies would share a record in HubSpot


def test_two_runs_for_the_same_day_give_the_same_file(tmp_path):
    maker.write_accounts(tmp_path / "one.csv", DAY)
    maker.write_accounts(tmp_path / "two.csv", DAY)
    assert (tmp_path / "one.csv").read_bytes() == (tmp_path / "two.csv").read_bytes()
    assert len((tmp_path / "one.csv").read_text(encoding="utf-8").splitlines()) == 251


def test_200_days_later_only_the_dates_have_moved(tmp_path):
    later = DAY + timedelta(days=200)
    moved = 0
    for before, after in zip(rows_for(tmp_path, DAY), rows_for(tmp_path, later), strict=True):
        for column in before:
            if column in AGE_LIMITS and before[column]:
                assert date.fromisoformat(after[column]) - date.fromisoformat(before[column]) == timedelta(days=200)
                moved += 1
            else:
                assert after[column] == before[column]
    assert moved > 250
    assert without_the_line(scores_for(tmp_path, DAY, DAY)) == without_the_line(scores_for(tmp_path, later, later))


def test_every_tier_trigger_and_special_case_appears(tmp_path):
    results = scores_for(tmp_path, DAY, DAY)
    assert {result["tier"] for result in results} == {"A", "B", "C", "D", None}
    lines = [result["why_now"] for result in results]
    for first_words in ["Raised funding, reported", "New operations leader, reported", "Hiring surge, reported", "Last engaged on"]:
        assert any(line.startswith(first_words) for line in lines), first_words
    assert "No trigger yet." in lines
    notes = {result["note"] for result in results if result["score"] is None}
    assert "Needs review: no employee count." in notes
    assert any("is below the smallest segment" in note for note in notes)
    assert any(result["region"] is None and result["score"] is not None for result in results)


def test_the_readme_gives_the_counts_of_a_real_run(tmp_path):
    tiers = [result["tier"] for result in scores_for(tmp_path, DAY, DAY)]
    counts = "A {}, B {}, C {}, D {}, needs review {}".format(*(tiers.count(tier) for tier in ["A", "B", "C", "D", None]))
    assert counts in (DEMO.parent.parent / "README.md").read_text(encoding="utf-8")


def test_no_date_is_within_two_days_of_its_age_limit(tmp_path):
    checked = 0
    for row in rows_for(tmp_path, DAY):
        for column, limit in AGE_LIMITS.items():
            if row[column]:
                days = (DAY - date.fromisoformat(row[column])).days
                assert abs(days - limit) > 2, (row["Account ID"], column, days)
                checked += 1
    assert checked > 250


@pytest.mark.parametrize("scored_on", [DAY - timedelta(days=1), DAY + timedelta(days=1)])
def test_a_run_that_crosses_midnight_gives_the_same_result(tmp_path, scored_on):
    # A day earlier happens too: two computers can be in different time zones.
    assert scores_for(tmp_path, DAY, scored_on) == scores_for(tmp_path, DAY, DAY)


def test_the_command_dates_the_accounts_back_from_the_day_it_is_given(tmp_path, capsys):
    path = tmp_path / "new folder" / "accounts.csv"
    assert maker.main(["--as-of", "2026-12-17"], path) == 0
    maker.write_accounts(tmp_path / "expected.csv", DAY)
    assert path.read_bytes() == (tmp_path / "expected.csv").read_bytes()
    assert "Wrote 250 accounts" in capsys.readouterr().out


def test_the_command_dates_the_accounts_back_from_today_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(maker, "today", lambda: DAY)
    assert maker.main([], tmp_path / "default.csv") == 0
    maker.write_accounts(tmp_path / "expected.csv", DAY)
    assert (tmp_path / "default.csv").read_bytes() == (tmp_path / "expected.csv").read_bytes()


def test_the_command_refuses_a_bad_date_and_writes_nothing(tmp_path, capsys):
    assert maker.main(["--as-of", "17/12/2026"], tmp_path / "bad.csv") == 1
    assert '--as-of "17/12/2026" is not a date written like 2026-12-05.' in capsys.readouterr().out
    assert not (tmp_path / "bad.csv").exists()


def test_the_accounts_are_saved_where_git_ignores_them():
    assert maker.OUTPUT_PATH == DEMO.parent.parent / "output" / "northwind-demo-accounts.csv"
