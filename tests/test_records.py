import json

import pytest

from slicepilot.analysis import cases, paired_interval, scan, summarize, symptoms
from slicepilot.demo import example
from slicepilot.records import DataError, align

ONE = '{"id":"a","score":0.3}'


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "[]",
        "null",
        "{",
        "[1]",
        ONE + "\n" + ONE,
        '{"id":"a","score":NaN}',
        '{"id":"a","score":1.2}',
        '{"id":"a","score":true}',
        '{"id":"a","score":"1"}',
        '{"id":"a","correct":1}',
        '{"id":"a","correct":true,"score":1}',
        '{"id":"a","score":0,"score":1}',
        '{"id":"a","score":1,"task":"x"}',
        '{"id":"a","score":1,"answer":"x"}',
        '{"id":"a","score":0,"group":"changed"}',
        '{"id":"b","score":1}',
        '{"id":"a","score":1,"prediction":42}',
        '{"id":true,"score":0}',
        '{"id":"a","score":1,"task":"\\ud800"}',
    ],
)
def test_refuses_invalid_or_incomparable_files(bad):
    with pytest.raises(DataError):
        align(ONE, bad)


def test_details_and_jsonl_can_be_mixed():
    a = {"accuracy": 1, "details": [{"id": 1, "correct": False}, {"id": 2, "correct": True}]}
    b = '\ufeff{"id":"2","score":0.5}\n{"id":"1","score":1}\n'
    rows = align(json.dumps(a), b)
    assert [p.delta for p in rows] == [1, -0.5]
    assert summarize(rows)["delta"] == 25


def test_group_resampling_suppresses_small_samples():
    a = json.dumps([{"id": i, "group": i // 5, "score": 1} for i in range(30)])
    assert paired_interval(align(a, a)) == (6, None)


def test_paired_constant_shift_and_unequal_group_sizes():
    records = [{"id": i, "score": 0.25, "group": min(i, 9)} for i in range(15)]
    a = json.dumps(records)
    b = json.dumps([{**r, "score": 0.75} for r in records])
    assert paired_interval(align(a, b)) == (10, [50, 50])
    c = json.dumps([{**r, "score": 0.75 if r["group"] == 9 else 0.25} for r in records])
    assert summarize(align(a, c))["delta"] == 20


def test_demo_regression_not_hidden_by_average():
    a, b = example()
    rows = align(a, b)
    stats = scan(rows)
    assert stats == scan(align(a, "\n".join(reversed(b.splitlines()))))
    assert stats["overall"]["delta"] == 7.083
    assert stats["overall"]["groups"] == 80
    assert stats["overall"]["lost"] == 28
    assert stats["tasks"][0]["delta"] == -26.667
    assert stats["tasks"][0]["status"] == "alert"
    assert stats["tasks"][0]["interval"][1] < 0
    assert len({e["group"] for e in cases(rows, "摘要核对")}) == 3


def test_missing_and_blank_predictions_differ():
    a = '[{"id":"1","score":1},{"id":"2","score":1},{"id":"3","score":1,"prediction":"x"}]'
    b = '[{"id":"1","score":0},{"id":"2","score":0,"prediction":" "},{"id":"3","score":0,"prediction":"x"}]'
    rows = align(a, b)
    assert symptoms(rows, "全部任务") == {
        "lost": 3,
        "provided": 2,
        "comparable": 1,
        "unchanged": 1,
        "blank": 1,
    }
    assert cases(rows, "全部任务")[0]["candidate"] is None


def test_data_limits():
    source = json.dumps([{"id": i, "score": 0, "task": str(i)} for i in range(25)])
    with pytest.raises(DataError, match="任务"):
        align(source, source)
    with pytest.raises(DataError, match="4 MiB"):
        align(" " * (4 * 1024 * 1024 + 1), ONE)
