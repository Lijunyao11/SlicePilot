"""Bounded plan → act → observe loop with a human decision checkpoint."""

from typing import Literal, TypedDict
from uuid import uuid4

import httpx
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import ValidationError

from .analysis import cases, scan, symptoms
from .planner import Choice, choose_with_model
from .records import align

BUDGET = 6
Mode = Literal["offline", "model"]
Decision = Literal["acknowledge", "investigate"]


class State(TypedDict, total=False):
    mode: Mode
    stats: dict
    trace: list[dict]
    findings: list[dict]
    action: dict | None
    fallback: bool
    fallback_reason: str
    summary: str
    decision: str


def _options(state: State) -> list[dict]:
    findings = state["findings"]
    if len(findings) >= BUDGET:
        return []
    done = {(f["tool"], f["target"]) for f in findings}
    options = []
    for task in state["stats"]["tasks"]:
        ref = task["ref"]
        if not task["lost"]:
            continue
        if ("cases", ref) not in done:
            options.append({"tool": "cases", "target": ref})
        elif ("symptoms", ref) not in done and task["delta"] < 0:
            options.append({"tool": "symptoms", "target": ref})
    # A planner cannot skip evidence for alerting tasks in favour of a smaller risk.
    critical = [
        op
        for op in options
        if op["tool"] == "cases"
        and any(
            t["ref"] == op["target"] and t["status"] == "alert" for t in state["stats"]["tasks"]
        )
    ]
    return critical or options


def _context(state, allowed):
    tasks = [{k: v for k, v in t.items() if k != "name"} for t in state["stats"]["tasks"]]
    history = []
    for f in state["findings"]:
        observed = f["result"] if f["tool"] == "symptoms" else {"count": len(f["result"])}
        history.append({"tool": f["tool"], "target": f["target"], "observed": observed})
    return {
        "tasks": tasks,
        "history": history,
        "allowed": allowed,
        "remaining": BUDGET - len(history),
    }


def _plan(state: State):
    allowed = _options(state)
    if not allowed:
        return {"action": None}
    action = allowed[0]
    fallback = state["fallback"]
    reason = state.get("fallback_reason", "")
    source = "offline"
    if state["mode"] == "model" and not fallback and len(allowed) > 1:
        try:
            decision: Choice = choose_with_model(_context(state, allowed))
            if decision.model_dump() not in allowed:
                raise ValueError("invalid or repeated action")
            action = decision.model_dump()
            source = "model"
        except (httpx.HTTPError, httpx.InvalidURL):
            reason = "模型请求失败"
        except (ValueError, TypeError, KeyError, IndexError, ValidationError):
            reason = "配置或模型动作无效"
        if reason:
            fallback = True
            source = "fallback"
    return {"action": {**action, "source": source}, "fallback": fallback, "fallback_reason": reason}


def _report(state: State):
    overall = state["stats"]["overall"]
    worst = state["stats"]["tasks"][0]
    message = f"总体变化 {overall['delta']:+.2f} 分。"
    if worst["delta"] < 0:
        message += f"「{worst['name']}」下降 {abs(worst['delta']):.2f} 分，优先复核 {worst['lost']} 条失分样本。"
    elif overall["lost"]:
        message += f"各任务均值没有下降，仍有 {overall['lost']} 条样本失分。"
    else:
        message += "未发现逐题失分。"
    if overall["interval"] is None:
        message += "独立组数不足，暂不展示总体区间。"
    elif overall["interval"][0] <= 0 <= overall["interval"][1]:
        message += "总体区间包含 0，变化方向尚不确定。"
    uncovered = [
        t["ref"]
        for t in state["stats"]["tasks"]
        if t["lost"]
        and not any(f["target"] == t["ref"] and f["tool"] == "cases" for f in state["findings"])
    ]
    if uncovered:
        message += f"工具预算已用完，另有 {len(uncovered)} 个任务未抽取案例。"
    return {
        "summary": message,
        "trace": [
            *state["trace"],
            {
                "node": "report",
                "text": "汇总证据，等待人工复核",
            },
        ],
    }


def _human(state: State):
    decision = interrupt({"summary": state["summary"]})
    if decision not in ("acknowledge", "investigate"):
        raise ValueError("invalid review")
    label = "已阅" if decision == "acknowledge" else "需进一步排查"
    return {"decision": decision, "trace": [*state["trace"], {"node": "review", "text": label}]}


class Investigation:
    """One isolated graph per local run. The checkpoint contains only bounded evidence."""

    def __init__(self, baseline: str, candidate: str, mode: Mode = "offline"):
        if mode not in ("offline", "model"):
            raise ValueError("invalid mode")
        rows = align(baseline, candidate)
        self.id = uuid4().hex
        self.config = {"configurable": {"thread_id": self.id}}

        def analyze(_: State):
            stats = scan(rows)
            return {
                "stats": stats,
                "findings": [],
                "fallback": False,
                "trace": [
                    {"node": "align", "text": f"已对齐 {len(rows)} 对样本"},
                    {"node": "scan", "text": f"计算总体与 {len(stats['tasks'])} 个任务的配对差值"},
                ],
            }

        def act(state: State):
            action = state["action"]
            target = next(t for t in state["stats"]["tasks"] if t["ref"] == action["target"])
            if action["tool"] == "cases":
                result = cases(rows, target["name"])
                detail = f"抽取 {len(result)} 组失分案例"
            else:
                result = symptoms(rows, target["name"])
                detail = f"检查 {result['provided']} 条已提供的候选输出"
            return {
                "findings": [*state["findings"], {**action, "result": result}],
                "trace": [
                    *state["trace"],
                    {
                        "node": action["tool"],
                        "source": action["source"],
                        "text": f"{target['name']} · {detail}",
                    },
                ],
            }

        builder = StateGraph(State)
        for name, function in (
            ("scan", analyze),
            ("plan", _plan),
            ("act", act),
            ("report", _report),
            ("review", _human),
        ):
            builder.add_node(name, function)
        builder.add_edge(START, "scan")
        builder.add_edge("scan", "plan")
        builder.add_conditional_edges(
            "plan", lambda s: "act" if s["action"] else "report", ["act", "report"]
        )
        builder.add_edge("act", "plan")
        builder.add_edge("report", "review")
        builder.add_edge("review", END)
        self.graph = builder.compile(checkpointer=InMemorySaver())
        self.graph.invoke({"mode": mode}, self.config)
        rows.clear()  # The only resumable operation is the human decision.

    def snapshot(self):
        snapshot = self.graph.get_state(self.config)
        state = dict(snapshot.values)
        state.pop("action", None)
        return {**state, "id": self.id, "pending": bool(snapshot.next)}

    def review(self, decision: Decision):
        if not self.snapshot()["pending"]:
            raise ValueError("该报告已完成复核")
        if decision not in ("acknowledge", "investigate"):
            raise ValueError("未知复核选项")
        self.graph.invoke(Command(resume=decision), self.config)
        return self.snapshot()
