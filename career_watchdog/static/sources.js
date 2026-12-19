"use strict";
const selections=new Map();
function selection(id) {
  if (!selections.has(id)) selections.set(id,new Set());
  return selections.get(id);
}
function siteCards() {
  return state.sites.map(s=>`<section class="source-card card" id="source-${s.id}">
    <div class="source-head">
      <div class="source-info">
        <button class="disclosure" data-act="expand" data-id="${s.id}" aria-expanded="${expanded.has(s.id)}"
          aria-controls="jobs-${s.id}" aria-label="${e(s.company)}岗位列表">${icon("chevron")}</button>
        <div class="grow">
          <h2>${companyLink(s)} <span class="muted">${e(s.label)}</span></h2>
          <div class="run" id="run-${s.id}">${progressPanel(s)}</div>
        </div>
      </div>
      <div class="source-controls">
        <button class="delete-jobs" data-act="deleteJobs" data-id="${s.id}" id="delete-${s.id}" ${expanded.has(s.id)?"":"hidden"} disabled>
          ${icon("trash")}<span>批量删除</span></button>
        <label class="limit">每轮<input type="number" id="limit-${s.id}" data-limit="${s.id}" min="1" max="500" required value="${s.job_limit}" aria-label="${e(s.company)}每轮岗位上限"></label>
        ${!s.blocked && s.version ? switchButton("enable",s.id,s.enabled,"定时",s.company) : ""}
        <div id="sync-${s.id}">${syncControl(s)}</div>
        <details class="source-more">
          <summary aria-label="${e(s.company)}更多操作" title="更多操作">${icon("more")}</summary>
          <div class="menu">
            ${!s.blocked && s.version ? button("verify","试运行",s.id) : ""}
            ${s.blocked ? "" : button("repair","AI 修复",s.id)}
            ${button("versions","版本管理",s.id)}
            ${button("block",s.blocked?"解除屏蔽":"屏蔽网站",s.id,"danger")}
          </div>
        </details>
      </div>
    </div>
    <div class="job-list" id="jobs-${s.id}" ${expanded.has(s.id)?"":"hidden"}></div>
  </section>`).join("");
}

