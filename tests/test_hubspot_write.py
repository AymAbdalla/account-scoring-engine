"""Tests for writing the scores to HubSpot and reading them back (slice hs-4 of docs/plans/hubspot.md).

No test here touches the real HubSpot: tests/hubspot_stand_in.py plays its part.
Expected values come from the plan's table of fields and its rules for a run.
The scores are worked out by hand from buyers/northwind-demo/weights.yaml.
"""
import csv
import importlib.util
from datetime import date
from pathlib import Path

import pytest
import requests

import setup_hubspot
import write_hubspot
from hubspot_stand_in import ACCOUNT, ENVIRONMENT, PROPERTIES, READ, UPSERT, FakeHubSpot, FakeResponse, refusal, saved

PROJECT = Path(__file__).resolve().parent.parent
DEMO = PROJECT / "buyers" / "northwind-demo"
spec = importlib.util.spec_from_file_location("make_accounts", DEMO / "make_accounts.py")
maker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(maker)

FIRST, SECOND = "2026-12-17T12:00:00Z", "2026-12-17T13:30:00Z"
HEADER = ("Account ID,Company,Employees,HQ Country,Countries,Industry,"
          "Funding reported,New ops leader reported,Hiring surge reported,Last engaged\n")
HARBOR = "X-1,Harbor,1200,United States,4,logistics,2026-11-20,,,2026-12-05\n"  # 25 + 20 + 15 + 10 = 70, Tier B
LEAK = "Portal 12345678 refused pat-na1-test-key for Marker Person at https://app.hubspot.com/marker"


@pytest.fixture
def hubspot():
    """A stand-in on which setup has already run."""
    ready = FakeHubSpot()
    setup_hubspot.main(environ=ENVIRONMENT, http=ready, wait=lambda seconds: None)
    ready.requests.clear()
    ready.sent.clear()
    return ready


@pytest.fixture(scope="module")
def list_of_250(tmp_path_factory):
    path = tmp_path_factory.mktemp("accounts") / "250.csv"
    maker.write_accounts(path, date(2026, 12, 17))
    return path


def write_list(tmp_path, *rows):
    path = tmp_path / "accounts.csv"
    path.write_text(HEADER + "".join(rows), encoding="utf-8")
    return path


def run(hubspot, csv_path, at=FIRST, buyer=DEMO, as_of="2026-12-17", environ=ENVIRONMENT):
    """Run the command with the stand-in. Returns its exit code and the waits it asked for."""
    waits = []
    argv = ["--buyer", str(buyer), "--csv", str(csv_path), "--as-of", as_of]
    try:
        code = write_hubspot.main(argv, environ=environ, http=hubspot, wait=waits.append, now=lambda: at)
    except SystemExit as stopped:
        if isinstance(stopped.code, str):  # sys.exit(text) prints the text and exits with 1
            print(stopped.code)
            return 1, waits
        code = stopped.code
    return code or 0, waits


def upserts(hubspot):
    """The companies sent in each write, as lists of inputs."""
    return [body["inputs"] for request, body in zip(hubspot.requests, hubspot.sent, strict=True) if request == ("POST", UPSERT)]


def ranked_ids(csv_path):
    from scoring.csv_input import load_buyer, read_accounts, score_accounts
    rules = load_buyer(DEMO)
    accounts, _ = read_accounts(csv_path, rules, date(2026, 12, 17))
    return [result["id"] for result in score_accounts(accounts, rules, date(2026, 12, 17))]


# A good run.

def test_a_first_run_creates_every_company_in_ranking_order_100_at_a_time(hubspot, list_of_250, capsys):
    assert run(hubspot, list_of_250) == (0, [])
    assert [len(batch) for batch in upserts(hubspot)] == [100, 100, 50]
    assert [item["id"] for batch in upserts(hubspot) for item in batch] == ranked_ids(list_of_250)
    assert len(hubspot.companies) == 250
    printed = capsys.readouterr().out
    assert "250 new companies, 0 already there" in printed
    assert "Written 250, failed 0, not sent 0." in printed


