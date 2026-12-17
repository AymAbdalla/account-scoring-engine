"""Tests for connecting to HubSpot, creating its fields and checking them (slice hs-1 of docs/plans/hubspot.md).

No test here touches the real HubSpot: tests/hubspot_stand_in.py plays its part.
Expected values come from the plan: one group, nine properties, and which
account types, permissions and property mistakes must stop a command.
"""
import json
import re

import pytest
import requests
import yaml

import check_hubspot
import setup_hubspot
from hubspot.client import HubSpot, HubSpotError, load_definition, read_key
from hubspot_stand_in import (
    ACCOUNT, ANSWERS_PATH, ENVIRONMENT, GROUPS, KEY, PROPERTIES, FakeHubSpot, FakeResponse, refusal, saved,
)

NINE_LABELS = ["Sample ID", "Score", "Tier", "Segment", "Region", "Top Reasons", "Why Now", "Review Note", "Last Scored"]
LEAK = "Portal 12345678 refused pat-na1-test-key for Marker Person at https://app.hubspot.com/marker"


def run(command, hubspot, environ=ENVIRONMENT):
    """Run a command with the stand-in. Returns its exit code and the waits it asked for."""
    waits = []
    try:
        command.main(environ=environ, http=hubspot, wait=waits.append)
    except SystemExit as stopped:
        if isinstance(stopped.code, str):  # sys.exit(text) prints the text and exits with 1
            print(stopped.code)
            return 1, waits
        return stopped.code or 0, waits
    return 0, waits


@pytest.fixture
def ready():
    """A stand-in on which setup has already run."""
    hubspot = FakeHubSpot()
    assert run(setup_hubspot, hubspot)[0] == 0
    hubspot.requests.clear()
    return hubspot


# The field list.

def test_the_definition_holds_the_nine_properties_of_the_plan():
    properties = load_definition()["properties"]
    assert [p["label"] for p in properties] == NINE_LABELS
    assert all(p["name"].startswith("engine_") for p in properties)
    assert [p["label"] for p in properties if p.get("hasUniqueValue")] == ["Sample ID"]


def test_the_dropdown_choices_are_the_ones_in_the_sellers_rules():
    with open("buyers/northwind-demo/weights.yaml", encoding="utf-8") as rules_file:
        rules = yaml.safe_load(rules_file)
    choices = {p["label"]: p["choices"] for p in load_definition()["properties"] if "choices" in p}
    assert choices == {
        "Tier": [tier["name"] for tier in rules["tiers"]],
        "Segment": [segment["name"] for segment in rules["segments"]],
        "Region": rules["regions"],
    }


# Setup.

def test_setup_creates_the_group_and_nine_properties_sample_id_first(capsys):
    hubspot = FakeHubSpot()
    assert run(setup_hubspot, hubspot)[0] == 0
    assert hubspot.changes == [("POST", GROUPS)] + [("POST", PROPERTIES)] * 9
    created = [body for (method, _), body in zip(hubspot.requests, hubspot.sent) if method == "POST"]
    assert created[0] == {"name": "engine_account_scoring", "label": "Account Scoring"}
    assert [body["label"] for body in created[1:]] == NINE_LABELS
    assert created[1]["hasUniqueValue"] is True
    tier = created[3]
    assert tier["groupName"] == "engine_account_scoring"
    assert (tier["type"], tier["fieldType"]) == ("enumeration", "select")
    assert tier["options"][0] == {"label": "A", "value": "A", "displayOrder": 0, "hidden": False}
    assert [option["value"] for option in tier["options"]] == ["A", "B", "C", "D"]
    assert "Created 9 properties; 0 were already there." in capsys.readouterr().out


def test_a_second_setup_creates_nothing(ready, capsys):
    assert run(setup_hubspot, ready)[0] == 0
    assert ready.changes == []
    assert "Created 0 properties; 9 were already there." in capsys.readouterr().out


def test_setup_creates_only_what_is_missing(ready):
    ready.properties = [p for p in ready.properties if p["name"] != "engine_why_now"]
    assert run(setup_hubspot, ready)[0] == 0
    assert ready.changes == [("POST", PROPERTIES)]
    assert ready.named("engine_why_now")["fieldType"] == "textarea"


