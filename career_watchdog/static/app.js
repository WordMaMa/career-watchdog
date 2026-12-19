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
  trash:"M3 6h18M9 6V3h6v3m4 0-1 15H6L5 6m5 4v7m4-7v7",
  chevron:"M9 5l7 7-7 7",
  search:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM15 15l6 6",
  more:"M5 12h.1M12 12h.1M19 12h.1",
  wechat:"M21 11.5c0 4.4-4.1 8-9 8a11 11 0 0 1-3.5-.6L4 21l1-4.4A7.5 7.5 0 0 1 3 11.5c0-4.4 4-8 9-8s9 3.6 9 8ZM8 10.5h.1m3.9 0h.1m3.9 0h.1",
  clock:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9-5v5l4 2",
  check:"M4 13l5 5L20 6",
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
  down: "M6 9l6 6 6-6",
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
  running: "采集中",
  stopping: "正在终止",
  partial: "覆盖不完整",
  complete: "已完成",
  failed: "失败",
  verified: "验证通过",
  baseline: "首次清点",
  queued: "已排队",
  skipped: "未启用微信推送",
  mixed: "各账号状态不同",
  cancelled: "已终止",
  suppressed: "已取消",
  ready: "待排版",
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
const iconButton=(act,id,label,ic)=>`<button class="icon-button" data-act="${act}" data-id="${e(id)}" title="${e(label)}" aria-label="${e(label)}">${icon(ic)}</button>`;
const switchButton=(act,id,on,label="",owner="",disabled=false)=>`<button type="button" class="push-toggle" data-act="${act}" data-id="${e(id)}" role="switch" aria-checked="${Boolean(on)}" aria-label="${e(owner)} ${e(label)}" ${disabled?"disabled":""}>${e(label)}<i></i></button>`;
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
  filters = { search: "", source: "", profile: "", blocked: false };
