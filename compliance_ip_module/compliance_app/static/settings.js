const statusText = document.querySelector("#statusText");
const promptConfigInput = document.querySelector("#promptConfigInput");
const promptConfigMeta = document.querySelector("#promptConfigMeta");
const savePromptBtn = document.querySelector("#savePromptBtn");
const reloadPromptBtn = document.querySelector("#reloadPromptBtn");
const operatorInput = document.querySelector("#operatorInput");
const jsonOutput = document.querySelector("#jsonOutput");

function setStatus(text) {
  statusText.textContent = text;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const rawText = await response.text();
  let body = {};
  try {
    body = rawText ? JSON.parse(rawText) : {};
  } catch (_error) {
    throw new Error(`HTTP ${response.status}: ${rawText.slice(0, 240) || response.statusText}`);
  }
  if (!response.ok || body.success === false) {
    const error = body.error || {};
    const message = `${error.code || response.status}: ${error.message || response.statusText}`;
    const err = new Error(message);
    err.details = error.details;
    err.body = body;
    throw err;
  }
  return body.data;
}

async function loadPromptConfig() {
  setStatus("正在读取提示词...");
  const data = await api("/api/v1/prompt-configs/compliance-risk-check");
  promptConfigInput.value = data.system_prompt || "";
  promptConfigMeta.textContent = `${data.config_key || "compliance-risk-check"} / ${formatDate(data.updated_at)}`;
  renderJson(data);
  setStatus("提示词已读取");
}

async function savePromptConfig() {
  const systemPrompt = promptConfigInput.value.trim();
  if (!systemPrompt) {
    setStatus("请填写提示词");
    return;
  }
  savePromptBtn.disabled = true;
  try {
    setStatus("正在保存提示词...");
    const data = await api("/api/v1/prompt-configs/compliance-risk-check", {
      method: "PUT",
      body: JSON.stringify({ system_prompt: systemPrompt, operator: operatorInput.value.trim() || "tester" }),
    });
    promptConfigMeta.textContent = `${data.config_key || "compliance-risk-check"} / ${formatDate(data.updated_at)}`;
    renderJson(data);
    setStatus("提示词已永久保存");
  } finally {
    savePromptBtn.disabled = false;
  }
}

function renderError(error) {
  setStatus(error.message);
  renderJson(error.body || { error: error.message, details: error.details || null });
}

function renderJson(data) {
  jsonOutput.textContent = JSON.stringify(data, null, 2);
}

function formatDate(value) {
  if (!value) {
    return "-";
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN");
}

savePromptBtn.addEventListener("click", () => savePromptConfig().catch(renderError));
reloadPromptBtn.addEventListener("click", () => loadPromptConfig().catch(renderError));

loadPromptConfig().catch(renderError);
