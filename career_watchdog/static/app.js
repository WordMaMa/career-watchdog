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
  home: "概览",
  profiles: "我的画像",
  sources: "来源与岗位",
  settings: "通知与设置",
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
function companyLink(s) {
  return `<a class="company-link" href="${e(s.url)}" target="_blank" rel="noopener noreferrer" title="访问${e(s.company)}招聘页面">${e(s.company)}${icon("open")}</a>`;
}
function home() {
  const active = state.profiles.filter(p => p.active);
  const metrics = [
    ["生效画像", active.length, "profiles", "profiles"],
    ["已收录岗位", state.stats.jobs, "jobs", "sources"],
    ["近 24 小时新增", state.stats.recent, "sync", "sources"],
    ["待处理通知", state.stats.pending, "bell", "settings"],
  ];
  const heading = active.length ? active.map(p=>p.body.name).join(" · ") : "从一份求职画像开始";
  const info = active.length ? [...new Set(active.flatMap(p=>[...p.body.roles, ...p.body.locations]))].filter(term=>!active.some(p=>p.body.name===term)).join(" · ")
    : "上传简历，或聊聊你想找的工作。";
  return `<div class="dashboard">
    <div class="hero">${art}<div><h2>${e(heading)}</h2>${info ? `<p>${e(info)}</p>` : ""}
      ${active.length ? button("go","查看岗位","sources","","arrow") : button("newProfile","新建画像","","","plus")}</div></div>
    <div class="metrics">${metrics.map(([label,value,ic,dest])=>`<a class="metric" href="#${dest}"><i>${icon(ic)}</i><p>${label}</p><strong>${value}</strong></a>`).join("")}</div>
    <div class="cols overview-grid">
      <section class="card"><div class="spread"><h2>最新岗位</h2>${button("go","查看全部","sources","link","arrow")}</div>
        ${rows.length ? jobLines(rows) : empty("暂未收录岗位","在来源与岗位中启动同步")}</section>
      <section class="card"><div class="spread"><h2>招聘来源</h2>${button("go","管理","sources","link","arrow")}</div>
        <div class="pad">${state.sites.slice(0,5).map(s=>`<div class="line">${mark(s)}<div class="grow"><h3>${companyLink(s)}</h3><small>${e(s.label)} · ${s.count} 岗</small></div>${siteStatus(s)}</div>`).join("")}</div>
      </section>
    </div>
    ${state.tasks.length ? `<section class="card"><h2>最近任务</h2>${tasks()}</section>` : ""}
  </div>`;
}
function profiles() {
  if (!state.profiles.length)
    return `<section class="card profile-empty">${empty("还没有画像","新建画像，填写意向或上传简历。","profiles")}</section>`;
  return `<div class="profile-grid">${state.profiles.map((p,i) => {
    const tags = [...new Set([...p.body.roles,...p.body.locations,...p.body.skill_targets])];
    return `<section class="card profile-card">
      <div class="spread"><h2>${e(p.body.name)}</h2>
        ${p.state==="draft" ? badge("草稿") : `<button class="push-toggle" data-act="${p.active?"disableProfile":"activate"}" data-id="${i}" role="switch" aria-checked="${Boolean(p.active)}">${p.active?"生效中":"已停用"}<i></i></button>`}
      </div>
      <div class="tags block">${tags.slice(0,6).map(x=>badge(x)).join("")}${tags.length>6 ? badge("+"+(tags.length-6)) : ""}</div>
      <div class="spread"><small>${dt(p.created)}</small><div class="row">${button("edit","编辑",i,"link")}${button("clone","复制",i,"link")}${button("erase","删除",i,"plain danger")}</div></div>
    </section>`;
  }).join("")}</div>`;
}
function progressPanel(s) {
  const t = state.progress[s.id];
  if (t) return `<small>${e(t.message)} · ${t.pages} 页 · ${t.collected} / ${t.selected || t.limit} 岗</small>
    <progress aria-label="同步进度" ${t.selected ? `value="${t.collected}"` : ""} max="${t.selected || t.limit}"></progress>`;
  if (s.blocked || !s.version) return siteStatus(s);
  if (s.paused_reason || s.error) return `<small>${e(s.paused_reason || s.error)}</small>`;
  return `<small>${s.last_full ? `${dt(s.last_full)} 同步 · ${s.collected} 岗` : "尚未同步"}</small>`;
}
function syncControl(s) {
  const t = state.progress[s.id];
  if (t) return `<button class="danger" data-act="stop" data-id="${s.id}" ${t.status==="stopping" || t.saved ? "disabled" : ""}>${t.status==="stopping" ? "终止中" : "终止"}</button>`;
  return !s.blocked && s.version && !s.paused_reason ? button("sync", "同步", s.id, "primary", "sync") : "";
}
function siteCards() {
  return state.sites.map((s) => `<section class="card source-card" id="source-${s.id}">
    <div class="source-head">
      <div class="row source-info">${mark(s)}
        <div class="grow"><h2>${companyLink(s)} <span class="muted">${e(s.label)}</span></h2>
          <div class="run" id="run-${s.id}">${progressPanel(s)}</div>
        </div>
      </div>
      <div class="source-controls">
        <label class="limit">每轮 <input type="number" id="limit-${s.id}" data-limit="${s.id}" min="1" max="500" step="1" required value="${s.job_limit}" aria-label="${e(s.company)}每轮岗位上限"> 岗</label>
        ${!s.blocked && s.version ? `<button type="button" class="push-toggle" data-act="enable" data-id="${s.id}" role="switch" aria-label="${e(s.company)}定时同步" aria-checked="${Boolean(s.enabled)}">定时<i></i></button>` : ""}
        <div id="sync-${s.id}">${syncControl(s)}</div>
        <details class="source-more">
          <summary title="更多操作" aria-label="${e(s.company)}更多操作">•••</summary>
          <div class="menu">
            ${!s.blocked && s.version ? button("verify","试运行",s.id) : ""}
            ${s.blocked ? "" : button("repair", "AI 修复", s.id)}
            ${button("versions", "版本管理", s.id)}
            ${button("block", s.blocked ? "解除屏蔽" : "屏蔽网站", s.id, "danger")}
          </div>
        </details>
      </div>
    </div>
    <details class="job-list" data-scope="${s.id}" ${expanded.has(s.id) ? "open" : ""}>
      <summary><span id="count-${s.id}">岗位 · ${s.count}</span></summary>
      <div id="jobs-${s.id}"></div>
    </details></section>`).join("");
}
const limitWrites = new Map();
function bindLimit(input) {
  const id = Number(input.dataset.limit);
  let saved = input.value;
  input.oninput = () => {
    const value = input.value;
    if (!input.validity.valid || !value) return;
    input.classList.add("saving");
    const earlier = limitWrites.get(id) || Promise.resolve();
    const pending = earlier.then(async () => {
      if (limitWrites.get(id) !== pending) return;
      try {
        await api("scopes/" + id,"PATCH",{job_limit:Number(value)});
        saved = value;
      } catch (err) {
        if (limitWrites.get(id) === pending) {
          input.value = saved;
          toast("上限未保存，" + err.message);
          return false;
        }
      }
      return true;
    }).finally(() => {
      if (limitWrites.get(id) === pending) {
        limitWrites.delete(id);
        input.classList.remove("saving");
      }
    });
    limitWrites.set(id,pending);
  };
  input.onblur = () => {
    if (!input.validity.valid) {
      input.value = saved;
      const pending = limitWrites.get(id);
      if (pending) pending.then(() => {
        if (document.activeElement !== input && !limitWrites.has(id)) input.value=saved;
      });
      toast("每轮上限为 1 到 500 的整数");
    }
  };
  input.onkeydown = ev => { if (ev.key==="Enter") input.blur(); };
}
document.addEventListener("click",ev => {
  for (const menu of document.querySelectorAll(".source-more[open]")) {
    if (!menu.contains(ev.target) || ev.target.closest("button")) menu.open=false;
  }
});
document.addEventListener("keydown",ev => {
  if (ev.key==="Escape") document.querySelectorAll(".source-more[open]").forEach(menu=>menu.open=false);
});
function sources() {
  return `<div class="stack">
    <section class="card stack">
      <div class="source-filters">
        <label>筛选来源<input id="siteQ" value="${e(filters.source)}" placeholder="公司、域名或范围"></label>
        <label>求职画像<select id="profileFilter"><option value="">全部岗位 · 生效画像最高分</option>
        ${state.profiles.filter(p => p.state === "confirmed").map(p => {
          const ref = p.id + ":" + p.version;
          return `<option value="${e(ref)}" ${filters.profile === ref ? "selected" : ""}>${e(p.body.name)}${p.active ? " · 生效" : ""}</option>`;
        }).join("")}</select></label>
        <label>岗位或城市<input id="search" value="${e(filters.search)}" placeholder="输入关键词"></label>
        <label>最低分<input type="number" id="minimum" min="0" max="100" value="${filters.minimum}"></label>
        <div class="row filter-actions">${button("filter","筛选","","primary")}${button("resetFilters", "重置", "", "link")}</div>
      </div>
      ${state.sites.some(s=>s.blocked) ? checkbox("includeBlocked", "显示已屏蔽岗位", filters.blocked) : '<input id="includeBlocked" type="checkbox" hidden>'}
    </section>
    <div class="stack" id="siteList">${siteCards()}<div id="noSites" hidden>${empty("没有符合条件的来源","请调整公司名称或域名。","sources")}</div></div>
    <details class="recent-tasks" ${state.tasks.length ? "" : "hidden"}><summary>最近任务</summary><div id="taskList">${tasks()}</div></details>
  </div>`;
}
function showSources() {
  let visible = 0;
  for (const s of state.sites) {
    const box = $("#source-" + s.id);
    box.hidden = !(s.company + s.host + s.label).toLowerCase().includes(filters.source.toLowerCase());
    if (!box.hidden) visible++;
    const details = box.querySelector(".job-list");
    if (!box.hidden && details.open && !$("#jobs-" + s.id).hasChildNodes()) loadJobs(s.id);
  }
  $("#noSites").hidden = visible !== 0;
}
function checkSummary() {
  const count = Object.keys(state.progress).length;
  $("#checkSummary").textContent = count ? `${count} 个来源同步中` : "";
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
  document.querySelectorAll("[data-limit]").forEach(bindLimit);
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
      box.querySelector(".job-list").open = true;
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
      $("#sync-" + s.id).innerHTML = syncControl(s);
      if (!current) {
        $("#count-" + s.id).textContent = "岗位 · " + s.count;
        $("#jobs-" + s.id).replaceChildren();
        if (expanded.has(s.id)) loadJobs(s.id);
      }
    }
  }
  $("#taskList").innerHTML = tasks();
  $(".recent-tasks").hidden = !state.tasks.length;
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
  return `<div class="spread"><h3>${e(result.profile)} </h3><b class="score">${result.score ?? "未评分"} · ${status(result.tier)}</b></div>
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
 <div class="row"><select id="trialProfile" aria-label="试算画像">${state.profiles.map((x, i) => `<option value="${i}" ${j.result?.profile_id === x.id && j.result?.version === x.version ? "selected" : ""}>${e(x.body.name)}</option>`).join("")}</select>${state.profiles.length ? button("trial", "仅试算", "", "primary") : "请先添加画像"}</div>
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
  organizations: "意向组织",
  industries: "行业",
  skill_targets: "目标技能",
  exclude_keywords: "排除词",
  skills: "已有技能",
  projects: "项目经历",
};
const weights = [30, 20, 20, 10, 10, 10, 10];
function aliasRow(role = "", aliases = []) {
  return `<div class="alias-row">
    <input class="role" aria-label="目标职位" placeholder="目标职位" value="${e(role)}">
    <span aria-hidden="true">→</span>
    <input class="terms" aria-label="职位别名" placeholder="别名用逗号分隔" value="${e(aliases.join("，"))}">
    <button class="plain danger" data-act="removeAlias" aria-label="移除别名组">×</button>
  </div>`;
}
function readAliases() {
  const result = Object.create(null);
  for (const row of document.querySelectorAll(".alias-row")) {
    const name = row.querySelector(".role").value.trim();
    const terms = row.querySelector(".terms").value.split(/[,，、]/).map(s=>s.trim()).filter(Boolean);
    if (!name && !terms.length) continue;
    if (!name || !terms.length) throw Error("请填写职位和对应别名");
    result[name] = [...new Set([...(result[name] || []),...terms])];
  }
  return result;
}
function editor(p = {}, id = null) {
  editing = { p: {...p}, id, history: [], busy: false };
  $("#modal").classList.add("wide");
  modal(
    id ? "编辑画像" : "新建画像",
    `<div class="row edit-tabs"><button data-act="tabManual" aria-pressed="true">手动填写</button><button data-act="tabAssistant" aria-pressed="false">${icon("ai")} AI 对话</button></div>
 <div class="profile-layout"><section class="manual stack">
 <h3>手动填写</h3>
 ${field("name", "画像名称 *", p.name || "", "text", "例：广深后端开发")}
 <div class="fields">${Object.entries(lists)
   .filter(([key])=>!["skills","projects"].includes(key))
   .map(([k, v]) => field(k, v, (p[k] || []).join("，"), "text", k==="roles" ? "多个职位用逗号分隔" : ""))
   .join("")}
 ${field("max_required_months", "经验要求上限（月）", p.max_required_months, "number")}
 ${field("min_monthly_cny", "最低月薪（税前 / 元）", p.min_monthly_cny, "number")}
 </div>
 <details class="experience"><summary>个人经历</summary><div class="fields">
   ${field("experience_months", "实际经验（月）", p.experience_months, "number")}
   ${field("education", "教育经历", p.education)}
   ${field("skills",lists.skills,(p.skills || []).join("，"))}
   ${field("projects",lists.projects,(p.projects || []).join("，"))}
 </div><div id="evidence" class="hint good" ${p.evidence?.length ? "" : "hidden"}>${e(p.evidence?.join(" · "))}</div></details>
 <details class="alias-editor"><summary>职位别名</summary>
   <div id="aliasList">${Object.entries(p.role_aliases ?? { 后端开发: ["后台开发"] }).map(([role,terms])=>aliasRow(role,terms)).join("")}</div>
   ${button("addAlias","添加别名组","","link","plus")}</details>
 <details><summary>评分设置</summary>
 ${Object.entries(dims)
   .map(
     ([key, label], i) =>
       `<div class="line"><div class="grow">${label}</div><div style="width:90px">${fieldInput("w" + key, p.weights?.[key] ?? weights[i], label + "权重", "number")}</div>${checkbox("req" + key, "必选", p.required_dimensions?.includes(key))}</div>`,
   )
   .join("")}
 <div class="pad">${checkbox("strict", "必选信息未披露时直接排除", p.strict_unknown)}</div>
