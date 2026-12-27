"use strict";
const $ = id => document.getElementById(id);
const num = v => v.toFixed(2);
const signed = v => (v > 0 ? "+" : "") + num(v);
const tone = v => v < 0 ? "neg" : v > 0 ? "pos" : "";
let current;

function node(tag, value = "", cls = "") {
  const el = document.createElement(tag);
  el.textContent = value;
  el.className = cls;
  return el;
}
async function post(path, data) {
  const options = {method: "POST"};
  if (data) {
    options.headers = {"Content-Type": "application/json"};
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const json = await response.json();
  if (!response.ok) throw new Error(json.detail || "诊断失败，请重试");
  return json;
}
function fail(id, err) {
  $(id).hidden = false;
  $(id).textContent = err.message;
}
function metric(title, value, note, cls) {
  const card = node("div", "", "metric");
  card.append(node("span", title), node("b", value, cls), node("small", note));
  return card;
}
function renderMetrics({overall: o, tasks, settings}) {
  const ci = o.interval;
  const n = tasks.filter(t => t.status === "alert").length;
  const interval = ci ? signed(ci[0]) + " 至 " + signed(ci[1]) : "分组不足";
  $("metrics").replaceChildren(
    metric("基线均分", num(o.before), o.n + " 对样本 · " + o.groups + " 个分组"),
    metric("候选均分", num(o.after), o.gained + " 题得分提高"),
    metric("总体变化", signed(o.delta), "95% 区间　" + interval, tone(o.delta)),
    metric("预警任务", n + " / " + tasks.length, "下降 ≥ " + settings.drop_limit + " 分 · 共 " + o.lost + " 题失分", n ? "neg" : "")
  );
}
function showTask(t) {
  for (const el of $("tasks").children) el.setAttribute("aria-pressed", String(el.dataset.ref === t.ref));
  $("task").textContent = t.name + " · " + t.lost + " 题失分";
  const get = tool => current.findings.find(f => f.target === t.ref && f.tool === tool)?.result;
  const symptom = get("symptoms");
  const items = get("cases");
  const messages = [];
  if (!t.interval) messages.push("分组不足，暂不估计区间");
  else messages.push("95% 区间 [" + t.interval.map(signed).join(", ") + "]");
  if (symptom) {
    const blank = symptom.provided ? "空答 " + symptom.blank + "/" + symptom.provided : "缺少候选文本";
    const same = symptom.comparable ? "同答异分 " + symptom.unchanged + "/" + symptom.comparable : "无成对输出";
    messages.push(blank + " · " + same);
  }
  $("observed").textContent = messages.join("　");
  $("cases").replaceChildren();
  if (!items) {
    $("cases").append(node("p", t.lost ? "本轮工具预算已用完，未抽取此任务的案例。" : "此任务没有失分样本。"));
    return;
  }
  for (const c of items) {
    const el = node("div", "", "case");
    const col = (label, value) => {
      const block = node("div");
      block.append(node("small", label), node("span", value ?? "未提供"));
      return block;
    };
    el.append(col(c.group, c.id), col("参考答案", c.answer), col("基线 · " + c.before, c.baseline),
      col("候选 · " + c.after, c.candidate));
    $("cases").append(el);
  }
}
function renderChart(stats, selected) {
  const {tasks, settings} = stats;
  const extent = Math.max(...tasks.flatMap(t => [Math.abs(t.delta), ...(t.interval || []).map(Math.abs)]));
  const bound = Math.max(10, Math.ceil(extent / 10) * 10);
  const pos = x => (50 + x / bound * 47) + "%";
  $("left").textContent = "−" + bound;
  $("right").textContent = "+" + bound;
  $("tasks").replaceChildren();
  for (const t of tasks) {
    const row = node("button", "", "row task");
    row.dataset.ref = t.ref;
    const label = node("div", t.name);
    label.append(node("small", t.n + " 题 · " + t.groups + " 组"));
    const plot = node("div", "", "plot " + tone(t.delta));
    if (t.interval) {
      const bar = node("div", "", "line");
      bar.style.left = pos(t.interval[0]);
      bar.style.right = pos(-t.interval[1]);
      plot.append(bar);
    }
    const dot = node("div", "", "dot");
    dot.style.left = pos(t.delta);
    plot.append(dot);
    row.append(label, node("span", num(t.before)), node("span", num(t.after)), plot,
      node("strong", signed(t.delta), tone(t.delta)));
    row.onclick = () => showTask(t);
    $("tasks").append(row);
  }
  $("method").textContent = "点击任务查看案例　·　按组配对 Bootstrap × " + settings.draws + "　·　少于 " + settings.min_groups + " 组省略区间";
  showTask(tasks.find(t => t.ref === selected) || tasks[0]);
}
function render(run, selected) {
  current = run;
  $("error").hidden = true;
  $("results").hidden = false;
  $("export").hidden = false;
  $("export").href = "/api/runs/" + run.id + "/report";
  renderMetrics(run.stats);
  renderChart(run.stats, selected);
  $("summary").textContent = run.summary;
  $("pending").textContent = run.pending ? "待复核" : run.decision === "investigate" ? "需进一步排查" : "已阅";
  $("review").hidden = !run.pending;
  $("trace").replaceChildren();
  for (const step of run.trace) {
    const item = node("li");
    item.append(node("span", step.node), node("div", step.text));
    $("trace").append(item);
  }
  $("steps").textContent = run.trace.length + " 步";
}
let loading = false;
async function load(files) {
  if (loading) return;
  loading = true;
  $("submit").disabled = $("open").disabled = $("reset").disabled = true;
  $("upload-error").hidden = true;
  try {
    let run;
    if (files) {
      const [base, next] = files;
      if (files.some(f => f.size > 4194304)) throw new Error("每个文件最大 4 MiB");
      const read = async f => new TextDecoder("utf-8", {fatal:true}).decode(await f.arrayBuffer());
      run = await post("/api/runs", {baseline: await read(base), candidate: await read(next)});
      $("pair").textContent = base.name + "　→　" + next.name;
      $("import").close();
    } else {
      run = await post("/api/demo");
      $("pair").textContent = "基线模型　→　蒸馏候选　 /　模拟预测，未运行训练";
    }
    $("reset").hidden = !files;
    $("source").textContent = files ? "LOCAL RUN · 本地评测" : "SYNTHETIC DEMO · 合成示例";
    render(run);
  } catch (err) {
    fail($("import").open ? "upload-error" : "error", err);
  } finally {
    loading = false;
    $("submit").disabled = $("open").disabled = $("reset").disabled = false;
  }
}
$("reset").onclick = () => load();
$("open").onclick = () => $("import").showModal();
$("close").onclick = () => $("import").close();
$("upload").onsubmit = e => {
  e.preventDefault();
  load([$("baseline").files[0], $("candidate").files[0]]);
};
for (const b of document.querySelectorAll("[data-review]")) b.onclick = async () => {
  const buttons = document.querySelectorAll("[data-review]");
  const id = current.id;
  buttons.forEach(x => x.disabled = true);
  try {
    const run = await post("/api/runs/" + id + "/review", {decision:b.dataset.review});
    if (current.id === id) render(run, document.querySelector('[aria-pressed="true"]')?.dataset.ref);
  } catch (err) { fail("error", err); }
  finally { buttons.forEach(x => x.disabled = false); }
};
const embedded = $("sample-data");
if (embedded) {
  const {run, report} = JSON.parse(embedded.textContent);
  $("pair").textContent = "基线模型　→　蒸馏候选　 /　只读示例，点击任务切换案例";
  $("open").hidden = true;
  document.querySelector(".api").hidden = true;
  document.querySelector(".online").textContent = "离线报告预览";
  render(run);
  $("review").hidden = true;
  $("export").href = URL.createObjectURL(new Blob([report], {type: "text/markdown;charset=utf-8"}));
  $("export").download = "slicepilot-demo.md";
} else {
  load();
}
