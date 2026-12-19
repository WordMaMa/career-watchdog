"use strict";

let activeBinding=null;

function channel(){
  const accounts=state.channel.accounts;
  return accounts.map(account=>{
    const {id,label,enabled,ready,binding,stage}=account;
    const owner=state.profiles.find(p=>p.id===account.profile_id);
    return `<article class="setting-item">
      <div class="spread">
        <h3>${e(label)}</h3>
        ${switchButton("toggleWechat",id,enabled,"推送",label,!ready&&!enabled)}
      </div>
      <small>${e(stage)} · ${owner ? "已绑定画像："+e(owner.body.name)+(owner.active?"":"（已停用）") : "未绑定画像"}</small>
      ${account.error?`<p class="danger">${e(account.error)}</p>`:""}
      <div class="row tools">
        ${binding?button("cancelBind","取消绑定",id,"link"):button("bind","重新绑定",id,"link")}
        ${owner?button("unbindWechat","解绑画像",id,"link"):""}
        ${ready&&enabled&&owner?.active?button("testSend","试发",id,"link"):""}
        ${button("renameWechat","改备注",id,"link")}
        ${!binding?button("removeWechat","删除",id,"link danger"):""}
      </div>
    </article>`;
  }).join("") || empty("尚未绑定微信","扫码并发送一条消息后即可接收通知。","wechat");
}
function editWechat(account){
  modal(account?"修改备注":"添加微信",`<label>账号备注
    <input id="accountName" maxlength="40" autofocus placeholder="例如，工作微信" value="${e(account?.label)}"></label>
    <div class="footer">${button("saveWechat",account?"保存":"获取二维码",account?.id||"","primary")}</div>`);
}
async function showBinding(request){
  modal("绑定微信",`<div class="binding stack">
    <div id="qr" class="qr"><span>正在申请二维码…</span></div>
    <h3 id="bindingStage">请使用本人微信扫码</h3>
    <p id="remaining">请在 5 分钟内扫码，并给 ClawBot 发送一条消息。</p>
    <div id="verify" class="row" hidden>
      <input id="code" type="password" inputmode="numeric" autocomplete="one-time-code" maxlength="12" placeholder="手机验证码" aria-label="手机验证码">
      ${button("code","提交",request.id,"primary")}
    </div>
    <div>${button("close","取消绑定","","link")}</div>
  </div>`);
  activeBinding=request;
  const check=async()=>{
    if(activeBinding!==request) return;
    try{
      const task=await api("tasks/"+request.task_id);
      if(activeBinding!==request) return;
      if(task.status!=="running"){
        activeBinding=null;
        closeModal();
        toast(task.status==="complete"?"已绑定微信，请按需开启推送":task.message);
        return refreshChannel(true);
      }
      const flow=await api("wechat/accounts/"+request.id+"/binding");
      if(activeBinding!==request) return;
      const qr=$("#qr");
      if(flow.image && !qr.querySelector("img")){
        const img=new Image();
        img.alt="微信绑定二维码";
        img.src=flow.image;
        qr.replaceChildren(img);
      }
      if(!flow.image && qr.querySelector("img")) qr.innerHTML=icon("wechat");
      $("#bindingStage").textContent=flow.stage;
      $("#verify").hidden=!flow.needs_code;
      const seconds=flow.remaining;
      $("#remaining").textContent=`剩余 ${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,"0")} · 扫码后请给 ClawBot 发一条消息`;
    }catch(err){
      if(activeBinding===request) $("#bindingStage").textContent=err.message;
    }
    if(activeBinding===request) setTimeout(check,1000);
  };
  check();
}
function cancelFlow(){
  if(!activeBinding) return;
  const {id}=activeBinding;
  activeBinding=null;
  post("wechat/accounts/"+id+"/cancel").catch(()=>{});
}
async function refreshChannel(force=false){
  const panel=$("#channel");
  if(!panel) return;
  const updated=await api("wechat/accounts");
  if(!panel.isConnected||(!force && $("#modal").open)) return;
  if(force || JSON.stringify(updated)!==JSON.stringify(state.channel)){
    state.channel=updated;
    panel.innerHTML=channel();
  }
}