const expanded = new Set(), offsets = new Map(), pageSizes = new Map();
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
  cancelFlow();
  $("#modal").close();
  $("#form").replaceChildren();
  editing = null;
}
$("#modal").addEventListener("cancel", (event) => {
  event.preventDefault();
  closeModal();
});
async function api(path, method = "GET", body) {
  const options = {
    method,
    cache:"no-store",
    headers: { "X-Career-Watchdog-Token": state?.token || "" },
  };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch("/api/" + path, options);
  if (response.status === 401) {
    location.reload();
    throw Error("请重新登录");
  }
  const data = await response.json().catch(() => ({ detail: "本机服务异常" }));
  if (!response.ok) throw Object.assign(Error(data.detail || "操作失败"),{status:response.status});
  return data;
}
const post = (path, body) => api(path, "POST", body);
function siteStatus(s) {
  if (s.blocked) return badge("已屏蔽", "bad");
  if (!s.version) return badge("待验证", "warn");
  if (s.paused_reason) return badge("已暂停", "warn");
  if (state.progress[s.id]) return badge(status(state.progress[s.id].status), "good");
  if (s.status === "partial") return badge("采集中断", "warn");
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
function companyLink(s) {
  return `<a class="company-link" href="${e(s.url)}" target="_blank" rel="noopener noreferrer" title="访问${e(s.company)}招聘页面">${e(s.company)}${icon("open")}</a>`;
}
function home(){
  const metrics=[
    ["近 24 小时新增",state.stats.recent,"sync","sources"],
    ["已收录岗位",state.stats.jobs,"jobs","sources"],
    ["生效画像",state.profiles.filter(p=>p.active).length,"profiles","profiles"],
    ["待处理通知",state.stats.pending,"bell","settings"],
  ];
  return `<div class="dashboard stack">
    <section class="metrics card">${metrics.map(([label,value,ic,href])=>`<a class="metric" href="#${href}">
      <span>${icon(ic)}${label}</span><strong>${value}</strong>
    </a>`).join("")}</section>
    <div class="cols">
      <section class="card">
        <div class="spread"><h2>最新岗位</h2><a href="#sources">全部岗位${icon("chevron")}</a></div>
        ${rows.length ? jobLines(rows) : empty("暂无岗位","采集招聘来源后，新岗位会出现在这里。","jobs")}
      </section>
      <section class="card">
        <div class="spread"><h2>招聘来源</h2><a href="#sources">管理${icon("chevron")}</a></div>
        ${state.sites.slice(0,6).map(s=>`<div class="line">
          <div class="grow"><h3>${companyLink(s)}</h3><small>${e(s.label)} · ${syncTime(s.last_full)}</small></div>${siteStatus(s)}
        </div>`).join("")}
      </section>
    </div>
    ${state.tasks.length?`<section class="card"><h2>最近任务</h2>${tasks()}</section>`:""}
  </div>`;
}

function settings(){
  const opts={
    interval_minutes:"采集间隔（分钟）",
    site_budget_minutes:"单站预算（分钟）",
    digest_max_jobs:"每条汇总岗位数",
    text_budget_chars:"每条通知字符数",
  };
  return `<div class="settings-grid cols">
    <div class="stack">
      <section class="card" id="models">${modelPanel()}</section>
      <section class="card stack">
        <div class="spread"><h2>采集与推送</h2>${button("config","保存","","secondary")}</div>
        <div class="fields">${Object.entries(opts).map(([k,v])=>field(k,v,state.settings[k],"number")).join("")}</div>
      </section>
    </div>
    <div class="stack">
      <section class="card">
        <div class="spread"><h2>微信 ClawBot</h2>${button("addWechat","添加微信","","primary","plus")}</div>
        <div id="channel">${channel()}</div>
      </section>
      <section class="card">
        <div class="spread"><h2>通知记录</h2>${iconButton("refresh","","刷新","sync")}</div>
        ${rows.map(m=>`<details class="history"><summary>${e(m.account_label)} · ${dt(m.created)} · ${status(m.status)}</summary>
          <pre>${e(m.body||"内容已清除")}</pre>${["unknown","review"].includes(m.status)&&m.body ?
            button("received","确认已收到",m.id)+(m.enabled?button("resend","手动重发",m.id,"danger"):""):""}</details>`).join("") || empty("暂无通知","","bell")}
      </section>
    </div>
  </div>`;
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
  $("#nav").innerHTML = Object.entries(pages)
    .map(
      ([key, name]) =>
        `<a class="${key === page ? "active" : ""}" href="#${key}">${icon(key)}${name}</a>`,
    )
    .join("");
  $("#title").textContent = pages[page];
  document.title = pages[page]+" · 求职雷达";
  document.body.dataset.page=page;
  $("#nav .active")?.setAttribute("aria-current","page");
  $("#actions").innerHTML = {
    home: state.sites.some(s => s.enabled && !s.blocked) ? `<small>下次采集 ${dt(state.next_run)}</small>` : "",
    profiles: button("newProfile", "新建画像", "", "primary", "plus"),
    sources: '<small id="checkSummary"></small>' + button("add", "添加来源", "", "link", "plus") + button("stop", "全部终止", "", "danger") + button("sync", "全部启动采集", "", "primary", "sync"),
    settings: "",
  }[page];
  $("#content").innerHTML = { home, profiles, sources, settings }[page]();
  if (page === "sources") setupSources();
  if (page === "profiles") setupProfiles();
  if(page!=="sources") selections.clear();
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
    case "recipients":
      return editRecipients(p);
    case "save":
      return saveProfile();
    case "expand":
      toggleList(s.id,!expanded.has(s.id));
      return showSources();
    case "deleteJobs":
      return modal("删除所选岗位？",`<p>将从${e(s.company)}移除所选的 ${selection(s.id).size} 个岗位。后续采集将跳过这些岗位。</p>
        <div class="footer">${button("close","取消")}${button("confirmDelete","删除",s.id,"primary")}</div>`);
    case "confirmDelete":
      return removeSelection(s.id);
    case "pushSelected":
      return pushProfiles();
    case "confirmPush": {
      const period=document.querySelector('[name="pushPeriod"]:checked')?.value;
      if (!period) throw Error("请选择发布时间范围");
      const result=await post("profiles/push",{ids:pushSelection,period});
      closeModal();
      const skipped=result.skipped?.length?`；${result.skipped.join("、")}未生效或无可用微信`:"";
      toast(`已推送 ${result.messages} 条消息到 ${result.accounts} 个微信${skipped}`);
      return;
    }
    case "activateSelected":
    case "pauseSelected":
    case "activate":
    case "disableProfile": {
      const ids = a.endsWith("Selected") ?
        Array.from(document.querySelectorAll('[name="selectedProfile"]:checked'), el=>el.value) : [p.id];
      if (!ids.length) throw Error("请先选择画像");
      await post("profiles/activate", {ids,active:a==="activate" || a==="activateSelected"});
      msg = "已更新画像状态";
      break;
    }
    case "erase":
      if (!confirm("删除该画像并解除微信绑定？未发通知将取消。")) return;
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
      toast(a==="sync" ? `已启动 ${result.tasks.length} 个来源的采集` : `已请求终止 ${result.stopped} 个来源的采集`);
      return refreshProgress();
    }
    case "enable":
    case "block": {
      if (
        a === "block" &&
        !confirm(
          s.blocked
            ? "解除后将静默重建基线，跳过期间积压。"
            : `屏蔽 ${s.host} 的全部范围？正在执行的采集将取消，相关未发通知将移除。`,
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
          ? "已开启定时采集。"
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
    case "filter":
    case "resetFilters":
      return applyFilters(a === "resetFilters");
    case "prev":
    case "next": {
      const scope = Number(id);
      offsets.set(scope, Math.max(0, (offsets.get(scope)||0)+(a==="next"?1:-1)*(pageSizes.get(scope)||20)));
      return loadJobs(scope,true);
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
      return showBinding(await post("wechat/accounts",{label}));
    }
    case "bind":
      return showBinding(await post("wechat/accounts/"+id+"/bind"));
    case "cancelBind":
      await post("wechat/accounts/"+id+"/cancel");
      return refreshChannel(true);
    case "code":
      await post("wechat/accounts/"+id+"/verify",{code:get("code")});
      $("#code").value="";
      return toast("已提交验证码");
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
    case "unbindProfileAccount": {
      if (!editing) throw Error("请重新打开接收微信设置");
      const account = state.channel.accounts.find((x) => x.id === id);
      if (!account || account.profile_id !== editing.id) throw Error("绑定已变化，请刷新后重试");
      if (!confirm(`解除微信“${account.label}”与画像“${editing.body.name}”的绑定？该画像尚未发出的通知将取消。`)) return;
      await post("wechat/accounts/" + id + "/unbind");
      closeModal();
      msg = "已解除微信绑定";
      break;
    }
    case "unbindWechat": {
      const account = state.channel.accounts.find((x) => x.id === id);
      const owner = account && state.profiles.find((x) => x.id === account.profile_id);
      if (!owner) throw Error("该微信未绑定画像，请刷新");
      if (!confirm(`解除画像“${owner.body.name}”与微信“${account.label}”的绑定？该画像尚未发出的通知将取消。`)) return;
      await post("wechat/accounts/" + id + "/unbind");
      msg = "已解除画像绑定";
      break;
    }
    case "removeWechat":
      if (!confirm("删除该微信账号？本机凭证将被移除，与画像的绑定一并解除，历史投递记录保留。")) return;
      await api("wechat/accounts/" + id, "DELETE");
      msg = "已删除微信账号";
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
    else if(b.isConnected && b.dataset.act==="deleteJobs") updateSelection(Number(b.dataset.id));
    else b.disabled = false;
  }
});
function menu(open){
  $("#menuToggle").setAttribute("aria-expanded",String(open));
  $("#nav").classList.toggle("open",open);
}
$("#menuToggle").onclick=()=>menu(!$("#nav").classList.contains("open"));
document.addEventListener("keydown",ev=>{ if(ev.key==="Escape") menu(false); });
document.addEventListener("click",ev=>{ if(!ev.target.closest("#menuToggle")) menu(false); });
window.addEventListener("hashchange", () => {
  menu(false);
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
    } else if (page === "home" && !$(".job-row[open]") && !$("#content").contains(document.activeElement) && !$("#nav").contains(document.activeElement)) await render();
  } catch {
    toast("本机服务连接中断");
  }
}, 5000);
setInterval(() => {
  if (page === "sources" && $("#siteList") && !document.hidden && !$("#modal").open)
    refreshProgress().catch(() => toast("进度更新失败，正在重试"));
}, 1800);