def test_a_second_run_creates_none_and_updates_the_time(hubspot, list_of_250, capsys):
    assert run(hubspot, list_of_250)[0] == 0
    names = {i: company["name"] for i, company in hubspot.companies.items()}
    capsys.readouterr()
    assert run(hubspot, list_of_250, at=SECOND)[0] == 0
    assert "0 new companies, 250 already there" in capsys.readouterr().out
    assert {i: company["name"] for i, company in hubspot.companies.items()} == names
    assert {company["engine_last_scored"] for company in hubspot.companies.values()} == {SECOND}


def test_every_field_of_a_scored_company(hubspot, tmp_path):
    assert run(hubspot, write_list(tmp_path, HARBOR))[0] == 0
    assert hubspot.companies == {"X-1": {
        "engine_sample_id": "X-1",
        "name": "Harbor",
        "engine_score": "70",
        "engine_tier": "B",
        "engine_segment": "Enterprise",
        "engine_region": "North America",
        "engine_top_reasons": ("Operations-heavy industry; Raised funding in the last 6 months; "
                               "Operates in 2 or more countries; Engaged in the last 30 days"),
        "engine_why_now": "Raised funding, reported 2026-11-20. Also: last engaged on 2026-12-05.",
        "engine_review_note": "",
        "engine_last_scored": FIRST,
    }}


def test_an_account_that_needs_review_has_a_note_and_no_score(hubspot, tmp_path):
    assert run(hubspot, write_list(tmp_path, HARBOR.replace("1200", "30")))[0] == 0
    company = hubspot.companies["X-1"]
    assert company["engine_review_note"] == "Needs review: 30 employees is below the smallest segment, SMB (50 to 199)."
    assert company["engine_region"] == "North America"
    for emptied in ["engine_score", "engine_tier", "engine_segment", "engine_top_reasons", "engine_why_now"]:
        assert company[emptied] == ""


def test_an_account_that_loses_its_employee_count_loses_its_old_score(hubspot, tmp_path):
    assert run(hubspot, write_list(tmp_path, HARBOR))[0] == 0
    assert run(hubspot, write_list(tmp_path, HARBOR.replace("1200", "")), at=SECOND)[0] == 0
    company = hubspot.companies["X-1"]
    assert company["engine_review_note"] == "Needs review: no employee count."
    for emptied in ["engine_score", "engine_tier", "engine_segment", "engine_top_reasons", "engine_why_now"]:
        assert company[emptied] == ""


@pytest.mark.parametrize("country", ["", "Iceland"])
def test_an_account_whose_country_is_unknown_keeps_the_region_it_had(hubspot, tmp_path, country):
    assert run(hubspot, write_list(tmp_path, HARBOR))[0] == 0
    assert run(hubspot, write_list(tmp_path, HARBOR.replace("United States", country)), at=SECOND)[0] == 0
    assert hubspot.companies["X-1"]["engine_region"] == "North America"
    assert hubspot.companies["X-1"]["engine_last_scored"] == SECOND


def test_a_name_changed_by_hand_is_left_alone(hubspot, tmp_path):
    path = write_list(tmp_path, HARBOR)
    assert run(hubspot, path)[0] == 0
    hubspot.companies["X-1"]["name"] = "Renamed by a person"
    assert run(hubspot, path, at=SECOND)[0] == 0
    assert hubspot.companies["X-1"]["name"] == "Renamed by a person"
    assert "name" not in upserts(hubspot)[-1][0]["properties"]


def test_a_run_only_ever_reads_and_upserts(hubspot, list_of_250):
    assert run(hubspot, list_of_250)[0] == 0
    assert set(hubspot.requests) == {("GET", ACCOUNT), ("GET", PROPERTIES), ("POST", READ), ("POST", UPSERT)}
    assert hubspot.requests[0] == ("GET", ACCOUNT)
    assert not any("owner" in name for batch in upserts(hubspot) for item in batch for name in item["properties"])


