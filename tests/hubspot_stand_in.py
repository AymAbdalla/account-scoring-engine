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
READ = "/crm/objects/2026-09/companies/batch/read"
UPSERT = "/crm/objects/2026-09/companies/batch/upsert"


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
    """Plays HubSpot's account, property and company requests, and remembers each one.

    `planned` maps (method, path) to a list of answers to give first, one per
    request: a FakeResponse, an exception to raise, or None to answer as usual.
    `companies` maps a sample id, capitals and all, to the fields it holds.
    The sample ids in `refused_ids` are turned down when they are written.
    """

    def __init__(self, account_type="DEVELOPER_TEST", planned=None):
        self.account_type = account_type
        self.planned = {request: list(answers) for request, answers in (planned or {}).items()}
        self.groups = saved("groups")[1]["results"]
        self.properties = saved("properties")[1]["results"]
        self.companies = {}
        self.refused_ids = set()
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
            if answer is not None:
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
        if (method, path) == ("POST", READ):
            return self.read(body)
        if (method, path) == ("POST", UPSERT):
            return self.upsert(body)
        raise AssertionError("The stand-in has no answer for {} {}".format(method, path))

    def create(self, existing, new, already_exists):
        if new["name"] in [item["name"] for item in existing]:
            return FakeResponse(*saved(already_exists))
        existing.append(copy.deepcopy(new))
        return FakeResponse(201, copy.deepcopy(new))

    def read(self, body):
        """Find companies by sample id. Like the real one, 207 and a list of the missing ids when some are not there."""
        assert body["idProperty"] == "engine_sample_id" and 0 < len(body["inputs"]) <= 100
        _, answer = saved("read_some_missing")
        shape, missing_error = answer["results"][0], answer["errors"][0]
        asked = [item["id"] for item in body["inputs"]]
        answer["results"] = [
            {**shape, "properties": {name: self.companies[i].get(name) for name in body["properties"]}}
            for i in asked if i in self.companies
        ]
        missing = [i for i in asked if i not in self.companies]
        if not missing:
            del answer["errors"], answer["numErrors"]
            return FakeResponse(200, answer)
        answer["errors"] = [{**missing_error, "context": {"ids": missing}}]
        return FakeResponse(207, answer)

    def upsert(self, body):
        """Update or create companies. With a trace id on each, only the bad ones are refused, as in the real one."""
        inputs = body["inputs"]
        assert 0 < len(inputs) <= 100
        assert len({item["objectWriteTraceId"] for item in inputs}) == len(inputs)
        known = {item["name"] for item in self.properties}
        _, answer = saved("upsert_one_bad_trace")
        shape, bad_error = answer["results"][0], answer["errors"][0]
        answer["results"], answer["errors"] = [], []
        for item in inputs:
            assert item["idProperty"] == "engine_sample_id"
            assert set(item["properties"]) <= known - {"engine_sample_id"}
            if item["id"] in self.refused_ids:
                answer["errors"].append({**bad_error, "context": {"objectWriteTraceId": [item["objectWriteTraceId"]]}})
                continue
            new = item["id"] not in self.companies
            company = self.companies.setdefault(item["id"], {"engine_sample_id": item["id"]})
            # The real one keeps every value as text, and a score of 85 as "85.0" when it was sent as 85.0.
            company.update({name: str(value) for name, value in item["properties"].items()})
            answer["results"].append({**shape, "new": new, "properties": dict(company)})
        answer["numErrors"] = len(answer["errors"])
        return FakeResponse(207 if answer["errors"] else 200, answer)

    def named(self, name):
        return next(item for item in self.properties if item["name"] == name)

    @property
    def changes(self):
        """Every request that was not a read."""
        return [request for request in self.requests if request[0] != "GET" and request[1] != READ]
