"""Talks to HubSpot: logs in with a service key, refuses any account that is not
a developer test account, reads and creates the engine's own properties, and
writes and reads companies.

Property is HubSpot's word for a field on a record. A service key is the code a
program uses to log in to one HubSpot account. It is sent with every request,
and it is never printed.

Every request goes through HubSpot._ask, which first asks HubSpot what kind of
account this is. So no command can reach anything else in an account that is
not a practice one.

Nothing HubSpot writes in free text is ever shown, because it can hold a
person's name or the account's number. A message shows only the status code,
HubSpot's error category, and the engine's own names for things.

`http` is the `requests` library in normal use. In the tests it is a stand-in
that plays HubSpot, and `wait` is a stand-in for sleeping.
"""
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

import requests
from dotenv import load_dotenv

ADDRESS = "https://api.hubapi.com"
API_VERSION = "2026-09"  # the one dated version every path uses
ACCOUNT_PATH = "/account-info/{}/details".format(API_VERSION)
PROPERTIES_PATH = "/crm/properties/{}/companies".format(API_VERSION)
GROUPS_PATH = PROPERTIES_PATH + "/groups"
COMPANIES_PATH = "/crm/objects/{}/companies".format(API_VERSION)
SAMPLE_ID = "engine_sample_id"  # the unique property companies are found by
MAX_COMPANIES_PER_REQUEST = 100  # HubSpot's limit for one batch
TEST_ACCOUNT = "DEVELOPER_TEST"  # HubSpot's name for a developer test account
TIMEOUT_SECONDS = 30  # give up on a request that gets no answer in this time
WAITS = (2, 4, 8, 16)  # seconds before each new try; together longer than HubSpot's 10-second limit window
LOCKED, TOO_MANY_REQUESTS, ALREADY_EXISTS = 423, 429, 409
KEY_NAME = "HUBSPOT_SERVICE_KEY"
KEY_SHAPE = re.compile(r"[A-Za-z0-9-]+")
# What HubSpot's error categories look like, such as VALIDATION_ERROR. Anything
# else is not repeated: it could be a name or an id.
CATEGORY = re.compile(r"[A-Z][A-Z_]{1,59}")
READ_SCOPE = "crm.schemas.companies.read"
CREATE_SCOPE = "crm.schemas.companies.write"
COMPANY_READ_SCOPE = "crm.objects.companies.read"
COMPANY_WRITE_SCOPE = "crm.objects.companies.write"
DEFINITION_PATH = Path(__file__).resolve().parent / "properties.json"


class HubSpotError(Exception):
    """A problem talking to HubSpot, explained in plain English."""


def load_definition(path=DEFINITION_PATH):
    """Read the property group and the nine properties the engine uses."""
    with open(path, encoding="utf-8") as definition_file:
        return json.load(definition_file)


def read_key(environ):
    """Read the service key from the environment."""
    key = (environ.get(KEY_NAME) or "").strip()
    if not key:
        raise HubSpotError("Missing setting: {}. Put it in the .env file (see .env.example).".format(KEY_NAME))
    if not KEY_SHAPE.fullmatch(key):
        raise HubSpotError(
            "{} holds a character that is never in a key, such as a space or a quote. Copy the key again.".format(KEY_NAME)
        )
    return key


def category_of(answer):
    """HubSpot's error category if it looks like one, or None."""
    category = answer.get("category") if isinstance(answer, dict) else None
    return category if isinstance(category, str) and CATEGORY.fullmatch(category) else None


def items_in(answer, key):
    """The dictionaries in one list of an answer. Anything else HubSpot might send there is left out."""
    items = answer.get(key) if isinstance(answer, dict) else None
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def refused(status, answer, doing_what, scope=None):
    """The error for a request HubSpot turned down."""
    category = category_of(answer)
    text = "HubSpot refused while {} (HTTP {}{}).".format(doing_what, status, ", " + category if category else "")
    if scope and category == "MISSING_SCOPES":
        text += " The service key needs the scope {}.".format(scope)
    return HubSpotError(text)