function sources() {
  return `<div class="stack sources">
    <div class="source-filters">
      <label class="search">${icon("search")}<input type="search" id="siteQ" aria-label="筛选来源" value="${e(filters.source)}" placeholder="搜索公司或域名"></label>
      <label class="search">${icon("jobs")}<input type="search" id="search" aria-label="岗位或城市" value="${e(filters.search)}" placeholder="岗位或城市"></label>
      <select aria-label="求职画像" id="profileFilter"><option value="">全部画像</option>
      ${state.profiles.map(p=>`<option value="${e(p.id)}" ${filters.profile===p.id?"selected":""}>${e(p.body.name)}</option>`).join("")}</select>
      ${button("filter","筛选","","secondary")}${button("resetFilters","重置","","link")}
    </div>
    ${state.sites.some(s=>s.blocked)?checkbox("includeBlocked","显示已屏蔽岗位",filters.blocked):'<input id="includeBlocked" type="checkbox" hidden>'}
    <div class="stack" id="siteList">${siteCards()}<div id="noSites" hidden>${empty("没有符合条件的来源","请调整关键词。","sources")}</div></div>
    <details class="recent-tasks card" ${state.tasks.length?"":"hidden"}><summary>最近任务</summary><div id="taskList">${tasks()}</div></details>
  </div>`;
}
function showSources() {
  let visible=0;
  for(const s of state.sites){
    const box=$("#source-"+s.id);
    box.hidden=!(s.company+s.host+s.label).toLowerCase().includes(filters.source.toLowerCase());
    if(box.hidden) continue;
    visible++;
    if(expanded.has(s.id) && !$("#jobs-"+s.id).hasChildNodes()) loadJobs(s.id);
  }
  $("#noSites").hidden=visible!==0;
}
function setupSources() {
  document.querySelectorAll("[data-limit]").forEach(bindLimit);
  $("#siteList").onclick=ev=>{
    const head=ev.target.closest(".source-head");
    if(!head || ev.target.closest("button,a,input,label,details,select")) return;
    head.querySelector(".disclosure").click();
  };
  if(!get("profileFilter")) filters.profile="";
  $("#siteQ").oninput=()=>{filters.source=get("siteQ"); showSources();};
  for(const selector of ["#profileFilter","#includeBlocked"]) $(selector).onchange=()=>applyFilters();
  $("#search").onkeydown=ev=>{if(ev.key==="Enter" && !ev.isComposing) applyFilters();};
  $("#search").onsearch=()=>applyFilters();
  showSources();
  checkSummary();
}
function applyFilters(reset=false) {
  if(reset){
    $("#siteQ").value=$("#search").value=$("#profileFilter").value="";
    $("#includeBlocked").checked=false;
  }
  filters={source:get("siteQ"),search:get("search"),profile:get("profileFilter"),blocked:checked("includeBlocked")};
  offsets.clear();
  selections.clear();
  for(const s of state.sites){
    $("#jobs-"+s.id).replaceChildren();
    if(filters.profile || filters.search) toggleList(s.id,true);
    updateSelection(s.id);
  }
  showSources();
}
function toggleList(id,open) {
  if(open) expanded.add(id);
  else expanded.delete(id);
  $("#jobs-"+id).hidden=!open;
  $("#delete-"+id).hidden=!open;
  $('#source-'+id+' .disclosure').setAttribute("aria-expanded",String(open));
}
function checkSummary() {
  const count=Object.keys(state.progress).length;
  $("#checkSummary").textContent=count ? `${count} 个来源采集中` : "";
  $('[data-act="stop"][data-id=""]').disabled=!count;
}
function updateSelection(id) {
  const list=$("#jobs-"+id);
  const selected=selection(id);
  const boxes=[...list.querySelectorAll("[data-job]")];
  const all=list.querySelector("[data-all]");
  const del=$("#delete-"+id);
  if(all){
    all.checked=boxes.length>0 && boxes.every(el=>el.checked);
    all.indeterminate=!all.checked && boxes.some(el=>el.checked);
  }
  del.disabled=deleting.has(id) || !selected.size;
  del.querySelector("span").textContent=selected.size ? `删除 (${selected.size})` : "批量删除";
}
function wireSelections(id, area) {
  area.onchange=ev=>{
    const el=ev.target;
    if(el.matches("select")){
      pageSizes.set(id,Number(el.value));
      offsets.set(id,0);
      loadJobs(id,true);
      return;
    }
    if(!el.matches("[data-job],[data-all]")) return;
    const selected=selection(id);
    const boxes=el.matches("[data-all]")?area.querySelectorAll("[data-job]"):[el];
    for(const box of boxes){
      box.checked=el.checked;
      if(box.checked) selected.add(Number(box.value));
      else selected.delete(Number(box.value));
    }
    updateSelection(id);
  };
  updateSelection(id);
}
const deleting=new Set();
async function removeSelection(id) {
  const ids=[...selection(id)];
  if(!ids.length || deleting.has(id)) return;
  deleting.add(id);
  const confirm=$('[data-act="confirmDelete"]');
  confirm.textContent="删除中…";
  updateSelection(id);
  let message;
  try {
    const result=await post(`scopes/${id}/jobs/delete`,{ids});
    message=result.deleted ? `已删除 ${result.deleted} 个岗位` : "所选岗位已移除";
  } catch(err) {
    message=err.status===404 ? "删除接口未找到，请核对列表并重启服务后刷新页面" :
      "未能确认删除结果，请核对最新列表";
  } finally {
    // 即使响应丢失也重新读取数据库，避免用户再次提交旧编号。
    if(confirm.isConnected) closeModal();
    selections.delete(id);
    deleting.delete(id);
    if(page==="sources" && $("#jobs-"+id)){
      progressRequest++;
      updateSelection(id);
      await loadJobs(id,true);
    }
  }
  toast(message);
}
async function loadJobs(id,reposition=false) {
  const area=$("#jobs-"+id);
  const s=state.sites.find(x=>x.id===id);
  if(s.blocked && !filters.blocked){
    area.innerHTML="<p>此来源已屏蔽</p>";
    return;
  }
  const limit=pageSizes.get(id)||20;
  const params=new URLSearchParams({search:filters.search,profile:filters.profile,offset:offsets.get(id)||0,limit,blocked:filters.blocked});
  const pending=document.createElement("p");
  pending.textContent="正在加载岗位…";
  area.replaceChildren(pending);
  try {
    const data=await api(`scopes/${id}/jobs?${params}`);
    if(!pending.isConnected) return;
    offsets.set(id,data.offset);
    const current=data.offset/limit+1;
    const pages=Math.ceil(data.total/limit);
    area.innerHTML=data.total ? `<div class="list-tools">
      <label class="check"><input type="checkbox" data-all>全选本页</label>
    </div>${jobLines(data.jobs,id)}
    <div class="row pager">
      <span>共 ${data.total} 条</span>
      <label>每页<select aria-label="${e(s.company)}每页数量">
      ${[10,20,50,100].map(n=>`<option ${limit===n?"selected":""}>${n}</option>`).join("")}
      </select></label>
      <button data-act="prev" data-id="${id}" ${current===1?"disabled":""} aria-label="上一页">‹</button>
      <span>${current} / ${pages}</span>
      <button data-act="next" data-id="${id}" ${current===pages?"disabled":""} aria-label="下一页">›</button>
    </div>` : empty("暂无岗位","调整筛选条件或采集此来源。");
    wireSelections(id,area);
    const card=$("#source-"+id);
    if(reposition && card.getBoundingClientRect().top<0) card.scrollIntoView({block:"start"});
  } catch(err) {
    if(pending.isConnected) pending.textContent=err.message;
  }
}