</details></section>${assistantPanel()}</div>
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
  p.role_aliases = readAliases();
  return p;
}
function assistantPanel() {
  const models = modelNames("profile");
  const allowed = state.profile_access.allowed;
  const destinations = models.map(m=>`<small>${e(m.name)} · ${e(m.base_url)}</small>`).join("");
  return `<section class="chat-panel">
    <div class="spread"><h3>${icon("ai")} AI 对话</h3>
      ${models.length ? `<details class="destinations"><summary>${e(models[0].name)}${models.length>1 ? " 等 "+models.length+" 个模型" : ""}</summary>${destinations}</details>` : ""}
    </div>
    <div class="chat-empty">${icon("ai")}<span>${models.length ? "你想找什么工作？" : "尚未配置画像助手"}</span></div>
    <div class="messages" id="chatLog" role="log" aria-live="polite"></div>
    <div class="compose">
      <textarea id="text" rows="4" maxlength="45000" placeholder="输入消息…" aria-label="对话或简历预览"></textarea>
      <small id="chatStatus" role="status"></small>
      <div class="privacy">${checkbox("consent",models.length ? "我已脱敏，同意将资料和对话发送给上述模型" : "我已脱敏，同意在本机解析简历",allowed)}</div>
      <div class="spread"><label class="fileLabel" for="file">${icon("plus")} 上传简历<input type="file" id="file" accept=".md,.markdown,.txt,.pdf,.docx,.doc,.png,.jpg,.jpeg,.webp" ${allowed ? "" : "disabled"}></label>
      <button data-act="ask" class="primary" ${allowed && models.length ? "" : "disabled"}>发送</button></div>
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
  const consent = $("#consent");
  const session = editing;
  function controls() {
    file.disabled = !consent.checked || consent.disabled;
    send.disabled = file.disabled || !modelNames("profile").length;
  }
  consent.onchange = async () => {
    consent.disabled = true;
    controls();
    try {
      const updated = await api("profiles/consent","PUT",{target:state.profile_access.target,allowed:consent.checked});
      if (editing === session) state.profile_access = updated;
    } catch (err) {
      consent.checked = state.profile_access.allowed;
      notice.textContent = err.message;
    } finally {
      consent.disabled = false;
      controls();
    }
  };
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
    if (selected.size > 10*1024*1024) return toast("文件过大，请精简后上传");
    if (!consent.checked || consent.disabled) return;
    consent.disabled = true;
    session.busy = true;
    area.disabled = file.disabled = send.disabled = true;
    notice.textContent = "正在本机解析…";
    try {
      const res = await post("materials/preview?target=" + state.profile_access.target + "&ext=" + encodeURIComponent(selected.name.split(".").pop()), selected);
      if (editing !== session) return;
      area.value = [area.value, res.text].filter(Boolean).join("\n");
      area.classList.add("preview");
      notice.textContent = "已在本机解析，请核对后发送。";
    } catch (err) {
      notice.textContent = err.message;
    } finally {
      session.busy = false;
      area.disabled = consent.disabled = false;
      controls();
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
        if (input.closest(".experience")) $(".experience").open = true;
        input.classList.add("filled");
        setTimeout(() => input.classList.remove("filled"), 2200);
      }
    }
  }
  return changed;
}
async function askAssistant() {
  const session = editing, area = $("#text"), notice = $("#chatStatus");
  if (session.busy || !state.profile_access.allowed) return;
  const text = get("text");
  if (!text || text.length > 45000) throw Error("请提供 1 到 45000 字的脱敏内容");
  const current = readProfile(false);
  const before = Object.fromEntries([...document.querySelectorAll(".manual input")].map(el => [el.id,el.value]));
  session.busy = true;
  area.value = "";
  area.classList.remove("preview");
  $("#consent").disabled = $("#file").disabled = true;
  const mine = bubble("user", text);
  notice.textContent = "正在整理画像…";
  try {
    const result = await post("profiles/draft", {
      text, current, history: session.history.slice(-12),
      target:state.profile_access.target
    });
    if (editing !== session) return;
    const changed = fillProfile(result.profile,before);
    const reply = result.question || "已整理好，可以继续补充或保存。";
    session.history.push({role:"user",content:text.slice(0,2000)},{role:"assistant",content:reply});
    bubble("assistant",reply);
    notice.textContent = changed.length ? "已回填 · " + changed.join("、") : "已保留当前表单";
  } catch (err) {
    if (editing !== session) return;
    mine.remove();
    area.value = [text,area.value].filter(Boolean).join("\n");
    notice.textContent = err.message;
  } finally {
    session.busy = false;
    if (editing === session) $("#consent").disabled = $("#file").disabled = false;
  }
}
function settings() {
  const s = state.settings;
  const opts = {
    interval_minutes: "检查间隔（分钟）",
    site_budget_minutes: "单站预算（分钟）",
    solo_min_score: "单发门槛",
    digest_min_score: "汇总最低分",
    digest_max_jobs: "每条汇总最多岗位",
    text_budget_chars: "单条消息字符预算",
  };
  return `<div class="cols equal settings-grid"><div class="stack"><section class="card" id="models">${modelPanel()}</section>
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
 <small>来源助手 · ${e(modelNames("adapter").map(m=>m.name).join(" → ") || "未启用")}</small></div>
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
      ([key, name]) =>
        `<a class="${key === page ? "active" : ""}" href="#${key}">${icon(key)}${name}</a>`,
    )
    .join("");
  $("#title").textContent = pages[page];
  $("#actions").innerHTML = {
    home: state.sites.some(s => s.enabled && !s.blocked) ? `<small>下次同步 ${dt(state.next_run)}</small>` : "",
    profiles: button("newProfile", "新建画像", "", "primary", "plus"),
    sources: '<small id="checkSummary"></small>' + button("add", "添加网站", "", "", "plus") + button("stop", "全部终止", "", "danger") + button("sync", "全部启动", "", "primary", "sync"),
    settings: "",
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
    case "addAlias":
      $("#aliasList").insertAdjacentHTML("beforeend",aliasRow());
      $("#aliasList .alias-row:last-child .role").focus();
      return;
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
      if (a === "sync") {
        const pending = id ? [limitWrites.get(Number(id))] : [...limitWrites.values()];
        if ((await Promise.all(pending)).includes(false)) return;
      }
      const result = await post((a==="sync" ? "check" : "check/stop") + (id ? "?scope=" + id : ""));
      toast(a==="sync" ? `已启动 ${result.tasks.length} 个来源` : `已请求终止 ${result.stopped} 个来源`);
      return refreshProgress();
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
      if ((await Promise.all(limitWrites.values())).includes(false)) return;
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
      $(".recent-tasks").open = true;
      toast("已开始试运行");
      return refreshProgress();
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
              `<div class="block"><div class="spread"><h3>${dt(v.created)} · ${status(v.state)}</h3>${v.active ? badge("使用中", "good") : v.state === "verified" ? button("publish", "启用此版本", id + ":" + v.version, "primary") : ""}</div>${report(v.report)}<details><summary>字段映射</summary><pre>${e(JSON.stringify(v.rules, null, 2))}</pre></details></div><hr>`,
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
        if (k !== "models") newSettings[k] = Number(get(k));
      await api("settings", "PUT", newSettings);
      break;
    }
    case "newModel":
    case "editModel":
    case "saveModel":
    case "removeModel":
    case "toggleModel":
    case "modelUp":
    case "modelDown":
    case "reloadModels":
    case "testAI":
      return modelAction(a,id);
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
  if (b.dataset.act === "removeAlias") return b.closest(".alias-row").remove();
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
