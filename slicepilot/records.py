"""Input contract. No implicit inner joins, score conversions or positional matching."""

import json
import math
from dataclasses import dataclass

MAX_ROWS = 10_000
MAX_TASKS = 24
MAX_BYTES = 4 * 1024 * 1024


class DataError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Observation:
    task: str
    group: str
    score: float
    answer: str | None
    prediction: str | None


@dataclass(frozen=True, slots=True)
class Pair:
    id: str
    baseline: Observation
    candidate: Observation

    @property
    def delta(self):
        return self.candidate.score - self.baseline.score


def _unique_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise DataError("同一 JSON 对象出现重复字段")
        result[key] = value
    return result


def _text(value, field, limit=96):
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > limit
        or value.strip() != value
        or not value.isprintable()
    ):
        raise DataError(f"{field} 须为非空可打印文本或整数，最多 {limit} 字符")
    return value


def _parse(source: str):
    if len(source.encode("utf-8")) > MAX_BYTES:
        raise DataError("每个文件最大 4 MiB")
    source = source.removeprefix("\ufeff").strip()
    try:
        parsed = json.loads(source, object_pairs_hook=_unique_keys)
    except json.JSONDecodeError:
        parsed = [
            json.loads(line, object_pairs_hook=_unique_keys)
            for line in source.split("\n")
            if line.strip()
        ]
    if isinstance(parsed, dict):
        parsed = parsed.get("details", [parsed])
    if not isinstance(parsed, list) or not 1 <= len(parsed) <= MAX_ROWS:
        raise DataError(f"需要 1 至 {MAX_ROWS} 条逐题记录")
    return parsed


def _read(source):
    result = {}
    for i, row in enumerate(_parse(source), start=1):
        if not isinstance(row, dict):
            raise DataError(f"第 {i} 条记录须为对象")
        key = _text(row.get("id"), "id")
        if key in result:
            raise DataError(f"第 {i} 条记录的 id 重复")
        if ("score" in row) == ("correct" in row):
            raise DataError(f"第 {i} 条记录须提供 score 或 correct 其中之一")
        if "correct" in row:
            if type(row["correct"]) is not bool:
                raise DataError(f"第 {i} 条记录的 correct 必须为布尔值")
            score = float(row["correct"])
        else:
            score = row["score"]
            if type(score) not in (float, int) or not 0 <= score <= 1 or not math.isfinite(score):
                raise DataError(f"第 {i} 条记录的 score 必须是 0 到 1 的有限数")
        for field in ("answer", "prediction"):
            if row.get(field) is not None:
                if not isinstance(row[field], str):
                    raise DataError(f"第 {i} 条记录的 {field} 必须为文本")
                row[field].encode("utf-8")
        result[key] = Observation(
            _text(row.get("task", "全部任务"), "task", 48),
            _text(row.get("group", key), "group"),
            float(score),
            row.get("answer"),
            row.get("prediction"),
        )
    return result


def align(baseline: str, candidate: str) -> list[Pair]:
    runs = []
    for name, source in (("基线", baseline), ("候选", candidate)):
        try:
            runs.append(_read(source))
        except DataError as exc:
            raise DataError(f"{name} · {exc}") from exc
        except (ValueError, RecursionError) as exc:
            raise DataError(f"{name} · 无法读取 JSON / JSONL，请检查格式或字符编码") from exc
    left, right = runs
    if left.keys() != right.keys():
        raise DataError(
            f"样本未对齐，候选缺少 {len(left.keys() - right.keys())} 条，"
            f"新增 {len(right.keys() - left.keys())} 条"
        )
    if len({row.task for row in left.values()}) > MAX_TASKS:
        raise DataError(f"最多支持 {MAX_TASKS} 个任务")
    pairs = []
    for key in sorted(left):
        a, b = left[key], right[key]
        if (a.task, a.group, a.answer) != (b.task, b.group, b.answer):
            raise DataError("同一 id 的任务、分组或参考答案不一致")
        pairs.append(Pair(key, a, b))
    return pairs