class HubSpot:
    """One connection to one HubSpot developer test account."""

    def __init__(self, key, http=requests, wait=time.sleep):
        self._key = key
        self._http = http
        self._wait = wait
        self._is_test_account = False

    def prove_test_account(self):
        """Ask HubSpot what kind of account this is. Raises unless it is a developer test account."""
        status, answer = self._send("GET", ACCOUNT_PATH, "asking what kind of account this is")
        if status == 401:
            category = category_of(answer)
            raise HubSpotError("HubSpot did not accept the key in {} (HTTP 401{}).".format(
                KEY_NAME, ", " + category if category else ""))
        kind = answer.get("accountType") if status == 200 and isinstance(answer, dict) else None
        if not isinstance(kind, str) or not kind:
            raise HubSpotError(
                "HubSpot would not say what kind of account this is (HTTP {}), so nothing else was asked or changed. "
                "This program only works in a developer test account.".format(status)
            )
        if kind != TEST_ACCOUNT:
            raise HubSpotError(
                "This key belongs to a HubSpot account that is not a developer test account. Nothing was read or changed."
            )
        self._is_test_account = True

    def read_properties(self):
        """Return every property companies have, by its internal name."""
        return self._read_named(PROPERTIES_PATH, "reading the company properties")

    def read_groups(self):
        """Return every property group companies have, by its internal name."""
        return self._read_named(GROUPS_PATH, "reading the property groups")

    def create_group(self, group):
        self._create(GROUPS_PATH, {"name": group["name"], "label": group["label"]},
                     'creating the property group "{}"'.format(group["label"]))

    def create_property(self, wanted, group_name):
        body = {key: wanted[key] for key in ("name", "label", "type", "fieldType", "description")}
        body["groupName"] = group_name
        if wanted.get("hasUniqueValue"):
            body["hasUniqueValue"] = True
        if "choices" in wanted:
            body["options"] = [
                {"label": choice, "value": choice, "displayOrder": position, "hidden": False}
                for position, choice in enumerate(wanted["choices"])
            ]
        self._create(PROPERTIES_PATH, body, 'creating the property "{}"'.format(wanted["label"]))

    def read_companies(self, sample_ids, names):
        """Look up at most 100 companies. Returns {sample id: its fields}, without the ones HubSpot does not have.

        HubSpot lists the ids it can't find. If it neither returns an id nor
        lists it, this raises: taking that company for a new one would send it a
        name, and could overwrite one a person has changed.
        """
        doing_what = "reading companies"
        body = {
            "idProperty": SAMPLE_ID, "inputs": [{"id": sample_id} for sample_id in sample_ids],
            "properties": [SAMPLE_ID, *names], "propertiesWithHistory": [],
        }
        status, answer = self._ask("POST", COMPANIES_PATH + "/batch/read", doing_what, body)
        if status not in (200, 207):  # 207: some were found and some were not
            raise refused(status, answer, doing_what, COMPANY_READ_SCOPE)
        found = {}
        for company in items_in(answer, "results"):
            fields = company.get("properties")
            if isinstance(fields, dict) and isinstance(fields.get(SAMPLE_ID), str):
                found[fields[SAMPLE_ID]] = fields
        not_there = set()
        for error in items_in(answer, "errors"):
            context = error.get("context")
            ids = context.get("ids") if isinstance(context, dict) else None
            if category_of(error) == "OBJECT_NOT_FOUND" and isinstance(ids, list):
                not_there.update(i for i in ids if isinstance(i, str))
        if set(found) | not_there != set(sample_ids):
            raise HubSpotError("HubSpot's answer did not account for every company while {}.".format(doing_what))
        return found

    def upsert_companies(self, fields_by_id):
        """Update or create at most 100 companies, found by sample id.

        The trace id makes HubSpot refuse only the bad companies, not all 100.
        Returns a message if it refused some, or None. Sending the same
        companies twice is safe. Only reading them back proves they were saved.
        """
        doing_what = "writing companies"
        body = {"inputs": [
            {"idProperty": SAMPLE_ID, "id": sample_id, "objectWriteTraceId": sample_id, "properties": fields}
            for sample_id, fields in fields_by_id.items()
        ]}
        status, answer = self._ask("POST", COMPANIES_PATH + "/batch/upsert", doing_what, body)
        if status not in (200, 207):
            raise refused(status, answer, doing_what, COMPANY_WRITE_SCOPE)
        errors = items_in(answer, "errors")
        return str(refused(status, errors[0], doing_what)) if errors else None

    def pause(self, seconds):
        """Wait before looking again."""
        self._wait(seconds)

    def _create(self, path, body, doing_what):
        """Create one thing. "Already exists" is fine: an earlier try may have been saved without an answer."""
        status, answer = self._ask("POST", path, doing_what, body)
        if status not in (201, ALREADY_EXISTS):
            raise refused(status, answer, doing_what, CREATE_SCOPE)

    def _read_named(self, path, doing_what):
        status, answer = self._ask("GET", path, doing_what)
        if status != 200:
            raise refused(status, answer, doing_what, READ_SCOPE)
        items = answer.get("results") if isinstance(answer, dict) else None
        if not isinstance(items, list) or not all(
            isinstance(item, dict) and isinstance(item.get("name"), str) for item in items
        ):
            raise HubSpotError("HubSpot's answer was not in the expected shape while {}.".format(doing_what))
        return {item["name"]: item for item in items}

    def _ask(self, method, path, doing_what, body=None):
        """Make one request, but only once HubSpot has said this is a developer test account."""
        if not self._is_test_account:
            self.prove_test_account()
        return self._send(method, path, doing_what, body)

    def _send(self, method, path, doing_what, body=None):
        """Send one request, trying again after a passing problem. Returns (status, answer)."""
        for pause in WAITS + (None,):
            try:
                response = self._http.request(
                    method, ADDRESS + path, headers={"Authorization": "Bearer " + self._key}, json=body,
                    timeout=TIMEOUT_SECONDS, allow_redirects=False,  # the key must not follow a link elsewhere
                )
            except requests.exceptions.RequestException as error:
                # Only the kind of error is shown: its details could hold the request.
                problem = HubSpotError("HubSpot gave no answer while {} ({}).".format(doing_what, type(error).__name__))
            else:
                try:
                    answer = response.json()
                except ValueError:
                    answer = None
                status = response.status_code
                if status not in (LOCKED, TOO_MANY_REQUESTS) and status < 500:
                    return status, answer
                problem = refused(status, answer, doing_what)
            if pause is None:
                raise problem
            self._wait(pause)


