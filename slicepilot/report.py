"""A shareable summary that excludes prediction text, reference answers and row IDs."""

import html
import re


def _safe(text):
    return re.sub(r"([\\|\[\]()*_!#~\x60])", r"\\\1", html.escape(text, quote=False))


def _interval(row):
    ci = row["interval"]
    return "分组不足" if ci is None else f"[{ci[0]:+.2f}, {ci[1]:+.2f}]"


def markdown(run: dict) -> str:
    stats = run["stats"]
    settings = stats["settings"]
    verdict = {None: "待复核", "acknowledge": "已阅", "investigate": "需进一步排查"}
    lines = [
        "# SlicePilot · 模型评测诊断",
        "",
        f"人工复核状态 · {verdict[run.get('decision')]}",
        "",
        _safe(run["summary"]),
        "",
        "| 任务 | 题数 | 分组 | 基线 | 候选 | 变化 | 95% 区间 | 失分题 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |",
    ]
    for t in [{"name": "总体", **stats["overall"]}, *stats["tasks"]]:
        lines.append(
            f"| {_safe(t['name'])} | {t['n']} | {t['groups']} | {t['before']:.2f} "
            f"| {t['after']:.2f} | {t['delta']:+.2f} | {_interval(t)} | {t['lost']} |"
        )
    lines.extend(["", "## 诊断记录", ""])
    for step in run["trace"]:
        lines.append(f"- {_safe(step['text'])} ({step.get('source', step['node'])})")
    if run["fallback"]:
        lines.append(f"- {run['fallback_reason']}，已切换至离线策略。")
    lines.extend(
        [
            "",
            "## 解释范围",
            "",
            f"按题等权，分数换算至百分制。配对分组 Bootstrap 重采样 {settings['draws']} 次，"
            f"种子 {settings['seed']}，少于 {settings['min_groups']} 组不展示区间。"
            "区间只反映当前样本分组的不确定性，未做多重比较校正。"
            "任务切片用于排查，无法据此确定训练方法的因果效应。",
            "",
        ]
    )
    return "\n".join(lines)
