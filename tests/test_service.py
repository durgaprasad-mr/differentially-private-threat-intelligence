"""Exercise authentication and persistent idempotent releases end-to-end."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from uuid import uuid4

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from dpti.service import ServiceConfig, create_app  # noqa: E402

QUERY = "/v1/datasets/demo/query"
AUDIT = "/v1/datasets/demo/audit"
TOKENS = {role: role * 12 for role in ("analyst", "auditor", "admin")}


class _ApiClient:
    def __init__(self, app):
        self.app = app

    def send(self, method, url, **kwargs):
        async def send():
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                return await client.request(method, url, **kwargs)

        return asyncio.run(send())

    def get(self, url, **kwargs):
        return self.send("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.send("POST", url, **kwargs)


def authorization(role):
    return {"Authorization": f"Bearer {TOKENS[role]}"}


def request(epsilon=0.4, query="count"):
    return {"epsilon": epsilon, "query": query, "request_id": str(uuid4())}


@pytest.fixture
def policy(tmp_path):
    feed = tmp_path / "test.csv"
    feed.write_text("severity\n5\n6\n", encoding="utf-8")
    return ServiceConfig.model_validate(
        {
            "database": tmp_path / "ledger.db",
            "datasets": {
                "demo": {
                    "path": feed,
                    "budget": {"epsilon": 1.0},
                    "role_budgets": {"analyst": {"epsilon": 0.8}},
                }
            },
            "identities": {
                role: {
                    "role": role,
                    "token_sha256": sha256(token.encode()).hexdigest(),
                    "datasets": ["demo"],
                }
                for role, token in TOKENS.items()
            },
        }
    )


def test_roles_and_dataset_permissions(policy):
    client = _ApiClient(create_app(policy))
    assert client.get("/healthz").status_code == 200
    assert client.post(QUERY, json=request()).status_code == 401
    assert client.post(QUERY, json=request(), headers=authorization("auditor")).status_code == 403
    assert client.get(AUDIT, headers=authorization("analyst")).status_code == 403
    assert (
        client.get(AUDIT.replace("demo", "another"), headers=authorization("auditor")).status_code
        == 404
    )


def test_audit_budget_and_retries_survive_restart(policy):
    first_request = request()
    analyst = authorization("analyst")
    client = _ApiClient(create_app(policy))
    first = client.post(QUERY, json=first_request, headers=analyst)
    assert first.status_code == 200
    restarted = _ApiClient(create_app(policy))
    assert restarted.post(QUERY, json=first_request, headers=analyst).json() == first.json()
    conflict = {**first_request, "query": "mean"}
    assert restarted.post(QUERY, json=conflict, headers=analyst).status_code == 409
    assert restarted.post(QUERY, json=request(0.5), headers=analyst).status_code == 429
    assert (
        restarted.post(QUERY, json=request(query="histogram"), headers=analyst).status_code == 200
    )
    admin = authorization("admin")
    assert restarted.post(QUERY, json=request(0.2, "mean"), headers=admin).status_code == 200
    assert restarted.post(QUERY, json=request(0.1), headers=admin).status_code == 429
    report = restarted.get(AUDIT, headers=authorization("auditor")).json()
    assert report["spent"] == {"epsilon": 1.0, "delta": 0.0}
    assert [item["query"] for item in report["releases"]] == ["count", "histogram", "mean"]
    assert "result" not in report["releases"][0]
    second_page = restarted.get(
        AUDIT, params={"after": report["releases"][0]["id"]}, headers=authorization("auditor")
    ).json()
    assert len(second_page["releases"]) == 2


def test_concurrent_release_and_transaction_rollback(policy):
    analyst = authorization("analyst")
    client = _ApiClient(create_app(policy))
    source = policy.datasets["demo"].path
    csv = source.read_text(encoding="utf-8")
    source.unlink()
    pending = request(0.7)
    assert client.post(QUERY, json=pending, headers=analyst).status_code == 503
    source.write_text(csv, encoding="utf-8")

    def post(payload):
        return client.post(QUERY, json=payload, headers=analyst).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(post, [pending, request(0.7)])) == [200, 429]


def test_reject_edit_to_registered_budget(policy):
    create_app(policy)
    policy.datasets["demo"].budget.epsilon = 2
    with pytest.raises(ValueError, match="policy.*changed"):
        create_app(policy)
