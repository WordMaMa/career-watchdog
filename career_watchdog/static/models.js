"use strict";
const modelPurposes = {profile:"画像助手", adapter:"来源助手", analysis:"岗位分析"};

function modelNames(purpose) {
  return state.settings.models.filter(m => m.enabled && m.purposes.includes(purpose));
}
function modelPanel() {
  const models = state.settings.models;
  return `<div class="spread"><h2>模型服务</h2>
    <div class="row">${button("reloadModels","从文件加载","","link","sync")}${button("newModel","添加模型","","primary","plus")}</div></div>
    <small>OpenAI 兼容接口 · 按顺序尝试已启用的模型</small>
    <div class="model-list">${models.map((m,i) => {
      const tested = state.probes[i];
      const result = tested ? `<span class="probe-result ${tested.ok ? "success" : "danger"}">${e(tested.message)} · ${tested.elapsed_ms} ms · ${dt(tested.checked)}</span>` : "";
      return `<article class="model-row">
        <div class="row">
          <span class="order">${i + 1}</span>
          <div class="grow"><h3>${e(m.name)}</h3><small>${e(m.base_url)}</small></div>
          <button type="button" class="push-toggle" data-act="toggleModel" data-id="${i}" role="switch" aria-checked="${m.enabled}" aria-label="启用 ${e(m.name)}">${m.enabled ? "已启用" : "已停用"}<i></i></button>
        </div>
        <div class="spread model-tools">
          <small>${m.purposes.map(p => modelPurposes[p]).join(" · ")}</small>
          <div class="row">
            ${models.length>1 ? `<button type="button" data-act="modelUp" data-id="${i}" class="plain" aria-label="上移" title="上移" ${i ? "" : "disabled"}>↑</button>
            <button type="button" data-act="modelDown" data-id="${i}" class="plain" aria-label="下移" title="下移" ${i+1<models.length ? "" : "disabled"}>↓</button>` : ""}
            ${m.enabled ? button("testAI","探测",i,"link") : ""}
            ${button("editModel","编辑",i,"link")}
          </div>
        </div><small class="model-result" id="probe-${i}" role="status">${result}</small>
      </article>`;
    }).join("") || empty("尚未配置模型","","ai")}</div>`;
}
function editModel(id) {
  const fresh = id === "";
  const model = fresh ? {name:"", base_url:"",api_key_env:"", enabled:true,timeout_seconds:45,purposes:["profile"]} : state.settings.models[Number(id)];
  modal(fresh ? "添加模型" : "编辑模型", `<div class="stack">
    ${field("modelName","模型名称",model.name,"text","接口使用的模型 ID")}
    ${field("base","接口地址",model.base_url,"url","https://example.org/v1")}
    <div>${field("keyEnv","密钥变量名（可选）",model.api_key_env,"text","CAREER_WATCHDOG_API_KEY")}
    <small>填写本机 .env 中的变量名，不要粘贴密钥。</small></div>
    <div class="row">${field("timeout","超时（秒）",model.timeout_seconds,"number")}${checkbox("modelOn","启用",model.enabled)}</div>
    <div class="row">${Object.entries(modelPurposes).map(([key,label]) => checkbox("allow"+key,label,model.purposes.includes(key))).join("")}</div>
    </div><div class="footer">${fresh ? "" : button("removeModel","删除",id,"plain danger")}${button("saveModel","保存",id,"primary")}</div>`);
  $("#base").oninput = () => {
    if (!fresh && get("base") !== model.base_url && get("keyEnv") === model.api_key_env)
      $("#keyEnv").value = "";
  };
}
let changingModels = false;
async function modelAction(action,id) {
  if (changingModels) return;
  if (action === "newModel" || action === "editModel") return editModel(id);
  if (action === "reloadModels") {
    await post("settings/reload");
    await render();
    return toast("已加载 config/local.json");
  }
  if (action === "testAI") {
    const panel = $("#probe-" + id);
    panel.textContent = "探测中…";
    try {
      const result = await post("model/test?index=" + id);
      if (panel.isConnected) {
        state.probes[id] = result;
        panel.innerHTML = `<span class="${result.ok ? "success" : "danger"}">${e(result.message)} · ${result.elapsed_ms} ms · ${dt(result.checked)}</span>`;
      }
    } catch (err) {
      panel.textContent = err.message;
    }
    return;
  }
  const list = [...state.settings.models];
  const i = id === "" ? list.length : Number(id);
  if (action === "saveModel") {
    const model = {name:get("modelName"), base_url:get("base"), api_key_env:get("keyEnv"),
      timeout_seconds:Number(get("timeout")), enabled:checked("modelOn"),
      purposes:Object.keys(modelPurposes).filter(k=>checked("allow"+k))};
    if (!model.name || !model.base_url) throw Error("请填写模型名称和接口地址");
    if (!model.purposes.length) throw Error("请至少选择一个用途");
    if (model.api_key_env && !/^CAREER_WATCHDOG_(?:[A-Z0-9_]+_)?API_KEY$/.test(model.api_key_env))
      throw Error("请填写如 CAREER_WATCHDOG_BACKUP_API_KEY 的变量名");
    if (!Number.isInteger(model.timeout_seconds) || model.timeout_seconds<3 || model.timeout_seconds>180)
      throw Error("超时时间应为 3 至 180 秒");
    list[i] = model;
  } else if (action === "removeModel") {
    if (!confirm("删除此模型配置？")) return;
    list.splice(i,1);
  } else if (action === "toggleModel") {
    list[i] = {...list[i],enabled:!list[i].enabled};
  } else {
    const to = i + (action === "modelUp" ? -1 : 1);
    if (to<0 || to>=list.length) return;
    [list[i],list[to]] = [list[to],list[i]];
  }
  const panel = $("#models");
  changingModels = true;
  try {
    const result = await api("models","PUT",{models:list});
    if (!panel.isConnected) return;
    state.settings.models = result.models;
    state.probes = {};
    if (action==="saveModel" || action==="removeModel") closeModal();
    panel.innerHTML = modelPanel();
  } finally {
    changingModels = false;
  }
}
