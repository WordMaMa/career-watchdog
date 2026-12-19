"use strict";
let pushSelection = [];

function profiles() {
  if (!state.profiles.length)
    return `<section class="card">${empty("添加第一份画像","给画像起个名字，写下你想做的工作。","profiles")}</section>`;
  return `<div class="row profile-batch">
    ${checkbox("allProfiles","全选")}
    ${button("activateSelected","批量生效","","link")}
    ${button("pauseSelected","批量停用","","link")}
    ${button("pushSelected","推送","","link")}
  </div><section class="card flat profile-list">
    ${state.profiles.map((p,i)=>{
      const accounts=state.channel.accounts.filter(a=>p.accounts.includes(a.id));
      return `<article class="profile-row">
        <label class="select-box"><input type="checkbox" name="selectedProfile" value="${e(p.id)}" aria-label="选择${e(p.body.name)}"></label>
        <div class="profile-copy">
          <button class="text-edit name" data-edit="name" data-index="${i}" title="修改名称">${e(p.body.name)}</button>
          <button class="text-edit statement" data-edit="statement" data-index="${i}" title="修改求职宣言">${e(p.body.statement || "填写求职宣言")}</button>
        </div>
        <div class="receivers row">
          ${accounts.map(a=>`<button class="receiver" data-act="recipients" data-id="${i}" title="管理接收微信">${icon("wechat")}${e(a.label)}${a.enabled?"":" · 已关"}</button>`).join("")}
          <button data-act="recipients" data-id="${i}" class="add-account" aria-label="添加接收微信" title="添加接收微信">${icon("plus")}${accounts.length?"":"微信"}</button>
        </div>
        <div class="row profile-controls">
          ${p.body.statement ? switchButton(p.active?"disableProfile":"activate",i,p.active,p.active?"生效中":"已停用",p.body.name) : badge("待完善")}
          ${iconButton("erase",i,"删除画像","trash")}
        </div>
      </article>`;
    }).join("")}
  </section>`;
}

function setupProfiles() {
  const all = $("#allProfiles");
  if (!all) return;
  const choices = [...document.querySelectorAll('[name="selectedProfile"]')];
  function update() {
    const some = choices.some(el=>el.checked);
    all.checked = choices.every(el=>el.checked);
    all.indeterminate = !all.checked && some;
    document.querySelectorAll(".profile-batch button").forEach(b=>b.disabled=!some);
  }
  all.onchange=()=>{ choices.forEach(el=>el.checked=all.checked); update(); };
  choices.forEach(el=>el.onchange=update);
  document.querySelectorAll("[data-edit]").forEach(b=>b.onclick=()=>inlineEdit(b));
  update();
}

function inlineEdit(button) {
  const p=state.profiles[button.dataset.index];
  const field=button.dataset.edit;
  const name=field==="name";
  const input=document.createElement(name?"input":"textarea");
  input.className="inline-input";
  input.value=p.body[field];
  input.maxLength=name?60:2000;
  input.setAttribute("aria-label", name?"画像名称":"求职宣言");
  button.replaceWith(input);
  input.focus();
  input.select();
  let dismissed=false;
  input.onkeydown=ev=>{
    if(ev.isComposing) return;
    if(ev.key==="Escape") { dismissed=true; input.blur(); button.focus(); }
    if(ev.key==="Enter" && (!ev.shiftKey || name)) { ev.preventDefault(); input.blur(); }
  };
  input.onblur=async ()=>{
    const value=input.value.trim();
    input.replaceWith(button);
    if(dismissed || value===p.body[field]) return;
    if(!value) return toast("内容不能为空，已保留原值");
    const profile={...p.body,[field]:value};
    button.disabled=true;
    try {
      const ref=await post("profiles",{id:p.id,version:p.version,profile,activate:Boolean(p.active)});
      Object.assign(p,{body:profile,version:ref.version});
      button.textContent=value;
      if(!name && button.closest(".profile-row")?.querySelector(".profile-controls .badge")) await render();
    } catch(err) { toast(err.message); }
    finally { button.disabled=false; }
  };
}

