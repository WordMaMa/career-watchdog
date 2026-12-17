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
  profiles: ["我的画像", "多个方向可同时生效，每个方向独立评分"],
  sources: ["来源与岗位", "按来源同步和筛选岗位，展开查看各自的匹配结果"],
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
  running: "同步中",
  stopping: "正在终止",
  partial: "覆盖不完整",
  complete: "已完成",
  failed: "失败",
  verified: "验证通过",
  baseline: "首次清点",
  excluded: "已排除",
  queued: "已排队",
  skipped: "未启用微信推送",
  mixed: "各账号状态不同",
  cancelled: "已终止",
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
  timer,
  jobFocus,
  filters = { search: "", source: "", minimum: 0, profile: "", blocked: false };
const expanded = new Set(), offsets = new Map(), shownJobs = new Map();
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
  $("#modal").classList.remove("wide");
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
  if (response.status === 401) {
    location.reload();
    throw Error("请重新登录");
  }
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
  if (state.progress[s.id]) return badge(status(state.progress[s.id].status), "good");
  if (s.status === "partial") return badge("同步中断", "warn");
  if (s.status === "cancelled") return badge("已终止");
  return badge(s.enabled ? "定时开启" : "仅手动", s.enabled ? "good" : "");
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
  const active = state.profiles.filter((x) => x.active),
    on = state.sites.filter((s) => s.enabled && !s.blocked).length;
  const hero = active.length
    ? `<small>生效画像　/　${active.length} 个方向</small><h2>${e(active.map(x => x.body.name).join(" · "))}</h2><p>${e([...new Set(active.flatMap(x => [...x.body.roles, ...x.body.locations]))].join(" · ") || "新岗位将按各画像独立评分")}</p>${button("go", "查看岗位", "sources", "", "arrow")}`
    : `<small>求职工作区</small><h2>从一份求职画像开始</h2><p>导入脱敏简历，或聊聊你想找的工作。雷达会为新岗位打分。</p><div class="row">${button("newProfile", "创建求职画像", "", "", "plus")}</div>`;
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
       `<div class="line">${mark(s)}<div class="grow"><h3>${e(s.company)} <span class="muted">· ${e(s.label)}</span></h3><small>${e(s.host)}</small></div>${siteStatus(s)}${button("go", "管理", "sources", "link")}</div>`,
   )
   .join("")}</div></section>
 <section class="card"><div class="spread"><h2>最新岗位</h2>${button("go", "查看全部", "sources", "link")}</div>${rows.length ? jobLines(rows.slice(0, 4)) : empty("还没有收录岗位", "在「来源与岗位」启动同步，首次只建立清单。")}</section></div>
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
  return `<div class="stack"><div class="hint good">可同时启用多个画像。每轮先合并意向选取岗位，再分别评分，同一岗位按最佳匹配通知一次。启停从下一轮生效。</div><div class="cols equal">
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
function progressPanel(s) {
  const t = state.progress[s.id];
  const busy = t && t.status === "stopping";
  const text = t
    ? `${e(t.message)} · ${t.pages} 页 · 已看 ${t.scanned} 条摘要 · 已选 ${t.collected} / ${t.selected || t.limit} 岗`
    : s.status === "complete"
      ? `上次同步 ${dt(s.last_full)} · ${s.pages} 页 · 收录 ${s.collected} 岗${s.limited ? "（按上限选取）" : ""}`
      : e(s.paused_reason || s.error || "尚未同步");
  return `<div class="spread"><div class="row">${siteStatus(s)}<span class="muted">${text}</span></div>
    ${t ? `<button class="danger" data-act="stop" data-id="${s.id}" ${busy || t.saved ? "disabled" : ""}>${busy ? "正在终止" : "终止本轮"}</button>`
       : !s.blocked && s.version && !s.paused_reason ? button("sync", "启动同步", s.id, "primary", "sync") : ""}</div>
    ${t ? `<progress aria-label="同步进度" ${t.selected ? `value="${t.collected}"` : ""} max="${t.selected || t.limit}"></progress>` : ""}`;
}
function siteCards() {
  return state.sites.map((s) => `<section class="card source-card" id="source-${s.id}">
    <div class="spread">
      <div class="row">${mark(s)}<div class="grow"><h2>${e(s.company)} · ${e(s.label)}</h2><small>${e(s.host)}　${s.version ? "v" + s.version : "待验证"}</small></div></div>
      <div class="row"><label class="limit">每轮最多 <input type="number" id="limit-${s.id}" min="1" max="500" step="1" value="${s.job_limit}"> 岗</label>${button("limit","保存上限",s.id,"link")}</div>
    </div>
    <div class="run" id="run-${s.id}">${progressPanel(s)}</div>
    <div class="tools">${link(s.url, "官网列表")}
    ${!s.blocked && s.version ? button("enable", s.enabled ? "关闭定时" : "开启定时", s.id) + button("verify", "试运行", s.id) : ""}
    ${s.blocked ? "" : button("repair", "AI 修复", s.id, "", "ai")}${button("versions", "版本", s.id)}${button("block", s.blocked ? "解除屏蔽" : "屏蔽网站", s.id, "plain danger")}</div>
    <details class="job-list" data-scope="${s.id}" ${expanded.has(s.id) ? "open" : ""}>
      <summary><span id="count-${s.id}">岗位 · ${s.count}</span><small>按匹配分从高到低</small></summary>
      <div id="jobs-${s.id}"></div>
    </details></section>`).join("");
}
function sources() {
  return `<div class="stack">
    <section class="card stack">
      <div class="source-filters">
        <label>筛选来源<input id="siteQ" value="${e(filters.source)}" placeholder="公司、域名或范围"></label>
        <label>求职画像<select id="profileFilter"><option value="">全部岗位 · 生效画像最高分</option>
        ${state.profiles.filter(p => p.state === "confirmed").map(p => {
          const ref = p.id + ":" + p.version;
          return `<option value="${e(ref)}" ${filters.profile === ref ? "selected" : ""}>${e(p.body.name)} v${p.version}${p.active ? " · 生效" : ""}</option>`;
        }).join("")}</select></label>
        <label>岗位或城市<input id="search" value="${e(filters.search)}" placeholder="输入关键词"></label>
        <label>最低分<input type="number" id="minimum" min="0" max="100" value="${filters.minimum}"></label>
        ${button("filter","筛选","","primary")}
      </div>
      <div class="spread"><div class="row">${checkbox("includeBlocked", "查看已屏蔽的岗位", filters.blocked)}${button("resetFilters", "重置", "", "link")}</div>
      <small id="checkSummary"></small></div>
    </section>
    <p>全部启动会同步所有可用来源，含仅手动来源。首次同步不推送。按画像筛选时仅显示有匹配且未排除的岗位。</p>
    <div class="stack" id="siteList">${siteCards()}<div id="noSites" hidden>${empty("没有符合条件的来源","请调整公司名称或域名。","sources")}</div></div>
    <section class="card"><h2>最近任务</h2><div id="taskList">${tasks() || "<p>暂无任务</p>"}</div></section>
  </div>`;
}
function showSources() {
  let visible = 0;
  for (const s of state.sites) {
    const box = $("#source-" + s.id);
    box.hidden = !(s.company + s.host + s.label).toLowerCase().includes(filters.source.toLowerCase());
    if (!box.hidden) visible++;
    const details = box.querySelector("details");
    if (!box.hidden && details.open && !$("#jobs-" + s.id).hasChildNodes()) loadJobs(s.id);
  }
  $("#noSites").hidden = visible !== 0;
}
function checkSummary() {
  const count = Object.keys(state.progress).length;
  $("#checkSummary").textContent = `${state.sites.length} 个来源 · ${count} 个同步中 · ${state.profiles.filter(p=>p.active).length} 份生效画像`;
  $('[data-act="stop"][data-id=""]').disabled = !count;
}
async function loadJobs(id) {
  const area = $("#jobs-" + id);
  const s = state.sites.find(x => x.id === id);
  if (s.blocked && !filters.blocked) {
    area.innerHTML = "<p>如需查看历史岗位，请勾选「查看已屏蔽的岗位」。</p>";
    return;
  }
  const offset = offsets.get(id) || 0;
  const params = new URLSearchParams({search: filters.search, minimum: filters.minimum, offset, blocked: filters.blocked});
  if (filters.profile) {
    const [profile, version] = filters.profile.split(":");
    params.set("profile", profile);
    params.set("version", version);
  }
  const pending = document.createElement("p");
  pending.textContent = "正在计算匹配分…";
  area.replaceChildren(pending);
  try {
    const data = await api(`scopes/${id}/jobs?${params}`);
    if (!pending.isConnected) return;
    if (offset && offset >= data.total) {
      offsets.set(id, 0);
      return loadJobs(id);
    }
    $("#count-" + id).textContent = `岗位 · ${data.total} 条`;
    data.jobs.forEach(j => shownJobs.set(j.id,j));
    area.innerHTML = data.total
      ? jobLines(data.jobs) + (data.total > 20 ? `<div class="tools">${offset ? button("prev","上一页",id) : ""}第 ${offset / 20 + 1} / ${Math.ceil(data.total/20)} 页${offset + 20 < data.total ? button("next","下一页",id) : ""}</div>` : "")
      : empty("暂无符合条件的岗位", "可以调整筛选条件或同步此来源。");
  } catch (err) {
    if (pending.isConnected) pending.textContent = err.message;
  }
}
function setupSources() {
  if (filters.profile && !get("profileFilter")) filters.profile = "";
  $("#siteQ").oninput = () => {
    filters.source = get("siteQ");
    showSources();
  };
  for (const el of document.querySelectorAll(".job-list")) {
    const id = Number(el.dataset.scope);
    el.ontoggle = () => {
      if (!el.isConnected) return;
      if (!el.open) return void expanded.delete(id);
      expanded.add(id);
      if (!$("#jobs-" + id).hasChildNodes()) loadJobs(id);
    };
  }
  for (const selector of ["#profileFilter","#includeBlocked"])
    $(selector).onchange = () => applyFilters();
  for (const selector of ["#search","#minimum"])
    $(selector).onkeydown = ev => {
      if (ev.key === "Enter" && !ev.isComposing) applyFilters();
    };
  showSources();
  checkSummary();
}
function applyFilters(reset = false) {
  if (!reset && !$("#minimum").reportValidity()) return;
  if (reset) {
    $("#siteQ").value = $("#search").value = $("#profileFilter").value = "";
    $("#minimum").value = 0;
    $("#includeBlocked").checked = false;
  }
  filters = { source:get("siteQ"),search:get("search"),profile:get("profileFilter"),
    minimum:Number(get("minimum") || 0),blocked:checked("includeBlocked") };
  offsets.clear();
  shownJobs.clear();
  for (const s of state.sites) {
    const box = $("#source-" + s.id);
    $("#jobs-" + s.id).replaceChildren();
    $("#count-" + s.id).textContent = "岗位 · " + s.count;
    if (!box.hidden && (filters.profile || filters.search || filters.minimum)) {
      box.querySelector("details").open = true;
      expanded.add(s.id);
    }
  }
  showSources();
}
let progressRequest = 0;
async function refreshProgress() {
  const list = $("#siteList");
  const request = ++progressRequest;
  const update = await api("check/progress");
  if (!list?.isConnected || request !== progressRequest || page !== "sources") return;
  const prior = state.progress;
  const oldSites = state.sites;
  state.progress = update.progress;
  state.sites = update.sites;
  state.tasks = update.tasks;
  if (state.sites.some(s => !$("#source-" + s.id) || s.paused_reason !== oldSites.find(x=>x.id===s.id)?.paused_reason)) return render();
  for (const s of state.sites) {
    const old = oldSites.find(x => x.id === s.id);
    const current = state.progress[s.id];
    if (current || prior[s.id] || old.run_id !== s.run_id || old.status !== s.status) {
      $("#run-" + s.id).innerHTML = progressPanel(s);
      if (!current) {
        $("#count-" + s.id).textContent = "岗位 · " + s.count;
        $("#jobs-" + s.id).replaceChildren();
        if (expanded.has(s.id)) loadJobs(s.id);
      }
    }
  }
  $("#taskList").innerHTML = tasks() || "<p>暂无任务</p>";
  checkSummary();
}
function jobLines(list) {
  return list
    .map(
      (
        j,
      ) => `<div class="line"><div class="grow"><h3>${e(j.payload.title)}</h3><p>${e(j.payload.company)} · ${e(j.payload.locations.map((x) => x.raw).join(" / ") || "地点待核实")} · ${dt(j.first_seen)}</p>
 <small>${j.blocked ? "已屏蔽 · " : ""}${j.visible ? "" : "已不可见 · "}${status(j.notification || j.stage)}${j.result?.profile_id ? " · " + e(j.result.profile) : ""}</small></div>
 ${badge(j.result?.score == null ? "未评分" : j.result.score + " 分", j.result?.tier === "solo" ? "good" : "")}${button("detail", "详情", j.id, "link")}</div>`,
    )
    .join("");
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
 <div class="row"><select id="trialProfile" aria-label="试算画像">${state.profiles.map((x, i) => `<option value="${i}" ${j.result?.profile_id === x.id && j.result?.version === x.version ? "selected" : ""}>${e(x.body.name)} v${x.version}</option>`).join("")}</select>${state.profiles.length ? button("trial", "仅试算", "", "primary") : "请先添加画像"}</div>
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
  editing = { p: {...p}, id, history: [], busy: false };
  $("#modal").classList.add("wide");
  modal(
    id ? "编辑画像版本" : "新建画像",
    `<div class="row edit-tabs"><button data-act="tabManual" aria-pressed="true">手动填写</button><button data-act="tabAssistant" aria-pressed="false">${icon("ai")} AI 对话</button></div>
 <div class="profile-layout"><section class="manual stack">
 <div><h3>手动填写</h3><p>随时修改 AI 回填的内容。多个条件用逗号分隔。</p></div>
 ${field("name", "画像名称 *", p.name || "", "text", "例：广深后端开发")}
 <div class="fields">${Object.entries(lists)
   .map(([k, v]) => field(k, v, (p[k] || []).join("，")))
   .join("")}
 ${field("max_required_months", "可接受的最低经验门槛上限（月）", p.max_required_months, "number")}
 ${field("min_monthly_cny", "期望税前月薪下限（元）", p.min_monthly_cny, "number")}
 ${field("experience_months", "实际经验（月）", p.experience_months, "number")}</div>
 ${field("education", "教育经历", p.education)}
 <div id="evidence" class="hint good" ${p.evidence?.length ? "" : "hidden"}>${e(p.evidence?.join(" · "))}</div>
 <details><summary>权重、必选项和未知策略</summary>
 ${Object.entries(dims)
   .map(
     ([key, label], i) =>
       `<div class="line"><div class="grow">${label}</div><div style="width:90px">${fieldInput("w" + key, p.weights?.[key] ?? weights[i], label + "权重", "number")}</div>${checkbox("req" + key, "必选", p.required_dimensions?.includes(key))}</div>`,
   )
   .join("")}
 <div class="pad">${checkbox("strict", "必选信息未披露时直接排除", p.strict_unknown)}</div>
 <p class="pad">职位别名（JSON）</p><textarea id="aliases">${e(JSON.stringify(p.role_aliases || { 后端开发: ["后台开发"] }))}</textarea></details></section>${assistantPanel()}</div>
 <div class="footer">${button("draft", "保存草稿") + button("save", "保存") + button("saveActive", "保存并生效", "", "primary")}</div>`,
  );
  setupAssistant();
}
function readProfile(requireName = true) {
  const p = {
    ...editing.p,
    name: get("name"),
    education: get("education"),
    required_dimensions: [],
    weights: {},
    strict_unknown: checked("strict"),
  };
  if (!p.name && requireName) throw Error("请填写画像名称");
  if (!p.name) p.name = "求职意向";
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
function assistantPanel() {
  const m = state.settings.model;
  const enabled = m.enabled && (!state.remote || m.remote_purposes.includes("profile"));
  return `<section class="chat-panel">
    <div class="spread"><h3>${icon("ai")} AI 对话</h3>${badge(m.enabled ? m.name : "未启用", enabled ? "good" : "")}</div>
    <div class="hint warn"><b>请务必先脱敏</b><br>移除姓名、电话、邮箱、证件、住址、照片、二维码、链接和保密内容。文件在本机解析，请复核预览后发送。</div>
    <div class="messages" id="chatLog" role="log" aria-live="polite"><div class="bubble"><small>AI 助手</small>可以上传脱敏简历，或直接聊聊你想做的工作。每次回复都会同步更新表单。</div></div>
    ${enabled ? "" : `<p class="danger">请在「通知与设置」中${!m.enabled ? "启用并保存模型" : "授权远程模型用于画像助手"}。</p>`}
    <div class="compose">
      <div class="spread"><label class="fileLabel" for="file">${icon("plus")} 上传脱敏简历<input type="file" id="file" accept=".txt,.pdf,.docx,.doc,.png,.jpg,.jpeg,.webp"></label>
      <small>PDF、Word、图片、TXT · 10 MB</small></div>
      <textarea id="text" rows="4" maxlength="45000" placeholder="例如，想在深圳做后端开发…" aria-label="对话或脱敏简历预览"></textarea>
      <small id="chatStatus" role="status"></small>
      <small id="consentNote">发送即同意本次对话将脱敏文字、表单内容和近期对话发送至${state.remote ? "远程" : "本机"}模型 ${e(m.base_url)} · ${e(m.name || "未配置")}。关闭编辑器后结束授权。</small>
      <div class="spread"><small>Enter 发送 · Shift + Enter 换行</small><button data-act="ask" class="primary" ${enabled ? "" : "disabled"}>${state.remote ? "同意并发送" : "发送"}</button></div>
    </div></section>`;
}
function setEditorTab(assistant) {
  $(".profile-layout").classList.toggle("chat-tab", assistant);
  $('[data-act="tabManual"]').setAttribute("aria-pressed", String(!assistant));
  $('[data-act="tabAssistant"]').setAttribute("aria-pressed", String(assistant));
  $("#modal").scrollTop = 0;
}
function setupAssistant() {
  const area = $("#text"), file = $("#file"), send = $('[data-act="ask"]'), notice = $("#chatStatus");
  area.onkeydown = event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!editing.busy) send.click();
    }
  };
  file.onchange = async () => {
    const selected = file.files[0];
    if (!selected || editing.busy) return;
    file.value = "";
    if (selected.size > 10*1024*1024) return toast("请选择 10 MB 以内的文件");
    if (!confirm("请先移除简历中的姓名、联系方式、照片、证件号和保密信息。已脱敏并同意在本机解析这份文件？")) return;
    const session = editing;
    session.busy = true;
    const disabled = send.disabled;
    area.disabled = file.disabled = send.disabled = true;
    notice.textContent = "正在本机解析…";
    try {
      const res = await post("materials/preview?consent=true&ext=" + encodeURIComponent(selected.name.split(".").pop()), selected);
      if (editing !== session) return;
      area.value = [area.value, res.text].filter(Boolean).join("\n");
      area.classList.add("preview");
      notice.textContent = "请复核预览并删改敏感内容，点击发送后才会交给模型。";
    } catch (err) {
      notice.textContent = err.message;
    } finally {
      session.busy = false;
      area.disabled = file.disabled = false;
      send.disabled = disabled;
    }
  };
}
function bubble(role, text) {
  const log = $("#chatLog");
  const element = document.createElement("div");
  element.className = "bubble " + role;
  element.innerHTML = `<small>${role === "user" ? "我" : "AI 助手"}</small>${e(text)}`;
  log.append(element);
  log.scrollTop = log.scrollHeight;
  return element;
}
function fillProfile(changes, before) {
  const labels = {...lists, name:"画像名称",education:"教育经历",experience_months:"实际经验",
    max_required_months:"经验门槛",min_monthly_cny:"期望薪资"};
  const changed = [];
  for (const [key,value] of Object.entries(changes)) {
    if (key === "evidence") {
      editing.p.evidence = value;
      $("#evidence").textContent = value.join(" · ");
      $("#evidence").hidden = !value.length;
    } else if (Object.hasOwn(labels,key)) {
      const input = $("#" + key);
      if (input.value !== before[key]) continue;
      const next = Array.isArray(value) ? value.join("，") : String(value);
      if (next !== input.value) {
        input.value = next;
        changed.push(labels[key]);
        input.classList.add("filled");
        setTimeout(() => input.classList.remove("filled"), 2200);
      }
    }
  }
  return changed;
}
async function askAssistant() {
  const session = editing, area = $("#text"), notice = $("#chatStatus"), m = state.settings.model;
  if (session.busy) return;
  const text = get("text");
  if (!text || text.length > 45000) throw Error("请提供 1 到 45000 字的脱敏内容");
  const current = readProfile(false);
  const before = Object.fromEntries([...document.querySelectorAll(".manual input")].map(el => [el.id,el.value]));
  session.busy = true;
  area.value = "";
  area.classList.remove("preview");
  $("#file").disabled = true;
  const mine = bubble("user", text);
  notice.textContent = "正在整理画像…";
  try {
    const result = await post("profiles/draft", {
      text, current, history: session.history.slice(-12),
      reviewed:true,remote_confirmed:state.remote,
      target:m.base_url + " · " + m.name
    });
    if (editing !== session) return;
    const changed = fillProfile(result.profile,before);
    const reply = result.question || "已整理好，可以继续补充或保存。";
    session.history.push({role:"user",content:text.slice(0,2000)},{role:"assistant",content:reply});
    bubble("assistant",reply);
    notice.textContent = changed.length ? "已回填 · " + changed.join("、") : "已保留当前表单";
    $('[data-act="ask"]').textContent = "发送";
    if (state.remote) $("#consentNote").textContent = "本次对话已授权 · " + m.base_url + " · " + m.name;
  } catch (err) {
    if (editing !== session) return;
    mine.remove();
    area.value = [text,area.value].filter(Boolean).join("\n");
    notice.textContent = err.message;
  } finally {
    session.busy = false;
    if (editing === session) $("#file").disabled = false;
  }
}
function modelStatus(result) {
  if (!result) return `<p>${state.settings.model.enabled ? "尚未探测已保存的模型" : "模型未启用"}</p>`;
  return `<div class="hint ${result.ok ? "good" : "bad"}">${e(result.name)} · ${e(result.message)}<small>${dt(result.checked)} · ${result.elapsed_ms} ms</small></div>`;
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
 <div class="row">${button("config", "保存设置", "", "primary") + button("testAI", "探测已保存的模型")}</div><div id="modelState">${modelStatus(state.model_state)}</div></section>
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
let renderId = 0;
async function render() {
  if (location.hash === "#jobs") history.replaceState(null, "", "#sources");
  const current = (page = Object.hasOwn(pages, location.hash.slice(1))
    ? location.hash.slice(1)
    : "home");
  const seq = ++renderId;
  const updated = await api("status");
  const data = current === "home" ? await api("jobs?recent=true") :
    current === "settings" ? await api("messages") : [];
  if (seq !== renderId || current !== page) return;
  state = updated;
  rows = data;
  shownJobs.clear();
  $("#nav").innerHTML = Object.entries(pages)
    .map(
      ([key, [name]]) =>
        `<a class="${key === page ? "active" : ""}" href="#${key}">${icon(key)}${name}</a>`,
    )
    .join("");
  $("#title").textContent = pages[page][0];
  $("#subtitle").textContent = pages[page][1];
  $("#actions").innerHTML = {
    home: "",
    profiles: button("newProfile", "新建画像", "", "primary", "plus"),
    sources: button("add", "添加网站", "", "", "plus") + button("stop", "全部终止", "", "danger") + button("sync", "全部启动", "", "primary", "sync"),
    settings: badge("已登录", "good"),
  }[page];
  $("#content").innerHTML = { home, profiles, sources, settings }[page]();
  if (page === "sources") setupSources();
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
    case "tabManual":
    case "tabAssistant":
      return setEditorTab(a === "tabAssistant");
    case "edit":
      return editor(p.body, p.id);
    case "clone":
      return editor({ ...p.body, name: p.body.name + " · 副本" });
    case "ask":
      return askAssistant();
    case "draft":
    case "save":
    case "saveActive": {
      if (editing.busy) throw Error("请等待本轮处理完成再保存");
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
        { id: p.id, version: p.version, active: a === "activate" },
      );
      msg = "已更新，下轮生效";
      break;
    case "erase":
      if (!confirm("删除该画像所有版本、分析和相关未发通知？此操作无法撤销。"))
        return;
      await api("profiles/" + p.id, "DELETE");
      break;
    case "logout":
      await post("auth/logout");
      location.replace("/");
      return;
    case "sync":
    case "stop": {
      const result = await post((a==="sync" ? "check" : "check/stop") + (id ? "?scope=" + id : ""));
      toast(a==="sync" ? `已启动 ${result.tasks.length} 个来源` : `已请求终止 ${result.stopped} 个来源`);
      return refreshProgress();
    }
    case "limit": {
      const input = $("#limit-" + id);
      if (!input.reportValidity() || !input.value) throw Error("每轮上限为 1 到 500 个岗位");
      await api("scopes/" + id, "PATCH", {job_limit:Number(input.value)});
      toast("上限已保存，下轮生效");
      return;
    }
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
          ? "已开启定时同步。"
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
      return jobDetail(shownJobs.get(Number(id)) || rows.find(x => page === "home" && x.id === Number(id)) || await api("jobs/" + id));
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
    case "resetFilters":
      return applyFilters(a === "resetFilters");
    case "prev":
    case "next": {
      const scope = Number(id);
      offsets.set(scope, Math.max(0, (offsets.get(scope)||0)+(a==="next"?20:-20)));
      return loadJobs(scope);
    }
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
    case "testAI": {
      const panel = $("#modelState");
      const saved = state.settings.model;
      if (get("base") !== saved.base_url || get("modelName") !== saved.name ||
          checked("modelOn") !== saved.enabled || Number(get("timeout")) !== saved.timeout_seconds) {
        panel.textContent = "配置已改动，请先保存设置再探测。";
        return;
      }
      panel.textContent = "正在探测 " + (state.settings.model.name || "已保存的模型") + "…";
      try {
        const result = await post("model/test");
        if (panel.isConnected) panel.innerHTML = modelStatus(result);
      } catch (err) {
        panel.textContent = err.message;
      }
      return;
    }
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
    if (b.isConnected && b.dataset.act === "stop" && !b.dataset.id) checkSummary();
    else b.disabled = false;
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
    } else if (page === "home") await render();
  } catch {
    toast("本机服务连接中断");
  }
}, 5000);
setInterval(() => {
  if (page === "sources" && $("#siteList") && !document.hidden && !$("#modal").open)
    refreshProgress().catch(() => toast("进度更新失败，正在重试"));
}, 1800);