# One bad record means nothing is sent.

def changed_seller(tmp_path, *changes):
    text = (DEMO / "weights.yaml").read_text(encoding="utf-8")
    for old, new in changes:
        assert text.count(old) == 1
        text = text.replace(old, new)
    folder = tmp_path / "seller"
    folder.mkdir()
    (folder / "weights.yaml").write_text(text, encoding="utf-8")
    return folder


def test_a_repeated_id_sends_nothing(hubspot, tmp_path, capsys):
    assert run(hubspot, write_list(tmp_path, HARBOR, HARBOR))[0] == 1
    assert hubspot.requests == []
    assert 'id "X-1" is already used on row 2' in capsys.readouterr().out


def test_ids_that_differ_only_in_capitals_send_nothing(hubspot, tmp_path, capsys):
    assert run(hubspot, write_list(tmp_path, HARBOR, HARBOR.replace("X-1", "x-1")))[0] == 1
    assert hubspot.requests == []
    assert 'Sample ids "X-1" and "x-1" differ only in capitals' in capsys.readouterr().out


def test_text_at_the_limit_is_sent_and_one_character_more_sends_nothing(hubspot, tmp_path, capsys):
    good = write_list(tmp_path, HARBOR.replace("Harbor", "n" * 65_536))
    assert run(hubspot, good)[0] == 0
    hubspot.requests.clear()
    assert run(hubspot, write_list(tmp_path, HARBOR.replace("Harbor", "n" * 65_537)))[0] == 1
    assert hubspot.requests == []
    assert 'Sample id "X-1": Company name is 65,537 characters; HubSpot takes 65,536' in capsys.readouterr().out


@pytest.mark.parametrize("old, new, expected", [
    ("  - name: B\n", "  - name: Bee\n", 'Sample id "X-1": Tier "Bee" is not one of its choices'),
    ("  - name: Enterprise\n", "  - name: Big\n", 'Sample id "X-1": Segment "Big" is not one of its choices'),
    ("  North America:\n", "  Americas:\n", 'Sample id "X-1": Region "Americas" is not one of its choices'),
    ("    reason: Operations-heavy industry\n", "    reason: {}\n".format("r" * 65_536), 'Sample id "X-1": Top Reasons is'),
    ("    why_now: Raised funding, reported {date}\n", "    why_now: " + "w" * 65_536 + " {date}\n", 'Sample id "X-1": Why Now is'),
])
def test_a_value_hubspot_would_refuse_sends_nothing(hubspot, tmp_path, capsys, old, new, expected):
    assert run(hubspot, write_list(tmp_path, HARBOR), buyer=changed_seller(tmp_path, (old, new)))[0] == 1
    assert hubspot.requests == []
    printed = capsys.readouterr().out
    assert expected in printed and "Nothing was sent" in printed


def test_a_sample_id_that_is_too_long_sends_nothing(hubspot, tmp_path, capsys):
    assert run(hubspot, write_list(tmp_path, HARBOR.replace("X-1", "i" * 65_537)))[0] == 1
    assert hubspot.requests == []
    # The id itself is cut to 40 characters in the message.
    assert 'Sample id "{}...": Sample ID is 65,537 characters'.format("i" * 40) in capsys.readouterr().out


def test_a_score_too_big_to_be_a_number_sends_nothing(hubspot, tmp_path, capsys):
    # Each is a real number, but together they pass the largest one a computer can hold.
    buyer = changed_seller(tmp_path, ("    points: 25\n", "    points: 1.5e+308\n"), ("    points: 20\n", "    points: 1.5e+308\n"))
    assert run(hubspot, write_list(tmp_path, HARBOR), buyer=buyer)[0] == 1
    assert hubspot.requests == []
    assert 'Sample id "X-1": Score is not a number.' in capsys.readouterr().out