function accountOptions(p) {
  const accounts=state.channel.accounts.map(a=>{
    const owner=state.profiles.find(x=>x.id===a.profile_id);
    const taken=owner && owner.id!==p?.id;
    const own=owner && owner.id===p?.id;
    const suffix=taken ? " · "+e(owner.body.name)+" 已绑定"
      : own ? " · 当前画像"+(a.enabled?"":"（推送已关）") : a.enabled ? "" : " · 推送已关";
    return `<div class="recipient-row"><label class="check"><input type="checkbox" name="recipient" value="${e(a.id)}"
      ${taken?"disabled":""} ${p?.accounts.includes(a.id)?"checked":""}>
      ${e(a.label)}${suffix}</label>${own?button("unbindProfileAccount","解绑",a.id,"link"):""}</div>`;
  }).join("");
  return `<div class="recipients">${accounts}<a href="#settings">${icon("plus")} 添加微信账号</a></div>`;
}
function editRecipients(p) {
  editing=p;
  modal("接收微信 · "+p.body.name,`<div class="stack">
    ${accountOptions(p)}
    <small>勾选后点击完成可绑定；取消勾选并完成，或点击“解绑”立即解除当前绑定。</small>
  </div><div class="footer">${button("save","完成","","primary")}</div>`);
}

function pushProfiles() {
  const ids=[...document.querySelectorAll('[name="selectedProfile"]:checked')].map(el=>el.value);
  if (!ids.length) throw Error("请先选择画像");
  pushSelection=ids;
  const names=state.profiles.filter(p=>ids.includes(p.id)).map(p=>e(p.body.name)).join("、");
  const ranges=[["today","今天的"],["week","最近一周的"],["month","最近一个月的"],["quarter","最近3个月的"],["half_year","最近半年的"]];
  modal("推送岗位",`<div class="stack">
    <p>将“${names}”关联的岗位推送到各画像绑定的微信。</p>
    <fieldset class="ranges">
      <legend>岗位发布时间范围</legend>
      ${ranges.map(([value,label],i)=>`<label class="check"><input type="radio" name="pushPeriod" value="${value}" ${i?"":"checked"}>${label}</label>`).join("")}
    </fieldset>
    <small>只推送已关联所选画像并采集到发布时间的岗位；没有发布时间的岗位不会推送。仅发送到生效画像绑定且已开启推送的微信。</small>
  </div><div class="footer">${button("close","取消")}${button("confirmPush","推送","","primary")}</div>`);
}

function editor() {
  editing=null;
  modal("新建画像",`<div class="stack">
    <label>画像名称<input id="profileName" maxlength="60" required placeholder="例如，深圳后端" autofocus></label>
    <label>求职宣言<textarea id="statement" maxlength="2000" rows="4" required placeholder="想在深圳做 Python 后端，偏好云平台团队。"></textarea>
      <small>模型会使用宣言查找岗位，请勿填写隐私信息。</small></label>
    <div><h3>接收微信</h3>${accountOptions(null)}</div>
    ${checkbox("profileActive","立即生效",true)}
  </div><div class="footer">${button("save","创建画像","","primary")}</div>`);
}
async function saveProfile() {
  const profile=editing?.body || {name:get("profileName"),statement:get("statement")};
  if(!profile.name || !profile.statement) throw Error("请填写名称和求职宣言");
  const accounts=Array.from(document.querySelectorAll('[name="recipient"]:checked'),el=>el.value);
  await post("profiles",{id:editing?.id,version:editing?.version,profile,accounts,
    activate:editing?Boolean(editing.active):checked("profileActive")});
  closeModal();
  if(page!=="profiles") location.hash="profiles";
  else await render();
}