def property_problems(definition, existing, missing_is_a_problem=True):
    """Compare HubSpot's properties with the ones the engine needs. Empty list means all good.

    `existing` is what HubSpot.read_properties returns. A choice HubSpot has
    and the engine doesn't is not named, because someone else wrote it.
    """
    problems = []
    for wanted in definition["properties"]:
        label, found = wanted["label"], existing.get(wanted["name"])
        if found is None:
            if missing_is_a_problem:
                problems.append("{}: this property does not exist".format(label))
            continue
        if (found.get("type"), found.get("fieldType")) != (wanted["type"], wanted["fieldType"]):
            problems.append("{}: has the wrong type; it must be {} shown as {}".format(
                label, wanted["type"], wanted["fieldType"]))
        if wanted.get("hasUniqueValue") and found.get("hasUniqueValue") is not True:
            problems.append("{}: is not unique".format(label))
        if "choices" in wanted:
            options = found.get("options")
            choices = [option.get("value") for option in options if isinstance(option, dict)] if isinstance(options, list) else []
            problems += ['{}: the choice "{}" is missing'.format(label, c) for c in wanted["choices"] if c not in choices]
            if any(choice not in wanted["choices"] for choice in choices):
                problems.append("{}: has a choice the engine does not know".format(label))
    return problems


def run_command(title, work, environ=None, http=requests, wait=time.sleep):
    """Connect, then do `work(hubspot)`. Any problem ends the program with a safe message and exit code 1."""
    if environ is None:
        load_dotenv()  # reads the .env file, if there is one, into the environment
        environ = os.environ
    try:
        work(HubSpot(read_key(environ), http, wait))
    except HubSpotError as error:
        sys.exit("{} failed: {}".format(title, error))
    except Exception as error:
        # An error nobody planned for. Its own words could repeat something
        # from HubSpot, so only its kind and where it happened are shown.
        last_step = traceback.extract_tb(error.__traceback__)[-1]
        sys.exit("{} failed: an unexpected error ({} at {} line {}).".format(
            title, type(error).__name__, os.path.basename(last_step.filename), last_step.lineno))