def test_a_bad_list_or_a_missing_file_sends_nothing(hubspot, tmp_path, capsys):
    assert run(hubspot, write_list(tmp_path, HARBOR.replace("1200", "many")))[0] == 1
    assert run(hubspot, tmp_path / "missing.csv")[0] == 1
    assert run(hubspot, write_list(tmp_path, HARBOR), as_of="17/12/2026")[0] == 1
    printed = capsys.readouterr().out
    assert '"many" is not a whole number' in printed and "missing.csv" in printed and '--as-of "17/12/2026"' in printed
    assert hubspot.requests == []


def test_a_field_with_no_column_is_named(hubspot, tmp_path, capsys):
    path = write_list(tmp_path, HARBOR)
    path.write_text(path.read_text().replace("Industry", "Industy"))
    run(hubspot, path)
    assert "industry (looked for: Industry, industry)" in capsys.readouterr().out


# Before the first write.

@pytest.mark.parametrize("account_type", ["STANDARD", "SANDBOX", None])
def test_nothing_is_written_to_an_account_that_is_not_a_test_account(hubspot, tmp_path, account_type):
    hubspot.account_type = account_type
    assert run(hubspot, write_list(tmp_path, HARBOR))[0] == 1
    assert hubspot.requests == [("GET", ACCOUNT)]


def test_nothing_is_written_when_a_property_is_wrong(hubspot, tmp_path, capsys):
    hubspot.named("engine_sample_id")["hasUniqueValue"] = False
    assert run(hubspot, write_list(tmp_path, HARBOR))[0] == 1
    assert hubspot.changes == []
    printed = capsys.readouterr().out
    assert "Sample ID: is not unique" in printed and "Nothing was written." in printed


def unfinished_lookup():
    """HubSpot answers, but says nothing about one of the ids it was asked for."""
    status, answer = saved("read_some_missing")
    return FakeResponse(status, {**answer, "results": [], "errors": []})


def other_error_lookup():
    status, answer = saved("read_some_missing")
    return FakeResponse(status, {**answer, "results": [], "errors": [{"category": "INTERNAL_ERROR", "context": {"ids": ["X-1"]}}]})


@pytest.mark.parametrize("answer", [unfinished_lookup(), other_error_lookup(), refusal(403, "MISSING_SCOPES"), FakeResponse(200, None)])
def test_nothing_is_written_when_the_lookup_is_not_clear(hubspot, tmp_path, capsys, answer):
    # Guessing "new" here would send a name, and overwrite one a person had changed.
    hubspot.companies["X-1"] = {"engine_sample_id": "X-1", "name": "Renamed by a person"}
    hubspot.planned = {("POST", READ): [answer]}
    assert run(hubspot, write_list(tmp_path, HARBOR))[0] == 1
    assert hubspot.changes == []
    assert hubspot.companies["X-1"]["name"] == "Renamed by a person"
    assert "Nothing was written." in capsys.readouterr().out


# When a batch fails.

def test_a_refused_second_batch_is_counted_and_a_rerun_completes(hubspot, list_of_250, capsys):
    hubspot.planned = {("POST", UPSERT): [None, refusal(400, "VALIDATION_ERROR", LEAK)]}
    assert run(hubspot, list_of_250)[0] == 1
    printed = capsys.readouterr().out
    assert "Written 100, failed 100, not sent 50." in printed
    assert "HTTP 400, VALIDATION_ERROR" in printed
    assert len(upserts(hubspot)) == 2 and len(hubspot.companies) == 100
    assert run(hubspot, list_of_250, at=SECOND)[0] == 0
    printed = capsys.readouterr().out
    assert "150 new companies, 100 already there" in printed
    assert "Written 250, failed 0, not sent 0." in printed
    assert len(hubspot.companies) == 250


def test_when_40_of_the_second_batch_are_refused_only_those_fail(hubspot, list_of_250, capsys):
    ids = ranked_ids(list_of_250)
    hubspot.refused_ids = set(ids[120:160])
    assert run(hubspot, list_of_250)[0] == 1
    printed = capsys.readouterr().out
    assert "Written 160, failed 40, not sent 50." in printed
    assert "HTTP 207, VALIDATION_ERROR" in printed
    assert "{}: not in HubSpot".format(ids[120]) in printed
    assert ids[119] + ":" not in printed
    assert "and 30 more" in printed  # ten are named
    hubspot.refused_ids = set()
    assert run(hubspot, list_of_250, at=SECOND)[0] == 0
    assert len(hubspot.companies) == 250


