"use strict";
const form = document.querySelector("#login");
const submit = form.querySelector("button");
const alertBox = form.querySelector('[role="alert"]');
const password = form.querySelector("#password");
const confirmInput = form.querySelector("#confirm");
let setup;
function report(text) {
  alertBox.textContent = text;
  alertBox.hidden = !text;
}
async function init() {
  const response = await fetch("/api/auth/state");
  if (!response.ok) throw Error("暂时无法登录，请刷新页面");
  ({ setup } = await response.json());
  if (setup) {
    form.querySelector("h1").textContent = document.title = "设置账号和密码";
    form.querySelector("#setup").hidden = form.querySelector("#repeat").hidden = false;
    confirmInput.required = true;
    password.autocomplete = "new-password";
    password.placeholder = "至少 8 个字符";
    submit.textContent = "保存并登录";
  }
  submit.disabled = false;
}
form.onsubmit = async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  if (setup && password.value !== confirmInput.value) return report("两次输入的密码不一致");
  submit.disabled = true;
  report("");
  try {
    const response = await fetch(setup ? "/api/auth/setup" : "/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Login-Request": "1" },
      body: JSON.stringify({username: form.querySelector("#username").value, password: password.value}),
    });
    if (!response.ok) throw Error((await response.json()).detail);
    location.reload();
  } catch (err) {
    report(err.message);
    submit.disabled = false;
  }
};
init().catch((err) => report(err.message));
