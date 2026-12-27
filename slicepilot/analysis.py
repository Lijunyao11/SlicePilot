"""Numerical tools. Score differences are expressed in points on a 100-point scale."""

from collections import defaultdict
from math import fsum

import numpy as np

from .records import Pair

SEED = 42
DRAWS = 2000
MIN_GROUPS = 8
DROP_LIMIT = 5.0


def paired_interval(rows: list[Pair]) -> tuple[int, list[float] | None]:
    """Resample whole clusters, then re-compute the row-weighted paired mean."""
    groups = defaultdict(list)
    for row in rows:
        groups[row.baseline.group].append(row.delta)
    count = len(groups)
    if count < MIN_GROUPS:
        return count, None
    totals = np.array([fsum(group) for group in groups.values()])
    sizes = np.array([len(group) for group in groups.values()])
    rng = np.random.default_rng(SEED)
    samples = np.empty(DRAWS)
    # Avoid allocating a draws x 10000 matrix for large uploads.
    for start in range(0, DRAWS, 64):
        stop = min(DRAWS, start + 64)
        ix = rng.integers(count, size=(stop - start, count))
        samples[start:stop] = totals[ix].sum(axis=1) / sizes[ix].sum(axis=1)
    return count, [round(float(x) * 100, 3) for x in np.quantile(samples, [0.025, 0.975])]


def summarize(rows: list[Pair]) -> dict:
    n = len(rows)
    groups, interval = paired_interval(rows)
    before = 100 * fsum(p.baseline.score for p in rows) / n
    after = 100 * fsum(p.candidate.score for p in rows) / n
    delta = round(100 * fsum(p.delta for p in rows) / n, 3)
    if delta <= -DROP_LIMIT:
        status = "alert"
    elif interval is None or delta < 0:
        status = "watch"
    else:
        status = "ok"
    return {
        "n": n,
        "groups": groups,
        "before": round(before, 3),
        "after": round(after, 3),
        "delta": delta,
        "interval": interval,
        "status": status,
        "lost": sum(p.delta < 0 for p in rows),
        "gained": sum(p.delta > 0 for p in rows),
    }


def scan(rows: list[Pair]) -> dict:
    by_task = defaultdict(list)
    for pair in rows:
        by_task[pair.baseline.task].append(pair)
    overall = summarize(rows)
    tasks = []
    for i, name in enumerate(sorted(by_task), 1):
        tasks.append({"ref": f"T{i:02}", "name": name, **summarize(by_task[name])})
    tasks.sort(key=lambda t: (t["delta"], -t["lost"], t["ref"]))
    return {
        "overall": overall,
        "tasks": tasks,
        "settings": {
            "draws": DRAWS,
            "seed": SEED,
            "min_groups": MIN_GROUPS,
            "drop_limit": DROP_LIMIT,
        },
    }


def cases(rows: list[Pair], name: str) -> list[dict]:
    """Show the largest losses, preferring different source documents."""
    losses = sorted(
        (p for p in rows if p.baseline.task == name and p.delta < 0), key=lambda p: (p.delta, p.id)
    )
    seen = set()
    evidence = []
    for p in losses:
        if p.baseline.group in seen:
            continue
        seen.add(p.baseline.group)
        evidence.append(
            {
                "id": p.id,
                "group": p.baseline.group,
                "delta": round(100 * p.delta, 3),
                "before": p.baseline.score,
                "after": p.candidate.score,
                "answer": p.baseline.answer[:160] if p.baseline.answer is not None else None,
                "baseline": p.baseline.prediction[:160]
                if p.baseline.prediction is not None
                else None,
                "candidate": p.candidate.prediction[:160]
                if p.candidate.prediction is not None
                else None,
            }
        )
        if len(evidence) == 3:
            break
    return evidence


def symptoms(rows: list[Pair], name: str) -> dict:
    """Observable output symptoms only. Missing output fields are not blank answers."""
    losses = [p for p in rows if p.baseline.task == name and p.delta < 0]
    visible = [p for p in losses if p.candidate.prediction is not None]
    comparable = [p for p in visible if p.baseline.prediction is not None]
    return {
        "lost": len(losses),
        "provided": len(visible),
        "comparable": len(comparable),
        "blank": sum(not p.candidate.prediction.strip() for p in visible),
        "unchanged": sum(p.baseline.prediction == p.candidate.prediction for p in comparable),
    }