def test_setup_stops_before_the_rest_when_sample_id_did_not_come_out_unique(capsys):
    # HubSpot says yes, but the saved property is not unique.
    hubspot = FakeHubSpot()
    create = hubspot.create
    hubspot.create = lambda existing, new, exists: create(
        existing, {**new, **({"hasUniqueValue": False} if "type" in new else {})}, exists)
    assert run(setup_hubspot, hubspot)[0] == 1
    assert hubspot.changes == [("POST", GROUPS), ("POST", PROPERTIES)]
    assert "Sample ID" in capsys.readouterr().out


def test_setup_changes_nothing_when_an_existing_property_is_wrong(ready, capsys):
    ready.properties = [p for p in ready.properties if p["name"] != "engine_why_now"]
    ready.named("engine_score")["type"] = "string"
    assert run(setup_hubspot, ready)[0] == 1
    assert ready.changes == []
    printed = capsys.readouterr().out
    assert "Score" in printed and "by hand" in printed


def test_setup_names_the_property_hubspot_refuses(capsys):
    hubspot = FakeHubSpot(planned={("POST", PROPERTIES): [refusal(400, "VALIDATION_ERROR", LEAK)]})
    assert run(setup_hubspot, hubspot)[0] == 1
    printed = capsys.readouterr().out
    assert '"Sample ID"' in printed and "HTTP 400" in printed and "VALIDATION_ERROR" in printed


def test_setup_carries_on_when_a_first_try_was_saved_but_never_answered():
    # The group is created, the answer is lost, and the second try says it already exists.
    hubspot = FakeHubSpot()
    answer = hubspot.answer

    def lose_the_first_answer(method, path, body):
        result = answer(method, path, body)
        if (method, path) == ("POST", GROUPS) and result.status_code == 201:
            raise requests.exceptions.ReadTimeout(LEAK)
        return result

    hubspot.answer = lose_the_first_answer
    assert run(setup_hubspot, hubspot)[0] == 0
    assert len(hubspot.properties) == 10  # HubSpot's own company name, and the nine


# The check.

def test_the_check_passes_after_setup_and_only_reads(ready, capsys):
    assert run(check_hubspot, ready)[0] == 0
    assert ready.changes == []
    assert "All 9 properties are there" in capsys.readouterr().out


def test_the_check_passes_on_the_properties_the_real_account_sent_back():
    hubspot = FakeHubSpot()
    hubspot.properties = saved("engine_properties")[1]["results"]
    assert run(check_hubspot, hubspot)[0] == 0


def drop_property(hubspot):
    hubspot.properties = [p for p in hubspot.properties if p["name"] != "engine_tier"]


def change(name, **values):
    return lambda hubspot: hubspot.named(name).update(values)


def drop_choice(hubspot):
    hubspot.named("engine_tier")["options"].pop()


def add_choice(hubspot):
    hubspot.named("engine_tier")["options"].append({"label": "Marker", "value": "Marker", "displayOrder": 9, "hidden": False})


@pytest.mark.parametrize("damage, expected", [
    (drop_property, "Tier: this property does not exist"),
    (change("engine_score", type="string"), "Score: has the wrong type"),
    (change("engine_why_now", fieldType="text"), "Why Now: has the wrong type"),
    (drop_choice, 'Tier: the choice "D" is missing'),
    (add_choice, "Tier: has a choice the engine does not know"),
    (change("engine_sample_id", hasUniqueValue=False), "Sample ID: is not unique"),
])
def test_the_check_names_what_is_wrong_with_a_property(ready, capsys, damage, expected):
    damage(ready)
    assert run(check_hubspot, ready)[0] == 1
    printed = capsys.readouterr().out
    assert expected in printed
    assert "Marker" not in printed
    assert ready.changes == []


# The key and the account.