def test_old_values_do_not_count_as_written(hubspot, list_of_250, capsys):
    # All 250 are there from an earlier run, with the same scores. Only the time differs.
    assert run(hubspot, list_of_250)[0] == 0
    hubspot.planned = {("POST", UPSERT): [refusal(400, "VALIDATION_ERROR")]}
    capsys.readouterr()
    assert run(hubspot, list_of_250, at=SECOND)[0] == 1
    printed = capsys.readouterr().out
    assert "Written 0, failed 100, not sent 150." in printed
    assert "{}: Last Scored does not match".format(ranked_ids(list_of_250)[0]) in printed


def test_a_write_that_was_saved_but_never_answered_counts_as_written(hubspot, tmp_path, capsys):
    answer = hubspot.answer

    def lose_the_answer(method, path, body):
        result = answer(method, path, body)
        if path == UPSERT:
            raise requests.exceptions.ReadTimeout(LEAK)
        return result

    hubspot.answer = lose_the_answer
    assert run(hubspot, write_list(tmp_path, HARBOR)) == (0, [2, 4, 8, 16])
    assert len(hubspot.companies) == 1
    assert "Written 1, failed 0, not sent 0." in capsys.readouterr().out


def test_the_counts_are_printed_when_reading_back_fails(hubspot, list_of_250, capsys):
    lookups = [None] * 3
    hubspot.planned = {("POST", READ): lookups + [None, refusal(403, "MISSING_SCOPES", LEAK)]}
    assert run(hubspot, list_of_250)[0] == 1
    assert "Written 100, failed 100, not sent 50." in capsys.readouterr().out


def test_the_counts_are_printed_after_an_error_nobody_expected(hubspot, list_of_250, capsys):
    hubspot.planned = {("POST", UPSERT): [None, RuntimeError(LEAK)]}
    assert run(hubspot, list_of_250)[0] == 1
    assert "Written 100, failed 100, not sent 50." in capsys.readouterr().out


# Reading back.

def late_by(hubspot, reads):
    """After a write, HubSpot keeps giving the old answer for this many reads."""
    read, left = hubspot.read, [reads]

    def late(body):
        if hubspot.changes and left[0]:
            left[0] -= 1
            return unfinished(body)
        return read(body)

    def unfinished(body):
        now, hubspot.companies = hubspot.companies, {}
        try:
            return read(body)
        finally:
            hubspot.companies = now

    hubspot.read = late


def test_a_company_that_shows_up_late_is_read_again(hubspot, tmp_path, capsys):
    late_by(hubspot, 3)
    code, waits = run(hubspot, write_list(tmp_path, HARBOR))
    assert code == 0 and len(waits) == 3
    assert "Written 1, failed 0, not sent 0." in capsys.readouterr().out


def test_after_three_more_reads_it_is_a_failure(hubspot, tmp_path, capsys):
    late_by(hubspot, 4)
    code, waits = run(hubspot, write_list(tmp_path, HARBOR))
    assert code == 1 and len(waits) == 3
    assert "Written 0, failed 1, not sent 0." in capsys.readouterr().out


def saves_as(hubspot, **changes):
    """HubSpot says yes, but keeps something else."""
    upsert = hubspot.upsert

    def save(body):
        answer = upsert(body)
        for company in hubspot.companies.values():
            company.update(changes)
        return answer

    hubspot.upsert = save


