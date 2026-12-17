"""A small fake HubSpot for the tests. No test touches the real one.

Its answers are HubSpot's own, saved from a developer test account on
2026-12-17, with every id, address, name and message replaced by a made-up one
(tests/fixtures/hubspot/answers.json).
"""
import copy
import json
from pathlib import Path

ANSWERS_PATH = Path(__file__).resolve().parent / "fixtures" / "hubspot" / "answers.json"
KEY = "pat-na1-test-key"
ENVIRONMENT = {"HUBSPOT_SERVICE_KEY": KEY}
GROUPS = "/crm/properties/2026-09/companies/groups"
PROPERTIES = "/crm/properties/2026-09/companies"
ACCOUNT = "/account-info/2026-09/details"


def saved(name):
    """One saved answer, as (HTTP status, body). A copy, so a test can change it."""
    answer = json.loads(ANSWERS_PATH.read_text(encoding="utf-8"))[name]
    return answer["status"], copy.deepcopy(answer["answer"])


class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self.body = body

    def json(self):
        if self.body is None:
            raise ValueError("not JSON")
        return self.body


def refusal(status, category, message="Made-up message."):
    return FakeResponse(status, {"status": "error", "message": message, "category": category,
                                 "correlationId": "00000000-0000-0000-0000-000000000000"})


class FakeHubSpot:
    """Plays HubSpot's account, property group and property requests, and remembers each one.

    `planned` maps (method, path) to a list of answers to give first, one per
    request: a FakeResponse, or an exception to raise.
    """

    def __init__(self, account_type="DEVELOPER_TEST", planned=None):
        self.account_type = account_type
        self.planned = {request: list(answers) for request, answers in (planned or {}).items()}
        self.groups = saved("groups")[1]["results"]
        self.properties = saved("properties")[1]["results"]
        self.requests = []
        self.sent = []

    def request(self, method, url, headers=None, json=None, params=None, timeout=None, allow_redirects=None):
        assert url.startswith("https://api.hubapi.com/"), url
        assert headers == {"Authorization": "Bearer " + KEY}
        assert timeout == 30
        assert allow_redirects is False  # the key must never follow a link to another address
        path = url[len("https://api.hubapi.com"):]
        self.requests.append((method, path))
        self.sent.append(copy.deepcopy(json))
        if self.planned.get((method, path)):
            answer = self.planned[(method, path)].pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return self.answer(method, path, json)

    def answer(self, method, path, body):
        if (method, path) == ("GET", ACCOUNT):
            status, answer = saved("account")
            answer["accountType"] = self.account_type
            return FakeResponse(status, answer)
        if (method, path) == ("GET", GROUPS):
            return FakeResponse(200, {"results": copy.deepcopy(self.groups)})
        if (method, path) == ("GET", PROPERTIES):
            return FakeResponse(200, {"results": copy.deepcopy(self.properties)})
        if (method, path) == ("POST", GROUPS):
            return self.create(self.groups, {"displayOrder": -1, "archived": False, **body}, "group_exists")
        if (method, path) == ("POST", PROPERTIES):
            assert body["groupName"] in [group["name"] for group in self.groups]
            saved_shape = next(p for p in saved("engine_properties")[1]["results"] if p["name"] == body["name"])
            return self.create(self.properties, {**saved_shape, "hasUniqueValue": False, "options": [], **body}, "property_exists")
        raise AssertionError("The stand-in has no answer for {} {}".format(method, path))

    def create(self, existing, new, already_exists):
        if new["name"] in [item["name"] for item in existing]:
            return FakeResponse(*saved(already_exists))
        existing.append(copy.deepcopy(new))
        return FakeResponse(201, copy.deepcopy(new))

    def named(self, name):
        return next(item for item in self.properties if item["name"] == name)

    @property
    def changes(self):
        """Every request that was not a read."""
        return [request for request in self.requests if request[0] != "GET"]