let progressRequest=0;
async function refreshProgress(){
  const list=$("#siteList");
  const request=++progressRequest;
  const update=await api("check/progress");
  if(!list?.isConnected || request!==progressRequest || page!=="sources") return;
  const prior=state.progress, oldSites=state.sites;
  Object.assign(state,update);
  if(state.sites.length!==oldSites.length || state.sites.some(s=>!$("#source-"+s.id)||s.paused_reason!==oldSites.find(x=>x.id===s.id)?.paused_reason)) return render();
  for(const [index,s] of state.sites.entries()){
    const card=$("#source-"+s.id);
    if(card!==list.children[index]) list.insertBefore(card,list.children[index]);
    const old=oldSites.find(x=>x.id===s.id);
    const current=state.progress[s.id];
    const run=$("#run-"+s.id);
    const view=progressPanel(s);
    if(run.innerHTML!==view) run.innerHTML=view;
    if(current||prior[s.id]||old.run_id!==s.run_id||old.status!==s.status||old.count!==s.count){
      const sync=$("#sync-"+s.id);
      const control=syncControl(s);
      if(sync.innerHTML!==control) sync.innerHTML=control;
      if(!current){
        $("#jobs-"+s.id).replaceChildren();
        if(expanded.has(s.id)) loadJobs(s.id);
      }
    }
  }
  $("#taskList").innerHTML=tasks();
  $(".recent-tasks").hidden=!state.tasks.length;
  checkSummary();
}

function jobLines(list,scope=null){
  return list.map(({id,payload:job,profiles})=>{
    const city=job.locations.map(x=>x.raw).join(" / ") || "城市未注明";
    const experience=job.experience?.raw?.join(" / ") || "经验未注明";
    const date=job.published_at ? job.published_at.slice(0,10)+" 发布"
      : job.site_key==="bytedance" ? "" : job.updated_at ? job.updated_at.slice(0,10)+" 更新" : "发布时间未注明";
    const tags=profiles.slice(0,3).map(p=>
      `<span title="${e(p.name)}" style="--tone:${p.relevance}%">${e(p.name)}</span>`).join("");
    return `<article class="job-item">${scope?`<label class="select-box"><input type="checkbox" aria-label="选择${e(job.title)}" value="${id}" data-job ${selection(scope).has(id)?"checked":""}></label>`:""}
      <details class="job-row">
        <summary>
          <span class="job-main">
            <a class="job-title" href="${e(job.original_url||job.canonical_url)}" target="_blank" rel="noopener noreferrer">${e(job.title)}${icon("open")}</a>
            <span class="job-meta">${[scope?"":job.company,city,experience,date].filter(Boolean).map(e).join(" · ")}</span>
          </span>
          <span class="job-tags">${tags}</span>
          <span class="fold">${icon("down")}</span>
        </summary>
        <dl class="job-body">${[["职责",job.responsibilities],["要求",job.requirements],["部门",job.department||job.team]].map(([key,value])=>
          `<dt>${key}</dt><dd>${e(value||"未注明")}</dd>`).join("")}</dl>
      </details></article>`;
  }).join("");
}
function syncTime(value) {
  if (!value) return "尚未采集";
  const date = new Date(value);
  const minutes = Math.max(0, Math.floor((Date.now()-date.getTime())/60000));
  const ago = minutes < 1 ? "刚刚" : minutes < 60 ? minutes+" 分钟前" :
    minutes < 1440 ? Math.floor(minutes/60)+" 小时前" : Math.floor(minutes/1440)+" 天前";
  return `<time datetime="${e(value)}" title="${e(date.toLocaleString("zh-CN",{hour12:false}))}">${minutes<1 ? "刚刚采集" : "采集于 "+ago}</time>`;
}
function progressPanel(s) {
  const t = state.progress[s.id];
  if (t) return `<small>${e(t.message)} · ${t.pages} 页 · ${t.collected} / ${t.selected || t.limit} 岗</small>
    <progress aria-label="采集进度" ${t.selected ? `value="${t.collected}"` : ""} max="${t.selected || t.limit}"></progress>`;
  if (s.blocked || !s.version) return siteStatus(s);
  if (s.paused_reason || s.error) return `<small>${e(s.paused_reason || s.error)}</small>`;
  return `<small>${syncTime(s.last_full)}</small>`;
}
function syncControl(s) {
  const t = state.progress[s.id];
  if (t) return `<button class="danger" data-act="stop" data-id="${s.id}" ${t.status==="stopping" || t.saved ? "disabled" : ""}>${t.status==="stopping" ? "终止中" : "终止"}</button>`;
  return !s.blocked && s.version && !s.paused_reason ? button("sync", "采集", s.id, "primary", "sync") : "";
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
