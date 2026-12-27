# SlicePilot · 大模型评测回归诊断智能体

**候选模型总分涨了，哪些能力却退步了？** SlicePilot 对齐两轮逐题评分，计算差值和不确定性，选择值得检查的任务，展示失分案例，最后停下来等人复核。适合蒸馏、指令微调或提示词改动后的离线评测。

![四个模拟任务的配对均差与区间](docs/overview.svg)

示例中的 240 对预测均为合成数据。总体均分从 70.83 变为 77.92，逐题平均变化为 **+7.08 分**，95% 区间为 **[−0.42, +15.01]**。其中摘要核对下降 **26.67 分**，有 18 题失分、2 题得分提高。建议先看这些例子，检查候选输出和评分规则。当前样本无法证明总体提升，也不能据此归因于某种蒸馏损失。

[阅读示例报告](docs/example.md) · [下载后双击预览交互页面](docs/demo.html) · [诊断方法与局限](docs/design.md)

## 快速运行

Python 3.11–3.14。默认离线策略无需 API Key、模型权重或 GPU。首次安装依赖需要联网。

```bash
uv sync --locked --extra dev
uv run slicepilot demo
uv run slicepilot serve
```

在浏览器打开 [本地工作台](http://127.0.0.1:8765)。点击任意任务查看对应案例，选择“标记需排查”或“确认已阅”，再导出 Markdown 报告。点击“导入评测”可下载一对 JSONL 样例。需要更换端口时加 `--port 8766`。

已有 Python 虚拟环境时也可使用 `python -m pip install -e ".[dev]"` 和 `python -m slicepilot demo`。

## 使用自己的结果

两次评测分别保存在 UTF-8 编码的文件中。支持每行一个对象的 JSONL、JSON 数组，以及包含 `details` 数组的 JSON 报告。以下是基线和候选中同一题的两条记录。

```json
{"id":"q-17","task":"字段抽取","group":"doc-3","answer":"18万","prediction":"18万","correct":true}
```

```json
{"id":"q-17","task":"字段抽取","group":"doc-3","answer":"18万","prediction":"81万","correct":false}
```

| 字段 | 约定 |
| --- | --- |
| `id` | 必填，单侧唯一。两侧 ID 集合须完全一致，行序无关 |
| `score` 或 `correct` | 二选一。前者是 0 到 1 的数值，后者是布尔值。分数越高越好 |
| `task` | 可选。缺省归入同一任务，提供后可分项诊断 |
| `group` | 可选。相关题共用分组，如文档 ID。缺省按题独立处理 |
| `answer` | 可选。两侧必须一致，便于发现参考答案漂移 |
| `prediction` | 可选。网页最多展示每条前 160 个字符，统计时仍读取完整内容 |

```bash
uv run slicepilot compare baseline.jsonl candidate.jsonl --output report.md
uv run slicepilot compare baseline.jsonl candidate.jsonl --format json --output details.json
```

每侧最多 4 MiB、10,000 条记录、24 个任务。程序按题等权重算均值，忽略文件中原有的总分。使用相同数据版本、评分标准和生成条件由调用者负责。Markdown 保留任务名和汇总，不包含题目 ID 或预测原文。详细 JSON 含样本片段，请先检查再分享。

## 智能体如何决定下一步

```mermaid
flowchart LR
    A[逐题校验与配对] --> B[统计总体和各任务]
    B --> C{选择下一步}
    C -->|有失分且预算充足| D[抽样或检查输出]
    D -->|更新观察记录| C
    C -->|已完成或达到上限| E[汇总证据]
    E --> F[人工复核 interrupt]
    F -->|Command resume| G[记录复核决定]
```

- **离线策略**按分差和失分题数排序，优先给预警任务抽取不同文档的案例。若任务均分下降，继续检查空答、相同输出却得分不同等现象。没有失分时直接出报告。
- **模型规划**仅在 CLI 显式传入 `--mode model` 后启用。有多个合法选项时，模型从工具和匿名任务编号的候选集合中选择一步。统计、筛选和结论模板始终在本地执行。非法动作、接口异常或配置缺失触发离线回退，轨迹会记录原因类别。
- **执行边界**每次最多运行 6 次诊断工具，同一工具和任务组合不重复。网页通过 LangGraph 的内存检查点暂存复核状态。人工选择只改变报告记录，不会启动训练、修改模型或发布服务。

如果已有兼容 Chat Completions 的本地服务，可以在 PowerShell 中显式启用规划。

```powershell
$env:SLICEPILOT_BASE_URL = "http://127.0.0.1:8000/v1"
$env:SLICEPILOT_MODEL = "your-served-model"
uv run slicepilot demo --mode model
```

远端服务须使用 HTTPS。需要认证时通过环境变量 `SLICEPILOT_API_KEY` 提供，不要写入仓库。模型请求含任务统计、匿名编号、工具选项和观察计数。使用外部服务前请确认这些汇总可对外发送，且可能产生费用。网页始终使用离线策略。

## 验证

```bash
uv run pytest
uv run ruff check slicepilot tests scripts
uv run ruff format --check slicepilot tests scripts
uv run python scripts/build_demo.py
```

最后一行从同一次离线运行重建 README 图表、Markdown 报告和单文件 HTML。测试覆盖错配与重复输入、分组采样、动作校验、预算耗尽、人工复核和 API。模型规划测试使用模拟响应。项目未附带训练数据、模型权重或真实实验结果。

## 代码入口

| 文件 | 作用 |
| --- | --- |
| [records.py](slicepilot/records.py) | 校验数据、拒绝错配、支持 details 格式 |
| [analysis.py](slicepilot/analysis.py) | 配对统计、案例抽样、异常输出计数 |
| [agent.py](slicepilot/agent.py) | LangGraph 状态、条件路由、预算和复核 |
| [planner.py](slicepilot/planner.py) | 可选模型请求及结构化响应约束 |
| [web.py](slicepilot/web.py) | 本地 FastAPI 接口和报告缓存 |
| [tests](tests) | 离线测试与失败场景 |
