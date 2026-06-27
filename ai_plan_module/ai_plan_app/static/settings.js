const operatorInput = document.querySelector("#operatorInput");
const promptVersionInput = document.querySelector("#promptVersionInput");
const promptReasonInput = document.querySelector("#promptReasonInput");
const systemPromptInput = document.querySelector("#systemPromptInput");
const promptUpdatedAt = document.querySelector("#promptUpdatedAt");
const loadPromptBtn = document.querySelector("#loadPromptBtn");
const savePromptBtn = document.querySelector("#savePromptBtn");
const loadPromptStatus = document.querySelector("#loadPromptStatus");
const savePromptStatus = document.querySelector("#savePromptStatus");

function setInlineStatus(element, state, text) {
  if (!element) return;
  element.className = `inline-status ${state}`;
  element.textContent = text || "";
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const rawText = await response.text();
  let body;
  try {
    body = rawText ? JSON.parse(rawText) : {};
  } catch (_error) {
    throw new Error(`HTTP ${response.status}: ${rawText.slice(0, 200) || response.statusText}`);
  }
  if (!response.ok || !body.success) {
    const error = body.error || {};
    const details = error.details || {};
    const detailText = details.reason || details.error || details.message || details.body || "";
    throw new Error(detailText ? `${error.code || response.status}: ${error.message || response.statusText}｜${detailText}` : `${error.code || response.status}: ${error.message || response.statusText}`);
  }
  return body.data;
}

function currentPromptVersion() {
  return promptVersionInput.value.trim() || "jingpu_ai_plan_v1";
}

async function loadPromptConfig() {
  const promptVersion = currentPromptVersion();
  loadPromptBtn.disabled = true;
  setInlineStatus(loadPromptStatus, "loading", "读取提示词配置...");
  try {
    const data = await api(`/api/v1/prompt-configs/${encodeURIComponent(promptVersion)}`);
    promptVersionInput.value = data.prompt_version;
    systemPromptInput.value = data.system_prompt;
    promptUpdatedAt.textContent = `更新时间：${data.updated_at}`;
    setInlineStatus(loadPromptStatus, "success", "提示词配置已读取");
  } catch (error) {
    setInlineStatus(loadPromptStatus, "error", error.message);
  } finally {
    loadPromptBtn.disabled = false;
  }
}

async function savePromptConfig() {
  const promptVersion = currentPromptVersion();
  const systemPrompt = systemPromptInput.value.trim();
  if (!systemPrompt) {
    setInlineStatus(savePromptStatus, "error", "提示词不能为空");
    return;
  }
  savePromptBtn.disabled = true;
  setInlineStatus(savePromptStatus, "loading", "保存提示词配置...");
  try {
    const data = await api(`/api/v1/prompt-configs/${encodeURIComponent(promptVersion)}`, {
      method: "PUT",
      body: JSON.stringify({
        prompt_version: promptVersion,
        system_prompt: systemPrompt,
        operator: operatorInput.value || "system",
        reason: promptReasonInput.value || "调整AI定方案提示词",
      }),
    });
    promptVersionInput.value = data.prompt_version;
    promptUpdatedAt.textContent = `更新时间：${data.updated_at}`;
    setInlineStatus(savePromptStatus, "success", "提示词配置已永久保存");
  } catch (error) {
    setInlineStatus(savePromptStatus, "error", error.message);
  } finally {
    savePromptBtn.disabled = false;
  }
}

loadPromptBtn.addEventListener("click", () => loadPromptConfig());
savePromptBtn.addEventListener("click", () => savePromptConfig());