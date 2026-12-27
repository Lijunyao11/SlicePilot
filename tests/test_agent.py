import json

import httpx
import pytest

from slicepilot import agent, planner
from slicepilot.agent import BUDGET, Investigation
from slicepilot.cli import main
from slicepilot.demo import example
from slicepilot.report import markdown


def test_offline_has_no_planner_requests_and_review_is_single_use(monkeypatch):
    monkeypatch.setattr(agent, "choose_with_model", lambda _: pytest.fail("network"))
    run = Investigation(*example())
    assert run.snapshot()["pending"]
    result = run.review("investigate")
    assert not result["pending"] and result["decision"] == "investigate"
    assert "需进一步排查" in markdown(result)
    assert "SUM-" not in markdown(result)
    with pytest.raises(ValueError):
        run.review("acknowledge")


def test_no_losses_stops_early():
    a, _ = example()
    state = Investigation(a, a).snapshot()
    assert not state["findings"]
    assert "未发现逐题失分" in state["summary"]


def test_action_budget_and_coverage():
    rows = [{"task": str(i), "id": i, "score": 1} for i in range(9)]
    state = Investigation(
        json.dumps(rows), json.dumps([{**r, "score": 0} for r in rows])
    ).snapshot()
    assert len(state["findings"]) == BUDGET
    assert len({f["target"] for f in state["findings"]}) == BUDGET
    assert "3 个任务未抽取" in state["summary"]


@pytest.mark.parametrize("failure", ["bad_target", "bad_json", "unavailable"])
def test_invalid_model_response_falls_back_once(monkeypatch, failure):
    calls = []

    def mock_post(url, **kwargs):
        calls.append(url)
        if failure == "unavailable":
            raise httpx.ConnectError("test")
        content = '{"tool":"cases","target":"T99"}' if failure == "bad_target" else "invalid"
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": content}}]},
        )

    monkeypatch.setattr(planner.httpx, "post", mock_post)
    monkeypatch.setenv("SLICEPILOT_MODEL", "demo")
    monkeypatch.setenv("SLICEPILOT_BASE_URL", "http://localhost:8000/v1")
    state = Investigation(*example(), mode="model").snapshot()
    assert len(calls) == 1 and state["fallback"]
    assert state["fallback_reason"] in markdown(state)
    assert state["stats"]["overall"]["delta"] == 7.083
    assert any(f["source"] == "fallback" for f in state["findings"])


def test_missing_configuration_falls_back_without_contact(monkeypatch):
    monkeypatch.delenv("SLICEPILOT_BASE_URL", raising=False)
    monkeypatch.setattr(planner.httpx, "post", lambda *a, **k: pytest.fail("network"))
    result = Investigation(*example(), mode="model").snapshot()
    assert result["fallback"]
    assert "已切换至离线策略" in markdown(result)


def test_model_contract_and_no_external_rows(monkeypatch):
    def mock_post(url, **kwargs):
        assert url == "http://127.0.0.1:8000/v1/chat/completions"
        payload = kwargs["json"]["messages"][1]["content"]
        assert "SUM-" not in payload and "prediction" not in payload
        action = json.loads(payload)["allowed"][-1]
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": json.dumps(action)}}]},
        )

    monkeypatch.setattr(planner.httpx, "post", mock_post)
    monkeypatch.setenv("SLICEPILOT_MODEL", "test")
    monkeypatch.setenv("SLICEPILOT_BASE_URL", "http://127.0.0.1:8000/v1/")
    result = Investigation(*example(), mode="model").snapshot()
    assert not result["fallback"] and any(f["source"] == "model" for f in result["findings"])


def test_model_sees_only_aggregates_and_changes_choice(monkeypatch):
    contexts = []

    def choose(context):
        contexts.append(context)
        return planner.Choice(**context["allowed"][-1])

    monkeypatch.setattr(agent, "choose_with_model", choose)
    state = Investigation(*example(), mode="model").snapshot()
    payload = json.dumps(contexts, ensure_ascii=False)
    assert contexts and "SUM-" not in payload and "摘要核对" not in payload
    assert "answer" not in payload and "prediction" not in payload
    assert state["findings"][0]["tool"] == "cases"
    assert state["findings"][1]["source"] == "model"
    assert state["findings"][1]["target"] == contexts[0]["allowed"][-1]["target"]


def test_markdown_does_not_interpolate_html_or_links():
    data = json.dumps({"id": 1, "task": "<a>[x](url)|", "prediction": "DO_NOT_EXPORT", "score": 1})
    state = Investigation(data, data).snapshot()
    report = markdown(state)
    assert "<a>" not in report and "[x](url)" not in report and "DO_NOT_EXPORT" not in report


def test_cli_roundtrip_and_no_overwrite(tmp_path):
    a, b = example()
    left, right, out = (tmp_path / n for n in ("a", "b", "out"))
    left.write_text(a, encoding="utf8")
    right.write_text(b, encoding="utf8")
    args = [
        "compare",
        str(left),
        str(right),
        "--output",
        str(out),
        "--format",
        "json",
        "--review",
        "acknowledge",
    ]
    main(args)
    assert json.loads(out.read_text(encoding="utf8"))["decision"] == "acknowledge"
    with pytest.raises(SystemExit):
        main(args)
