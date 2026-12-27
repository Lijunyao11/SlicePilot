import pytest
from fastapi.testclient import TestClient

from slicepilot import web


@pytest.fixture
def client():
    web._runs.clear()
    with TestClient(web.app) as c:
        yield c


def test_demo_review_export(client):
    assert "模型回归诊断" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200
    result = client.post("/api/demo").json()
    path = "/api/runs/" + result["id"]
    assert "待复核" in client.get(path + "/report").text
    decision = {"decision": "acknowledge"}
    assert client.post(path + "/review", json=decision).json()["pending"] is False
    assert client.post(path + "/review", json=decision).status_code == 409
    report = client.get(path + "/report")
    assert "已阅" in report.text and "SUM-" not in report.text
    assert "attachment" in report.headers["content-disposition"]


def test_upload_and_expiry(client, monkeypatch):
    data = {s: client.get("/api/example/" + s).text for s in ("baseline", "candidate")}
    result = client.post("/api/runs", json=data).json()
    assert result["stats"]["overall"]["n"] == 240
    monkeypatch.setattr(web, "TTL", 0)
    assert client.get("/api/runs/" + result["id"] + "/report").status_code == 404


def test_request_contract(client):
    assert client.get("/api/runs/unknown/report").status_code == 404
    assert client.post("/api/runs", json={"baseline": "private"}).status_code == 422
    assert client.post("/api/runs", json={"baseline": "[]", "candidate": "[]"}).status_code == 422
    assert client.post("/api/runs", content="not json").status_code == 415
    assert client.post("/api/demo", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert client.get("/", headers={"host": "example.org"}).status_code == 400


def test_bounded_independent_threads(client, monkeypatch):
    monkeypatch.setattr(web, "CAPACITY", 1)
    key = client.post("/api/demo").json()["id"]
    other = client.post("/api/demo").json()["id"]
    assert key != other
    assert client.get("/api/runs/" + key + "/report").status_code == 404
    assert client.get("/api/runs/" + other + "/report").status_code == 200