@pytest.mark.parametrize("command", [setup_hubspot, check_hubspot])
def test_a_missing_key_is_named(command, capsys):
    hubspot = FakeHubSpot()
    assert run(command, hubspot, environ={})[0] == 1
    assert "HUBSPOT_SERVICE_KEY" in capsys.readouterr().out
    assert hubspot.requests == []


@pytest.mark.parametrize("key", ['"pat-na1-marker"', "pat-na1 marker", "pat-na1-mark\u00e9r"])
def test_a_badly_copied_key_is_named_without_showing_it(key):
    with pytest.raises(HubSpotError, match="HUBSPOT_SERVICE_KEY") as caught:
        read_key({"HUBSPOT_SERVICE_KEY": key})
    assert "pat-" not in str(caught.value)


def test_the_key_is_read_without_the_spaces_around_it():
    assert read_key({"HUBSPOT_SERVICE_KEY": " pat-na1-test-key\n"}) == KEY


@pytest.mark.parametrize("command", [setup_hubspot, check_hubspot])
def test_a_wrong_key_is_named(command, capsys):
    hubspot = FakeHubSpot(planned={("GET", ACCOUNT): [FakeResponse(*saved("wrong_key"))]})
    assert run(command, hubspot)[0] == 1
    printed = capsys.readouterr().out
    assert "did not accept the key" in printed and "HTTP 401" in printed and "INVALID_AUTHENTICATION" in printed
    assert hubspot.requests == [("GET", ACCOUNT)]


@pytest.mark.parametrize("command", [setup_hubspot, check_hubspot])
@pytest.mark.parametrize("account_type", ["STANDARD", "SANDBOX", "APP_DEVELOPER", "developer_test", "", None, ["DEVELOPER_TEST"]])
def test_any_other_kind_of_account_is_refused_before_anything_else_is_asked(command, account_type, capsys):
    hubspot = FakeHubSpot(account_type=account_type)
    assert run(command, hubspot)[0] == 1
    assert hubspot.requests == [("GET", ACCOUNT)]
    assert "developer test account" in capsys.readouterr().out


@pytest.mark.parametrize("command", [setup_hubspot, check_hubspot])
@pytest.mark.parametrize("answer", [
    refusal(403, "MISSING_SCOPES", LEAK), FakeResponse(200, None), FakeResponse(200, []), FakeResponse(200, {}),
    FakeResponse(302, None),
])
def test_an_account_that_will_not_say_what_it_is_is_refused(command, answer, capsys):
    hubspot = FakeHubSpot(planned={("GET", ACCOUNT): [answer]})
    assert run(command, hubspot)[0] == 1
    assert hubspot.requests == [("GET", ACCOUNT)]
    assert "would not say what kind of account" in capsys.readouterr().out


def test_the_client_itself_asks_for_the_account_type_first_and_only_once():
    # Whatever a later command asks for, the guard goes first.
    hubspot = FakeHubSpot()
    client = HubSpot(KEY, http=hubspot, wait=lambda seconds: None)
    client.read_properties()
    client.read_properties()
    assert hubspot.requests == [("GET", ACCOUNT), ("GET", PROPERTIES), ("GET", PROPERTIES)]


def test_a_refused_account_stays_refused():
    hubspot = FakeHubSpot(account_type="STANDARD")
    client = HubSpot(KEY, http=hubspot, wait=lambda seconds: None)
    for _ in range(2):
        with pytest.raises(HubSpotError, match="developer test account"):
            client.read_properties()
    assert set(hubspot.requests) == {("GET", ACCOUNT)}


# Waiting and trying again.

@pytest.mark.parametrize("trouble", [
    refusal(429, "RATE_LIMITS"), refusal(423, "LOCKED"), refusal(500, "INTERNAL_ERROR"), FakeResponse(503, None),
    requests.exceptions.ConnectTimeout(LEAK),
])
def test_a_passing_problem_is_tried_again(ready, trouble):
    ready.planned = {("GET", PROPERTIES): [trouble] * 4}
    code, waits = run(check_hubspot, ready)
    assert code == 0
    assert waits == [2, 4, 8, 16]