@pytest.mark.parametrize("changes, label", [
    ({"engine_score": "71"}, "Score"), ({"engine_score": None}, "Score"), ({"engine_score": "Marker"}, "Score"),
    ({"engine_tier": "A"}, "Tier"), ({"engine_segment": ""}, "Segment"), ({"engine_region": "EMEA"}, "Region"),
    ({"engine_top_reasons": "Marker"}, "Top Reasons"), ({"engine_why_now": "Marker"}, "Why Now"),
    ({"engine_review_note": "Marker"}, "Review Note"), ({"engine_last_scored": "2026-12-17T12:00:01Z"}, "Last Scored"),
    ({"engine_last_scored": "Marker"}, "Last Scored"), ({"name": "Marker"}, "Company name"),
])
def test_a_field_that_was_saved_differently_is_a_failure(hubspot, tmp_path, capsys, changes, label):
    saves_as(hubspot, **changes)
    assert run(hubspot, write_list(tmp_path, HARBOR))[0] == 1
    printed = capsys.readouterr().out
    assert "X-1: {} does not match".format(label) in printed
    assert "Marker" not in printed
    assert "Written 0, failed 1, not sent 0." in printed


@pytest.mark.parametrize("changes", [
    {"engine_score": "70.0"}, {"engine_score": "7E1"}, {"engine_review_note": None},
    {"engine_last_scored": "2026-12-17T12:00:00.000Z"}, {"engine_last_scored": "2026-12-17T07:00:00-05:00"},
])
def test_the_same_value_written_another_way_still_matches(hubspot, tmp_path, changes):
    saves_as(hubspot, **changes)
    assert run(hubspot, write_list(tmp_path, HARBOR))[0] == 0


# What is shown.

@pytest.mark.parametrize("path, position", [(READ, 0), (READ, 1), (UPSERT, 0)])
@pytest.mark.parametrize("answer", [
    refusal(403, "MISSING_SCOPES", LEAK), refusal(400, LEAK, LEAK), FakeResponse(400, None), FakeResponse(200, [LEAK]),
    FakeResponse(200, {"results": [LEAK]}), FakeResponse(200, {"results": [{"properties": LEAK}]}),
    FakeResponse(200, {"results": [{"properties": {"engine_sample_id": LEAK}}]}),
    FakeResponse(207, {"results": [], "errors": [{"category": LEAK, "message": LEAK, "context": {"ids": [LEAK]}}]}),
    FakeResponse(207, {"results": [], "errors": [LEAK]}), FakeResponse(207, {"results": [], "errors": LEAK}),
    FakeResponse(207, {"results": [], "errors": [{"category": "OBJECT_NOT_FOUND", "context": {"ids": [[LEAK]]}}]}),
    RuntimeError(LEAK),
])
def test_no_message_repeats_what_hubspot_wrote(hubspot, tmp_path, capsys, path, position, answer):
    hubspot.planned = {("POST", path): [None] * position + [answer]}
    assert run(hubspot, write_list(tmp_path, HARBOR))[0] == 1
    printed = capsys.readouterr().out
    assert "HubSpot" in printed
    for private in ["12345678", "pat-", "test-key", "Marker", "hubspot.com", "https://", "Made-up message", "9000000"]:
        assert private not in printed


def test_control_characters_in_an_id_are_not_printed(hubspot, tmp_path, capsys):
    hubspot.refused_ids = {"X\x1b[2J-1"}
    assert run(hubspot, write_list(tmp_path, HARBOR.replace("X-1", "X\x1b[2J-1")))[0] == 1
    printed = capsys.readouterr().out
    assert "X[2J-1: not in HubSpot" in printed and "\x1b" not in printed


def test_a_missing_key_is_named(hubspot, tmp_path, capsys):
    assert run(hubspot, write_list(tmp_path, HARBOR), environ={})[0] == 1
    assert "HUBSPOT_SERVICE_KEY" in capsys.readouterr().out
    assert hubspot.requests == []


def test_the_time_of_a_run_is_the_computers_own_in_utc():
    from datetime import datetime, timezone
    before = datetime.now(timezone.utc).replace(microsecond=0)
    assert before <= datetime.fromisoformat(write_hubspot.utc_now()) <= datetime.now(timezone.utc)
    assert write_hubspot.utc_now().endswith("Z")
