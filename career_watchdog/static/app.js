"use strict";
const $ = (s) => document.querySelector(s);
const e = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const paths = {
  home: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  profiles:
    "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2",
  sources:
    "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM2 12h20M12 2q-9 10 0 20 9-10 0-20",
  jobs: "M3 7h18v14H3zM8 7V3h8v4M3 12q9 5 18 0M12 13v3",
  settings:
    "M3 6h12m4 0h2M3 12h3m5 0h10M3 18h10m5 0h3M19 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0M10 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0M17 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0",
  sync: "M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6M4 14a8 8 0 0 0 14 4l3-3m0 6v-6h-6",
  badge: "M12 2l3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1Z",
  bell: "M5 10a7 7 0 1 1 14 0v5l2 3H3l2-3zM10 21h4",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  plus: "M12 5v14M5 12h14",
  open: "M14 4h6v6M20 4 9 15M10 5H4v15h15v-6",
  ai: "M10 4q0 8 8 8-8 0-8 9 0-9-8-9 8 0 8-8M19 2v6m-3-3h6",
};
const icon = (k) =>
  `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`;
const pages = {
  home: ["概览", "掌握招聘动态与匹配进度"],
  profiles: ["我的画像", "为不同方向保存独立画像，每轮使用一份"],
  sources: ["招聘来源", "管理关注的公司、招聘范围与适配器版本"],
  jobs: ["岗位与匹配", "查看岗位原文，按不同画像试算匹配度"],
  settings: ["通知与设置", "配置本地运行、模型与微信通知"],
};
const statusNames = {
  pending: "待发送",
  sending: "发送中",
  blocked: "等待会话",
  review: "需核实",
  unknown: "结果未知",
  accepted: "已受理",
  retry: "等待重试",
  running: "检查中",
  partial: "覆盖不完整",
  complete: "已完成",
  failed: "失败",
  verified: "验证通过",
  baseline: "首次清点",
  excluded: "已排除",
  queued: "已排队",
  skipped: "未启用微信推送",
  mixed: "各账号状态不同",
  cancelled: "已取消",
  suppressed: "已取消",
  needs_match: "等待匹配",
  ready: "待排版",
  solo: "高匹配",
  digest: "汇总",
};
const status = (s) => e(statusNames[s] || s);
const dt = (t) =>
  t
    ? new Date(t).toLocaleString("zh-CN", {
        timeZone: "Asia/Shanghai",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "暂无";
const button = (act, text, id = "", cls = "", ic = "") =>
  `<button class="${cls}" data-act="${act}" data-id="${e(id)}">${ic ? icon(ic) : ""}${e(text)}</button>`;
const badge = (text, cls = "") =>
  `<span class="badge ${cls}">${e(text)}</span>`;
const link = (url, label) =>
  `<a class="btn" href="${e(url)}" target="_blank" rel="noopener noreferrer">${label}${icon("open")}</a>`;
const empty = (title, desc, ic = "jobs") =>
  `<div class="empty">${icon(ic)}<h3>${title}</h3><p>${desc}</p></div>`;
const field = (key, label, value = "", type = "text", placeholder = "") =>
  `<label>${label}<input id="${key}" type="${type}" value="${e(value)}" placeholder="${e(placeholder)}"></label>`;
const checkbox = (id, label, checked = false) =>
  `<label class="check"><input id="${id}" type="checkbox" ${checked ? "checked" : ""}>${label}</label>`;
const get = (k) => $("#" + k).value.trim(),
  checked = (k) => $("#" + k).checked;
let state,
  page,
  editing,
  rows = [],
  offset = 0,
  timer,
  chat = [],
  jobFocus,
  filters = { search: "", site: "", minimum: 0, blocked: false };
function toast(message) {
  const el = $("#toast");
  if ($("#modal").open) $("#modal").append(el);
  else document.body.append(el);
  el.textContent = message;
  el.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (el.hidden = true), 4100);
}
function modal(title, body) {
  $("#modalTitle").textContent = title;
  $("#form").innerHTML = body;
  if (!$("#modal").open) $("#modal").showModal();
  $("#modal").scrollTop = 0;
}
function closeModal() {
  $("#modal").close();
  $("#form").replaceChildren();
  chat = [];
  editing = null;
}
$("#modal").addEventListener("cancel", (event) => {
  event.preventDefault();
  closeModal();
});
async function api(path, method = "GET", body) {
  const options = {
    method,
    headers: { "X-Career-Watchdog-Token": state?.token || "" },
  };
  if (body instanceof File) options.body = body;
  else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch("/api/" + path, options);
  const data = await response.json().catch(() => ({ detail: "本机服务异常" }));
  if (!response.ok) throw Error(data.detail || "操作失败");
  return data;
}
const post = (path, body) => api(path, "POST", body);
const mark = (s) =>
  `<div class="mark ${e(s.site_key)}">${e(s.company[0])}</div>`;
function siteStatus(s) {
  if (s.blocked) return badge("已屏蔽", "bad");
  if (!s.version) return badge("待验证", "warn");
  if (s.paused_reason) return badge("已暂停", "warn");
  if (!s.enabled) return badge("未启用");
  if (s.status === "partial") return badge("覆盖不完整", "warn");
  return badge(
    s.status === "running" ? "检查中" : s.baseline ? "运行中" : "待清点",
    "good",
  );
}
function tasks() {
  return state.tasks
    .slice(0, 4)
    .map(
      (t) =>
        `<div class="line"><div class="grow"><b>${e(t.name)}</b><small>${e(t.message)} · ${dt(t.created)}</small></div>${t.result ? button("report", "结果", t.id, "link") : badge(status(t.status), t.status === "failed" ? "bad" : "good")}</div>`,
    )
    .join("");
}
const art = `<svg class="radar" viewBox="0 0 400 320" fill="none" stroke="currentColor">
<defs><linearGradient id="sweep" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#5ce3c5" stop-opacity="0"/><stop offset="1" stop-color="#5ce3c5" stop-opacity=".45"/></linearGradient></defs>
<g opacity=".25">${[32, 64, 96, 128, 160].map((r) => `<circle cx="202" cy="160" r="${r}"/>`).join("")}<path d="M20 160H390M202 0v320M90 48l224 224M90 272 314 48" stroke-dasharray="4 6"/></g>
<path d="M202 160V32A128 128 0 0 1 314 98Z" fill="url(#sweep)" stroke="none"/><path d="M202 160 314 98" stroke-width="2"/>
${[
  [202, 160],
  [279, 117],
  [136, 99],
  [241, 214],
  [111, 193],
]
  .map(
    ([x, y]) =>
      `<circle cx="${x}" cy="${y}" r="11" fill="#8affde" opacity=".16"/><circle cx="${x}" cy="${y}" r="3.5" fill="#94fce4"/>`,
  )
  .join("")}</svg>`;
function home() {
  const active = state.profiles.find((x) => x.active),
    on = state.sites.filter((s) => s.enabled && !s.blocked).length;
  const hero = active
    ? `<small>生效画像　/　V${active.version}</small><h2>${e(active.body.name)}</h2><p>${e([...active.body.roles, ...active.body.locations].join(" · ") || "新岗位将按当前画像匹配")}</p>${button("go", "查看岗位", "jobs", "", "arrow")}`
    : `<small>求职工作区</small><h2>从一份求职画像开始</h2><p>导入脱敏简历，或聊聊你想找的工作。雷达会为新岗位打分。</p><div class="row">${button("newProfile", "创建求职画像", "", "", "plus")}${button("aiProfile", "简历 / 对话", "", "secondary", "ai")}</div>`;
  const cards = [
    ["启用来源", on + " / " + state.sites.length, "sources"],
    ["已收录岗位", state.stats.jobs, "jobs"],
    ["近 24 小时新增", state.stats.recent, "sync"],
    ["待处理通知", state.stats.pending, "bell"],
  ];
  return `<div class="hero">${art}<div>${hero}</div></div><div class="metrics">${cards.map(([t, v, i]) => `<div class="metric"><i>${icon(i)}</i><p>${t}</p><strong>${v}</strong></div>`).join("")}</div>
 <div class="cols"><div class="stack"><section class="card"><div class="spread"><h2>招聘来源</h2>${button("go", "管理来源", "sources", "link", "arrow")}</div><div class="pad">
 ${state.sites
   .slice(0, 5)
   .map(
     (s) =>
       `<div class="line">${mark(s)}<div class="grow"><h3>${e(s.company)} <span class="muted">· ${e(s.label)}</span></h3><small>${e(s.host)}</small></div>${siteStatus(s)}${button(s.enabled || s.blocked ? "go" : "enable", s.enabled || s.blocked ? "管理" : "启用", s.enabled || s.blocked ? "sources" : s.id, "link")}</div>`,
   )
   .join("")}</div></section>
 <section class="card"><div class="spread"><h2>最新岗位</h2>${button("go", "查看全部", "jobs", "link")}</div>${rows.length ? jobLines(rows.slice(0, 4)) : empty("还没有收录岗位", "启用招聘来源后，首次检查将静默建立清单。")}</section></div>
 <div class="stack"><section class="card"><div class="spread"><h2>运行状态</h2>${badge("本机运行", "good")}</div>
 <div class="pad">${[
   ["下次定时检查", dt(state.next_run)],
   ["检查周期", state.settings.interval_minutes + " 分钟"],
   [
     "画像助手",
     state.settings.model.enabled ? state.settings.model.name : "未配置",
   ],
   [
     "微信通知",
     state.channel.enabled_count
       ? `${state.channel.ready_count} / ${state.channel.enabled_count} 个启用账号就绪`
       : "未启用推送",
   ],
 ]
   .map(
     ([k, v]) =>
       `<div class="line"><p class="grow">${k}</p><b>${e(v)}</b></div>`,
   )
   .join("")}</div>
 <div class="tools">${button("go", "通知与设置", "settings", "link", "settings")}</div></section>
 <section class="card"><h2>最近任务</h2>${tasks() || empty("暂无任务", "试运行和检查记录会显示在这里。", "sync")}</section></div></div>`;
}
function profiles() {
  return `<div class="stack"><div class="hint good">保存新版本不会自动替换当前画像。切换从下一轮开始生效，历史岗位不会重复通知。</div><div class="cols equal">
 ${state.profiles
   .map(
     (
       p,
       i,
     ) => `<section class="card"><div class="spread"><h2>${e(p.body.name)} <span class="muted">v${p.version}</span></h2>${badge(p.active ? "生效中" : p.state === "draft" ? "草稿" : "已保存", p.active ? "good" : "")}</div>
 <div class="tags block">${[...p.body.roles, ...p.body.locations, ...p.body.skill_targets].map((x) => badge(x)).join("") || "暂无目标条件"}</div><small>保存于 ${dt(p.created)} · ${p.body.required_dimensions.length} 项必选条件</small>
 <div class="tools">${p.state !== "draft" ? button(p.active ? "disableProfile" : "activate", p.active ? "停用" : "设为生效", i, "primary") : ""}${button("edit", "编辑", i)}${button("clone", "复制", i)}${button("erase", "删除", i, "plain danger")}</div></section>`,
   )
   .join("")}</div>
 ${state.profiles.length ? "" : `<div class="card">${empty("建立第一份画像", "可以手动填写，也可以用脱敏材料和 AI 对话。", "profiles")}</div>`}</div>`;
}
function siteCards(q = "") {
  return (
    state.sites
      .filter((s) =>
        (s.company + s.host + s.label).toLowerCase().includes(q.toLowerCase()),
      )
      .map(
        (s) => `<section class="card">
 <div class="spread"><div class="row">${mark(s)}<div class="grow"><h2>${e(s.company)} · ${e(s.label)}</h2><small>${e(s.host)}　${s.version ? "v" + s.version : "无可用版本"}</small></div></div>${siteStatus(s)}</div>
 <p class="pad">范围内 ${s.count} 岗　·　进度 ${s.pages || 0} / ${s.total || "—"} 页　·　上次完整检查 ${dt(s.last_full)}</p>
 ${s.error || s.paused_reason ? `<div class="hint warn block">${e(s.paused_reason || s.error)}</div>` : ""}
 <div class="tools">${link(s.url, "官网列表")}
 ${!s.blocked && s.version ? button("enable", s.enabled ? "暂停" : "启用", s.id, s.enabled ? "" : "primary") + button("verify", "试运行", s.id) + (s.enabled ? button("sync", "立即检查", s.id) : "") : ""}
 ${s.blocked ? "" : button("repair", "AI 修复", s.id, "", "ai")}${button("versions", "版本", s.id)}${button("block", s.blocked ? "解除屏蔽" : "屏蔽网站", s.id, "plain danger")}</div></section>`,
      )
      .join("") ||
    empty("没有符合条件的来源", "试试其他公司名称或域名。", "sources")
  );
}
function sources() {
  return `<div class="stack"><div class="hint good">首次启用将静默清点现有岗位。试运行只验证样例，不写入正式岗位库，也不会发送消息。</div>
 <input id="siteQ" placeholder="搜索公司、招聘域名或范围" aria-label="搜索公司"><div class="stack" id="siteList">${siteCards()}</div>
 <section class="card"><h2>最近任务</h2>${tasks() || "<p>暂无任务</p>"}</section></div>`;
}
function jobLines(list) {
  return list
    .map(
      (
        j,
      ) => `<div class="line"><div class="grow"><h3>${e(j.payload.title)}</h3><p>${e(j.payload.company)} · ${e(j.payload.locations.map((x) => x.raw).join(" / ") || "地点待核实")} · ${dt(j.first_seen)}</p>
 <small>${j.blocked ? "已屏蔽 · " : ""}${j.visible ? "" : "已不可见 · "}${status(j.notification || j.stage)}</small></div>
 ${badge(j.result?.score == null ? "未评分" : j.result.score + " 分", j.result?.tier === "solo" ? "good" : "")}${button("detail", "详情", j.id, "link")}</div>`,
    )
    .join("");
}
function jobs() {
  return `<div class="stack"><div class="filters"><input id="search" value="${e(filters.search)}" placeholder="岗位名称或城市" aria-label="岗位名称或城市">
 <select id="site" aria-label="公司"><option value="">全部公司</option>${state.sites.map((s) => `<option value="${e(s.site_key)}" ${filters.site === s.site_key ? "selected" : ""}>${e(s.company)}</option>`).join("")}</select>
 ${fieldInput("minimum", filters.minimum, "最低分", "number")}${button("filter", "筛选", "", "primary")}</div>
 ${checkbox("includeBlocked", "包括已屏蔽网站", filters.blocked)}<div class="card">${rows.length ? jobLines(rows) : empty("没有符合条件的岗位", "请调整筛选条件，或检查已启用的招聘来源。")}</div>
 <div class="row">${offset ? button("prev", "上一页") : ""}第 ${offset / 40 + 1} 页${rows.length === 40 ? button("next", "下一页") : ""}</div></div>`;
}
function fieldInput(key, value, label, type) {
  return `<input id="${key}" type="${type}" aria-label="${label}" placeholder="${label}" value="${e(value)}">`;
}
function scorePanel(result) {
  if (!result) return "<p>暂无正式评分，可在下方试算。</p>";
  return `<div class="spread"><h3>${e(result.profile)} ${result.version ? "v" + result.version : ""}</h3><b class="score">${result.score ?? "未评分"} · ${status(result.tier)}</b></div>
 ${result.rows.map((r) => `<div class="line"><strong>${r.label}</strong><div class="grow"><p>${e(r.actual)}</p><small>画像条件 · ${e(r.want)}</small></div>${r.points} / ${r.weight}</div>`).join("")}<p class="danger">${e(result.reasons.join("、"))}</p>${result.analysis ? `<pre>${e(result.analysis)}</pre>` : ""}`;
}
function jobDetail(j) {
  jobFocus = j;
  const p = j.payload;
  modal(
    "岗位详情",
    `<div class="stack"><h2>${e(p.title)}</h2><p>${e([p.company, p.group, p.department, p.team, p.category, p.locations.map((x) => x.raw).join("/")].filter(Boolean).join(" · "))}</p><div>${link(p.original_url, "岗位原文")}</div>
 <p>编号 ${e(p.external_id)}　·　首次发现 ${dt(j.first_seen)}</p><div class="hint ${p.experience.state === "conflict" ? "warn" : "good"}">经验 ${e(p.experience.raw.join(" / ") || "未披露")} ${p.experience.state === "conflict" ? "（要求冲突，需核实）" : ""}　·　薪资 ${e(p.salary.raw || "未披露")}</div>
 <div id="scorePanel">${scorePanel(j.result)}</div>
 <div class="row"><select id="trialProfile" aria-label="试算画像">${state.profiles.map((x, i) => `<option value="${i}">${e(x.body.name)} v${x.version}</option>`).join("")}</select>${state.profiles.length ? button("trial", "仅试算", "", "primary") : "请先添加画像"}</div>
 <h3>岗位职责</h3><p class="text">${e(p.responsibilities || "请查看官网详情")}</p><h3>岗位要求</h3><p class="text">${e(p.requirements || "请查看官网详情")}</p></div>`,
  );
}
const dims = {
  role: "职位",
  location: "地点",
  experience: "经验",
  organization: "组织",
  industry: "行业",
  salary: "薪资",
  skill: "技能",
};
const lists = {
  roles: "目标职位",
  locations: "目标地点",
  organizations: "公司 / 部门 / 团队",
  industries: "行业",
  skill_targets: "参与评分的技能",
  exclude_keywords: "排除词",
  skills: "已有技能",
  projects: "项目经历",
};
const weights = [30, 20, 20, 10, 10, 10, 10];
function editor(p = {}, id = null) {
  editing = { p, id };
  modal(
    id ? "编辑画像版本" : "新建画像",
    `<div class="stack">
 <div class="hint good">手动填写后可直接保存。多个条件用逗号分隔，经历与求职偏好分开记录。</div>
 ${field("name", "画像名称 *", p.name || "", "text", "例：广深后端开发")}
 <div class="fields">${Object.entries(lists)
   .map(([k, v]) => field(k, v, (p[k] || []).join("，")))
   .join("")}
 ${field("max_required_months", "可接受的最低经验门槛上限（月）", p.max_required_months, "number")}
 ${field("min_monthly_cny", "期望税前月薪下限（元）", p.min_monthly_cny, "number")}
 ${field("experience_months", "实际经验（月）", p.experience_months, "number")}</div>
 ${field("education", "教育经历", p.education)}
 ${p.evidence?.length ? `<div class="hint warn">请确认 AI 提取的依据<br>${e(p.evidence.join(" · "))}</div>` : ""}
 <details><summary>权重、必选项和未知策略</summary>
 ${Object.entries(dims)
   .map(
     ([key, label], i) =>
       `<div class="line"><div class="grow">${label}</div><div style="width:90px">${fieldInput("w" + key, p.weights?.[key] ?? weights[i], label + "权重", "number")}</div>${checkbox("req" + key, "必选", p.required_dimensions?.includes(key))}</div>`,
   )
   .join("")}
 <div class="pad">${checkbox("strict", "必选信息未披露时直接排除", p.strict_unknown)}</div>
 <p class="pad">职位别名（JSON）</p><textarea id="aliases">${e(JSON.stringify(p.role_aliases || { 后端开发: ["后台开发"] }))}</textarea></details></div>
 <div class="footer">${button("draft", "保存草稿") + button("save", "保存") + button("saveActive", "保存并生效", "", "primary")}</div>`,
  );
}
function readProfile() {
  const p = {
    ...editing.p,
    name: get("name"),
    education: get("education"),
    required_dimensions: [],
    weights: {},
    strict_unknown: checked("strict"),
  };
  if (!p.name) throw Error("请填写画像名称");
  for (const key of Object.keys(lists))
    p[key] = get(key)
      .split(/[，,、\n]/)
      .map((x) => x.trim())
      .filter(Boolean);
  for (const key of [
    "experience_months",
    "max_required_months",
    "min_monthly_cny",
  ])
    p[key] = get(key) === "" ? null : Number(get(key));
  for (const key of Object.keys(dims)) {
    p.weights[key] = Number(get("w" + key));
    if (checked("req" + key)) p.required_dimensions.push(key);
  }
  try {
    p.role_aliases = JSON.parse(get("aliases"));
  } catch {
    throw Error("职位别名 JSON 无效");
  }
  return p;
}
function intake() {
  const m = state.settings.model;
  chat = [];
  modal(
    "从简历或对话建立画像",
    `<div class="stack">
 <div class="hint warn"><h3>请先脱敏，保护个人信息</h3>请移除姓名、手机号、邮箱、证件号、住址、照片、二维码、个人链接及客户或公司的保密信息。自动遮盖可能遗漏，请逐项复核。也可以直接描述求职意向。</div>
 ${checkbox("consent", "我已检查材料，同意在本机解析")}
 <fieldset id="inputArea" class="stack" disabled style="border:0;padding:0;margin:0">
 <label>上传文件 · PDF、Word、图片或 TXT（最多 10 MB）<input type="file" id="file" accept=".txt,.pdf,.docx,.doc,.png,.jpg,.jpeg,.webp"></label>
 <label>脱敏预览或对话内容<textarea id="text" rows="7" placeholder="例如，我有三年后端经验，想在深圳从事 Python 开发…"></textarea></label>
 <div id="question"></div>
 <p>发送至${state.remote ? "远程" : "本机"}模型 · ${e(m.base_url)} · ${e(m.name || "未配置")}</p>
 ${checkbox("reviewed", "我已复核以上实际待发送的文本")}
 ${state.remote ? checkbox("remoteOK", "我同意本次向上述远程服务发送脱敏文字") : ""}</fieldset>
 <div class="footer">${button("newProfile", "改用手填") + button("ask", "生成画像草稿", "", "primary", "ai")}</div></div>`,
  );
  $("#consent").onchange = () => {
    $("#inputArea").disabled = !checked("consent");
  };
  const reset = () => {
    $("#reviewed").checked = false;
    if ($("#remoteOK")) $("#remoteOK").checked = false;
  };
  $("#text").oninput = reset;
  $("#file").onchange = async () => {
    const file = $("#file").files[0];
    if (!file || !checked("consent")) return;
    reset();
    $("#question").textContent = "正在本机解析…";
    const area = $("#text");
    try {
      const res = await post(
        "materials/preview?consent=true&ext=" +
          encodeURIComponent(file.name.split(".").pop()),
        file,
      );
      if (area.isConnected) {
        area.value = res.text;
        reset();
        $("#question").textContent = "已完成本机解析，请删改敏感内容。";
      }
    } catch (err) {
      if (area.isConnected) $("#question").textContent = err.message;
    }
  };
}
function settings() {
  const s = state.settings,
    m = s.model;
  const opts = {
    interval_minutes: "检查间隔（分钟）",
    site_budget_minutes: "单站预算（分钟）",
    solo_min_score: "单发门槛",
    digest_min_score: "汇总最低分",
    digest_max_jobs: "每条汇总最多岗位",
    text_budget_chars: "单条消息字符预算",
  };
  return `<div class="cols equal"><div class="stack"><section class="card stack"><div class="spread"><h2>模型服务</h2>${button("deepseek", "填入 DeepSeek 配置", "", "link")}</div>
 ${checkbox("modelOn", "启用 OpenAI 兼容接口", m.enabled)}
 ${field("base", "服务地址", m.base_url)}${field("modelName", "模型名称", m.name, "text", "输入实际模型名称")}${field("timeout", "超时（秒）", m.timeout_seconds, "number")}
 <p>密钥仅从本地 .env 的 CAREER_WATCHDOG_API_KEY 读取。远程地址需使用 HTTPS，切换服务前请核对密钥。测试只发送固定问候，以下用途需分别授权。</p>
 <div class="row">${[
   ["profile", "画像助手"],
   ["adapter", "来源助手"],
   ["analysis", "岗位分析"],
 ]
   .map(([k, v]) => checkbox("allow" + k, v, m.remote_purposes.includes(k)))
   .join("")}</div>
 <div class="row">${button("config", "保存设置", "", "primary") + button("testAI", "测试已保存的模型")}</div></section>
 <section class="card stack"><h2>检查与推送策略</h2><div class="fields">${Object.entries(
   opts,
 )
   .map(([k, v]) => field(k, v, s[k], "number"))
   .join(
     "",
   )}</div><div>${button("config", "保存设置", "", "primary")}</div></section></div>
 <div class="stack"><section class="card"><div class="spread"><h2>微信 ClawBot</h2>${button("addWechat", "添加账号", "", "primary", "plus")}</div><div id="channel" class="pad">${channel()}</div></section>
 <section class="card"><div class="spread"><h2>通知记录</h2>${button("refresh", "刷新", "", "link", "sync")}</div>
 ${rows.map((m) => `<details class="pad"><summary>${e(m.account_label)} · ${dt(m.created)} · ${status(m.status)}</summary><pre>${e(m.body || "内容已清除")}</pre>${["unknown", "review"].includes(m.status) && m.body ? button("received", "确认已收到", m.id) + (m.enabled ? button("resend", "手动重发", m.id, "danger") : "") : ""}</details>`).join("") || empty("暂无通知", "只有新增岗位会进入通知队列。", "bell")}</section></div></div>`;
}
function channel() {
  const { accounts, enabled_count, ready_count } = state.channel;
  if (!accounts.length)
    return empty(
      "添加微信接收岗位通知",
      "为每个微信取个备注名，扫码绑定后可独立开启推送。",
      "bell",
    );
  return `<div class="hint good">已启用 ${enabled_count} / ${accounts.length} 个账号，${ready_count} 个会话就绪。每条新通知都会发给全部启用的账号。</div>
  ${accounts.map(accountCard).join("")}`;
}

function accountCard(account) {
  const {
    id,
    label,
    enabled,
    binding,
    bound,
    confirmed,
    ready,
    needs_code,
    image,
    stage,
    error,
  } = account;
  const toggle = enabled || (confirmed && !binding && !account.invalid);
  const controls = [];
  if (binding) {
    controls.push(button("cancelBind", "取消绑定", id));
  } else {
    if (bound && !confirmed && !account.invalid)
      controls.push(button("confirm", "确认本人接收", id, "primary"));
    if (ready && enabled) controls.push(button("testSend", "单独试发", id));
    controls.push(
      button(
        "bind",
        bound ? "重新绑定" : "扫码绑定",
        id,
        bound ? "" : "primary",
      ),
    );
    controls.push(button("renameWechat", "改备注", id, "link"));
    if (!enabled)
      controls.push(button("removeWechat", "移除", id, "plain danger"));
  }
  return `<section class="wechat-account">
    <div class="spread"><h3>${e(label)}</h3>
      <button type="button" role="switch" aria-label="${e(label)} 接收岗位推送" aria-checked="${enabled}" data-act="toggleWechat" data-id="${e(id)}" class="push-toggle" ${toggle ? "" : "disabled"}>${enabled ? "推送已开" : "推送已关"}<i></i></button>
    </div>
    <small>${e(stage)}</small>
    ${error ? `<p class="danger">${e(error)}</p>` : ""}
    ${image && !needs_code ? `<img alt="${e(label)} 的绑定二维码" class="qr" src="${e(image)}">` : ""}
    ${needs_code ? `<div class="row block"><label>手机验证码<input id="code-${e(id)}" type="password" inputmode="numeric" autocomplete="one-time-code" maxlength="12"></label>${button("code", "提交验证码", id, "primary")}</div>` : ""}
    <div class="tools">${controls.join("")}</div>
  </section>`;
}

function editWechat(account) {
  modal(
    account ? "修改账号备注" : "添加微信 ClawBot",
    `<div class="stack">${field("accountName", "账号备注（最多 40 字）", account?.label || "", "text", "例如：工作微信")}
    ${account ? "" : "<p>扫码并确认本人接收后，向 ClawBot 发送一条消息建立会话。新账号默认关闭推送，请按需开启。</p>"}
    </div><div class="footer">${button("saveWechat", account ? "保存" : "保存并扫码", account?.id || "", "primary")}</div>`,
  );
}

async function refreshChannel(force = false) {
  const channelNode = $("#channel");
  if (!channelNode) return;
  const updated = await api("wechat/accounts");
  if (
    !channelNode.isConnected ||
    (!force &&
      (document.activeElement?.id.startsWith("code-") || $("#modal").open))
  )
    return;
  if (force || JSON.stringify(updated) !== JSON.stringify(state.channel)) {
    state.channel = updated;
    channelNode.innerHTML = channel();
  }
}

function wizard(site) {
  modal(
    site ? "修复来源 · " + site.company : "添加招聘网站",
    `<div class="stack">
 <div class="hint good">仅添加允许自动读取的公开招聘网站。模型根据公开页面结构生成受限规则，并验证列表、翻页、详情和编号。验证通过后需手动启用版本。</div>
 ${site ? "" : field("company", "公司名称（可选）") + field("url", "招聘列表地址", "", "url", "https://…")}
 <label>关注点与筛选范围<textarea id="focus" rows="5" placeholder="例如，只看社招主列表，保留城市、团队、经验和薪资，排除推荐岗位。"></textarea></label>
 <p>模型 · ${e(state.settings.model.name || "尚未启用")}　${e(state.settings.model.base_url)}</p></div>
 <div class="footer">${button("build", "生成并试运行", site?.id || "", "primary", "ai")}</div>`,
  );
}
function report(r) {
  return `<p>${e(r.note || r.error || "")}</p>${r.pages ? `<div class="hint good block">已核验 ${r.pages} 页 · ${r.samples.length} 条详情 · 重复导入新增 ${r.duplicates} 条</div>` : ""}
 ${(r.samples || []).map((x) => `<div class="line"><div class="grow"><b>${e(x.title)}</b><small>${e(x.location)} · ${e(x.id)}</small></div>${link(x.url, "原文")}</div>`).join("")}
 ${r.diff ? `<details><summary>规则变更</summary><pre>${e(r.diff)}</pre></details>` : ""}`;
}
async function render() {
  const current = (page = Object.hasOwn(pages, location.hash.slice(1))
    ? location.hash.slice(1)
    : "home");
  state = await api("status");
  if (current === "home") rows = await api("jobs");
  if (current === "jobs")
    rows = await api("jobs?" + new URLSearchParams({ ...filters, offset }));
  if (current === "settings") rows = await api("messages");
  if (current !== page) return;
  $("#nav").innerHTML = Object.entries(pages)
    .map(
      ([key, [name]]) =>
        `<a class="${key === page ? "active" : ""}" href="#${key}">${icon(key)}${name}</a>`,
    )
    .join("");
  $("#title").textContent = pages[page][0];
  $("#subtitle").textContent = pages[page][1];
  $("#actions").innerHTML = {
    home: button("sync", "立即检查", "", "primary", "sync"),
    profiles:
      button("aiProfile", "简历 / 对话", "", "", "ai") +
      button("newProfile", "手动新建", "", "primary", "plus"),
    sources: button("add", "添加网站", "", "primary", "plus"),
    jobs: button("refresh", "刷新", "", "", "sync"),
    settings: badge("仅本机访问", "good"),
  }[page];
  $("#content").innerHTML = { home, profiles, sources, jobs, settings }[page]();
  if ($("#siteQ"))
    $("#siteQ").oninput = () =>
      ($("#siteList").innerHTML = siteCards(get("siteQ")));
}
async function act(a, id) {
  const s = state.sites.find((x) => x.id === Number(id)),
    p = state.profiles[id];
  let msg = "已保存";
  switch (a) {
    case "close":
      return closeModal();
    case "go":
      location.hash = id;
      return;
    case "refresh":
      return render();
    case "newProfile":
      return editor();
    case "aiProfile":
      return intake();
    case "edit":
      return editor(p.body, p.id);
    case "clone":
      return editor({ ...p.body, name: p.body.name + " · 副本" });
    case "ask": {
      if (
        !checked("consent") ||
        !checked("reviewed") ||
        !get("text") ||
        (state.remote && !checked("remoteOK"))
      )
        throw Error("请先完成脱敏复核和授权");
      const m = state.settings.model,
        area = $("#text");
      const result = await post("profiles/draft", {
        text: get("text"),
        reviewed: true,
        remote_confirmed: state.remote && checked("remoteOK"),
        target: m.base_url + " · " + m.name,
      });
      if (!area.isConnected) return;
      chat = [result.profile];
      $("#question").innerHTML =
        `<div class="hint good">${e(result.question || "已生成草稿，可以继续补充或核对画像。")}</div>${button("useDraft", "核对草稿", "", "link")}`;
      $("#reviewed").checked = false;
      if ($("#remoteOK")) $("#remoteOK").checked = false;
      if (result.question) area.value += "\n" + result.question + "\n";
      return;
    }
    case "useDraft":
      return editor(chat[0]);
    case "draft":
    case "save":
    case "saveActive": {
      const latest = Math.max(
        ...state.profiles
          .filter((x) => x.id === editing.id)
          .map((x) => x.version),
        0,
      );
      await post("profiles", {
        id: editing.id,
        version: latest || null,
        profile: readProfile(),
        draft: a === "draft",
        activate: a === "saveActive",
      });
      closeModal();
      location.hash = "profiles";
      break;
    }
    case "activate":
    case "disableProfile":
      await post(
        "profiles/activate",
        a === "activate" ? { id: p.id, version: p.version } : {},
      );
      msg = "已更新，下轮生效";
      break;
    case "erase":
      if (!confirm("删除该画像所有版本、分析和相关未发通知？此操作无法撤销。"))
        return;
      await api("profiles/" + p.id, "DELETE");
      break;
    case "sync":
      await post("check" + (id ? "?scope=" + id : ""));
      msg = "检查已启动";
      break;
    case "enable":
    case "block": {
      if (
        a === "block" &&
        !confirm(
          s.blocked
            ? "解除后将静默重建基线，跳过期间积压。"
            : `屏蔽 ${s.host} 的全部范围？正在执行的检查将取消，相关未发通知将移除。`,
        )
      )
        return;
      await api(
        "scopes/" + id,
        "PATCH",
        a === "block" ? { blocked: !s.blocked } : { enabled: !s.enabled },
      );
      msg =
        a === "enable" && !s.enabled
          ? "已启用，将按计划检查。也可点击立即检查。"
          : "来源状态已更新";
      break;
    }
    case "verify":
      await post("scopes/" + id + "/verify");
      msg = "已开始试运行，请查看最近任务";
      break;
    case "report":
      return modal(
        "任务结果",
        report(state.tasks.find((t) => t.id === id).result),
      );
    case "repair":
      return wizard(s);
    case "add":
      return wizard();
    case "build":
      await post("adapter-tasks", {
        scope: id ? Number(id) : null,
        url: id ? "" : get("url"),
        company: id ? "" : get("company"),
        focus: get("focus"),
      });
      closeModal();
      msg = "生成任务已启动";
      break;
    case "versions": {
      const list = await api("sites/" + s.site_key + "/versions");
      return modal(
        "版本历史",
        list
          .map(
            (v) =>
              `<div class="block"><div class="spread"><h3>v${v.version} · ${status(v.state)}</h3>${v.active ? badge("使用中", "good") : v.state === "verified" ? button("publish", "启用此版本", id + ":" + v.version, "primary") : ""}</div>${report(v.report)}<details><summary>字段映射</summary><pre>${e(JSON.stringify(v.rules, null, 2))}</pre></details></div><hr>`,
          )
          .join("") || "暂无版本",
      );
    }
    case "publish": {
      const [n, v] = id.split(":"),
        src = state.sites.find((x) => x.id == n);
      if (!confirm("确认启用已验证的版本？站点启停设置保持不变。")) return;
      await post("sites/" + src.site_key + "/versions/" + v + "/activate");
      closeModal();
      break;
    }
    case "detail":
      return jobDetail(await api("jobs/" + id));
    case "trial": {
      const selected = state.profiles[get("trialProfile")];
      $("#scorePanel").innerHTML = scorePanel(
        await post("jobs/" + jobFocus.id + "/preview-match", {
          id: selected.id,
          version: selected.version,
        }),
      );
      return;
    }
    case "filter":
      filters = {
        search: get("search"),
        site: get("site"),
        minimum: Number(get("minimum") || 0),
        blocked: checked("includeBlocked"),
      };
      offset = 0;
      return render();
    case "prev":
      offset -= 40;
      return render();
    case "next":
      offset += 40;
      return render();
    case "config": {
      const newSettings = { ...state.settings };
      for (const k in newSettings)
        if (k !== "model") newSettings[k] = Number(get(k));
      newSettings.model = {
        enabled: checked("modelOn"),
        base_url: get("base"),
        name: get("modelName"),
        timeout_seconds: Number(get("timeout")),
        remote_purposes: ["profile", "analysis", "adapter"].filter((k) =>
          checked("allow" + k),
        ),
      };
      await api("settings", "PUT", newSettings);
      break;
    }
    case "deepseek":
      $("#base").value = "https://api.deepseek.com";
      $("#modelName").value = "deepseek-flash";
      $("#modelOn").checked = true;
      for (const k of ["profile", "adapter", "analysis"])
        $("#allow" + k).checked = false;
      toast("已填入 DeepSeek 配置，请选择用途后保存");
      return;
    case "testAI":
      await post("model/test");
      toast("模型连接正常");
      return;
    case "addWechat":
      return editWechat();
    case "renameWechat":
      return editWechat(state.channel.accounts.find((x) => x.id === id));
    case "saveWechat": {
      const label = get("accountName");
      if (!label || label.length > 40) throw Error("请填写 1 到 40 个字的备注");
      if (id) {
        await api("wechat/accounts/" + id, "PATCH", { label });
        closeModal();
        break;
      }
      const created = await post("wechat/accounts", { label });
      closeModal();
      try {
        await post("wechat/accounts/" + created.id + "/bind");
        toast("正在申请二维码");
      } finally {
        await refreshChannel(true);
      }
      return;
    }
    case "bind":
      await post("wechat/accounts/" + id + "/bind");
      toast("正在申请二维码");
      return refreshChannel(true);
    case "cancelBind":
      await post("wechat/accounts/" + id + "/cancel");
      toast("已请求取消绑定");
      return refreshChannel(true);
    case "code":
      await post("wechat/accounts/" + id + "/verify", {
        code: get("code-" + id),
      });
      $("#code-" + id).value = "";
      toast("已提交验证码");
      return refreshChannel(true);
    case "confirm":
      if (
        !confirm(
          "确认当前绑定的微信为本人接收？请向 ClawBot 发一条消息并开启推送。",
        )
      )
        return;
      await post("wechat/accounts/" + id + "/confirm");
      return refreshChannel(true);
    case "testSend":
      toast(status((await post("wechat/accounts/" + id + "/test")).status));
      return refreshChannel(true);
    case "toggleWechat": {
      const account = state.channel.accounts.find((x) => x.id === id);
      if (
        account.enabled &&
        !confirm("关闭“" + account.label + "”的推送并取消其未发送的通知？")
      )
        return;
      await api("wechat/accounts/" + id, "PATCH", {
        enabled: !account.enabled,
      });
      msg = account.enabled ? "已关闭推送" : "已开启推送";
      break;
    }
    case "removeWechat":
      if (!confirm("移除本机保存的该账号凭证？历史投递记录将保留。")) return;
      await api("wechat/accounts/" + id, "DELETE");
      msg = "已移除微信账号";
      break;
    case "received":
    case "resend":
      if (
        a === "resend" &&
        !confirm("已在微信核实没有收到吗？重发可能产生重复消息。")
      )
        return;
      await post("messages/" + id + "/" + a);
      break;
    default:
      return;
  }
  toast(msg);
  await render();
}
document.addEventListener("click", async (ev) => {
  const b = ev.target.closest("[data-act]");
  if (!b) return;
  b.disabled = true;
  try {
    await act(b.dataset.act, b.dataset.id);
  } catch (err) {
    toast(err.message);
  } finally {
    b.disabled = false;
  }
});
window.addEventListener("hashchange", () => {
  closeModal();
  window.scrollTo(0, 0);
  render().catch((err) => toast(err.message));
});
render().catch((err) => toast(err.message));
setInterval(async () => {
  if (!state || $("#modal").open || document.hidden) return;
  try {
    if (page === "settings") {
      await refreshChannel();
    } else if ((page === "home" || page === "sources") && !getSearch())
      await render();
  } catch {
    toast("本机服务连接中断");
  }
}, 5000);
function getSearch() {
  return (
    $("#siteQ") && (document.activeElement === $("#siteQ") || get("siteQ"))
  );
}