@pytest.mark.parametrize("trouble, expected", [
    (refusal(429, "RATE_LIMITS", LEAK), "HTTP 429, RATE_LIMITS"),
    (requests.exceptions.ConnectTimeout(LEAK), "ConnectTimeout"),
])
def test_after_four_more_tries_the_command_fails(ready, capsys, trouble, expected):
    ready.planned = {("GET", PROPERTIES): [trouble] * 5}
    code, waits = run(check_hubspot, ready)
    assert code == 1
    assert waits == [2, 4, 8, 16]
    assert ready.requests.count(("GET", PROPERTIES)) == 5
    assert expected in capsys.readouterr().out


def test_a_refusal_is_not_tried_again(ready):
    ready.planned = {("GET", PROPERTIES): [refusal(403, "MISSING_SCOPES")]}
    code, waits = run(check_hubspot, ready)
    assert (code, waits) == (1, [])


def test_a_key_without_the_setup_scope_is_told_which_one_it_needs(capsys):
    hubspot = FakeHubSpot(planned={("POST", GROUPS): [refusal(403, "MISSING_SCOPES", LEAK)]})
    assert run(setup_hubspot, hubspot)[0] == 1
    assert "needs the scope crm.schemas.companies.write" in capsys.readouterr().out


# What is shown.

def assert_shows_nothing_private(printed):
    for private in ["12345678", "9000000000", "pat-", "test-key", "Marker", "hubspot.com", "https://", "Made-up message"]:
        assert private not in printed


@pytest.mark.parametrize("command", [setup_hubspot, check_hubspot])
@pytest.mark.parametrize("request_", [("GET", ACCOUNT), ("GET", PROPERTIES)])
@pytest.mark.parametrize("answer", [
    refusal(403, "MISSING_SCOPES", LEAK), refusal(400, LEAK, LEAK), refusal(400, "12345678", LEAK), refusal(400, ["Marker"], LEAK),
    FakeResponse(400, None), FakeResponse(200, {"results": LEAK}), FakeResponse(200, {"results": [LEAK]}),
    RuntimeError(LEAK),
])
def test_no_message_repeats_what_hubspot_wrote(command, request_, answer, capsys):
    hubspot = FakeHubSpot(planned={request_: [answer]})
    assert run(command, hubspot)[0] == 1
    printed = capsys.readouterr().out
    assert "HubSpot" in printed  # it did say something
    assert_shows_nothing_private(printed)


def test_a_good_run_shows_nothing_private_either(capsys):
    hubspot = FakeHubSpot()
    assert run(setup_hubspot, hubspot)[0] == 0
    assert run(check_hubspot, hubspot)[0] == 0
    assert_shows_nothing_private(capsys.readouterr().out)


def leftovers(text):
    """Anything in the saved answers that is not plainly made up."""
    found = re.findall(r"pat-[a-z0-9-]+|\S+@\S+", text)
    found += [number for number in re.findall(r"\d{6,}", text) if not re.fullmatch(r"90000000\d\d|1700000000000|0{8}|0{12}", number)]
    found += [address for address in re.findall(r"https?://[^\"/]+|[\w.-]+\.(?:com|net|io)\b", text) if "example.com" not in address]
    found += [code for code in re.findall(r"[0-9a-f]{8}-[0-9a-f-]{27}", text) if set(code) != {"0", "-"}]
    found += [message for message in re.findall(r'"message": "([^"]*)"', text) if message != "Made-up message."]
    found += [name for name in re.findall(r'"portalName": "([^"]*)"', text) if name != "Made-up Test Account"]
    return found


def test_the_saved_answers_hold_nothing_from_the_real_account():
    assert leftovers(ANSWERS_PATH.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("real", [
    '"portalId": 48120957', "pat-na1-0f3c", "dana@example.org", '"uiDomain": "app.hubspot.com"', '"message": "Dana did it"',
    "0f3c2b1a-1111-2222-3333-444455556666", '"portalName": "Dana Lee Inc"',
])
def test_the_scan_of_the_saved_answers_would_catch_a_real_value(real):
    assert leftovers(json.dumps({"account": 1})[:-1] + ", " + real) != []
