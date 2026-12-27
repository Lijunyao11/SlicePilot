"""Build the GitHub chart and the standalone report from a real offline run."""

import json
from pathlib import Path
from xml.sax.saxutils import escape

from slicepilot.agent import Investigation
from slicepilot.demo import example
from slicepilot.report import markdown

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "slicepilot" / "static"
DOCS = ROOT / "docs"


def chart(stats):
    total = stats["overall"]
    green, red = "#0b7963", "#bf432a"
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 370" role="img">',
        "<title>SlicePilot synthetic demo. Paired task deltas with bootstrap intervals</title>",
        '<rect width="920" height="370" fill="#f4f8f6" rx="16"/>',
        '<g font-family="Segoe UI,Microsoft YaHei,sans-serif" fill="#173531">',
    ]

    def label(x, y, value, size=15, color="#173531", weight=500, anchor="start"):
        parts.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>'
        )

    def x(score):
        return 545 + 4.2 * score

    label(34, 39, "SLICEPILOT    /    SYNTHETIC DEMO", 13, green, 700)
    label(34, 82, f"总体 {total['delta']:+.2f} 分", 30, weight=700)
    label(
        310,
        80,
        f"{total['n']} 对合成样本   ·   {total['groups']} 组   ·   95% 配对分组 Bootstrap 区间",
        16,
    )
    for value in (-50, -25, 0, 25, 50):
        px = x(value)
        line = "#9bb2ae" if value == 0 else "#dbe6e2"
        parts.append(f'<path d="M{px} 132v188" stroke="{line}"/>')
        label(px, 124, str(value), 13, "#647c76", anchor="middle")
    label(34, 124, "任务", 13)
    label(155, 124, "基线 → 候选", 13)
    label(879, 124, "均差", 13, anchor="end")
    for i, task in enumerate(stats["tasks"]):
        y = 158 + 46 * i
        c = green if task["delta"] > 0 else red
        label(34, y + 5, task["name"], 16, weight=600)
        label(155, y + 5, f"{task['before']:.2f} → {task['after']:.2f}")
        label(879, y + 5, f"{task['delta']:+.2f}", 18, c, 650, "end")
        a, b = map(x, task["interval"])
        parts.append(
            f'<path d="M{a} {y}H{b} M{a} {y - 6}v12 M{b} {y - 6}v12" '
            f'stroke="{c}" stroke-width="3" opacity=".6"/>'
        )
        parts.append(
            f'<circle cx="{x(task["delta"])}" cy="{y}" r="7" fill="{c}" '
            'stroke="white" stroke-width="2"/>'
        )
    label(34, 346, "模拟逐题得分，仅用于验证诊断流程。分值以未舍入的逐题差值计算。", 13, "#57736c")
    return "".join([*parts, "</g></svg>\n"])


def build():
    DOCS.mkdir(exist_ok=True)
    run = Investigation(*example()).snapshot()
    run.pop("id")
    report = markdown(run)
    payload = json.dumps({"run": run, "report": report}, ensure_ascii=False).replace("<", r"\u003c")
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    page = page.replace('<link rel="stylesheet" href="/static/style.css">', f"<style>{css}</style>")
    page = page.replace('  <script defer src="/static/app.js"></script>\n', "")
    page = page.replace(
        "</body>",
        f'<script type="application/json" id="sample-data">{payload}</script>'
        f"<script>{js}</script></body>",
    )
    for filename, content in (
        ("demo.html", page),
        ("example.md", report),
        ("overview.svg", chart(run["stats"])),
    ):
        (DOCS / filename).write_text(content, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
