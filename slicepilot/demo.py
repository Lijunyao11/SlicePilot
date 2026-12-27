"""Deterministic, fictional predictions. No external data and no model inference."""

import json
import random

# name, prefix, baseline successes, lost, gained, unit
TASKS = [
    ("字段抽取", "EXT", 30, 2, 25, "万元"),
    ("数值推理", "NUM", 39, 3, 12, "%"),
    ("摘要核对", "SUM", 53, 18, 2, "季度"),
    ("分类识别", "CLS", 48, 5, 6, "类"),
]


def example(seed=17) -> tuple[str, str]:
    rng = random.Random(seed)
    runs = [[], []]
    for task, prefix, hits, lost, gained, unit in TASKS:
        states = (
            [(True, True)] * (hits - lost)
            + [(True, False)] * lost
            + [(False, True)] * gained
            + [(False, False)] * (60 - hits - gained)
        )
        rng.shuffle(states)
        for i, flags in enumerate(states):
            number = i % 4 + 1 if prefix == "SUM" else rng.randint(12, 83)
            answer = f"{number}{unit}"
            wrong = f"{number % 4 + 1 if prefix == 'SUM' else number + 1}{unit}"
            for run, ok in zip(runs, flags, strict=True):
                run.append(
                    json.dumps(
                        {
                            "id": f"{prefix}-{i + 1:03}",
                            "task": task,
                            "group": f"{prefix}-doc-{i // 3:02}",
                            "answer": answer,
                            "prediction": answer if ok else wrong,
                            "correct": ok,
                        },
                        ensure_ascii=False,
                    )
                )
    rng.shuffle(runs[1])
    return "\n".join(runs[0]), "\n".join(runs[1])
