const statusText = document.querySelector("#statusText");
const riskForm = document.querySelector("#riskForm");
const approveBtn = document.querySelector("#approveBtn");
const rejectBtn = document.querySelector("#rejectBtn");
const mainImagePreview = document.querySelector("#mainImagePreview");
const jsonOutput = document.querySelector("#jsonOutput");
const batchSelect = document.querySelector("#batchSelect");
const planStatusInput = document.querySelector("#planStatusInput");
const maxPlansInput = document.querySelector("#maxPlansInput");
const concurrencyInput = document.querySelector("#concurrencyInput");
const batchRiskCheckBtn = document.querySelector("#batchRiskCheckBtn");
const batchPlanRows = document.querySelector("#batchPlanRows");
const batchSummary = document.querySelector("#batchSummary");
const historyFilterText = document.querySelector("#historyFilterText");
const currentBatchText = document.querySelector("#currentBatchText");
const selectedPlanText = document.querySelector("#selectedPlanText");
const toolbarStatus = document.querySelector("#toolbarStatus");
const listStatus = document.querySelector("#listStatus");
const detailStatus = document.querySelector("#detailStatus");
const resultsStatus = document.querySelector("#resultsStatus");
const bootstrapData = readBootstrapData();

let batchPlans = [];
let selectedPlanId = "";
let selectedBatchId = bootstrapData.latest_batch?.batch_id || batchSelect.value.trim() || "";
let activeBucket = "all";
let batchListLoaded = Boolean(bootstrapData.latest_batch);

window.addEventListener("error", (event) => {
  renderFatalError(event.error || event.message);
});

window.addEventListener("unhandledrejection", (event) => {
  renderFatalError(event.reason || "前端异步任务失败");
});

function setStatus(text) {
  statusText.textContent = text;
}

function setLocalStatus(element, text, tone = "info") {
  if (!element) {
    return;
  }
  element.textContent = text || "";
  element.className = text ? `local-status ${tone}` : "local-status";
}

function setButtonLoading(button, isLoading, text) {
  if (!button) {
    return;
  }
  if (isLoading) {
    if (!button.dataset.idleText) {
      button.dataset.idleText = button.textContent;
    }
    button.textContent = text;
    button.classList.add("is-loading");
    button.disabled = true;
    return;
  }
  button.textContent = button.dataset.idleText || button.textContent;
  delete button.dataset.idleText;
  button.classList.remove("is-loading");
  button.disabled = false;
}

function readBootstrapData() {
  const element = document.querySelector("#bootstrapData");
  if (!element) {
    return {};
  }
  try {
    return JSON.parse(element.textContent || "{}");
  } catch (_error) {
    return {};
  }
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

function getFormValue(name) {
  return riskForm.elements[name].value.trim();
}

function setFormValue(name, value) {
  riskForm.elements[name].value = value ?? "";
}

function currentPlanId() {
  return getFormValue("plan_id");
}

function currentBatchId() {
  return selectedBatchId || batchSelect.value.trim();
}

function selectedPlan() {
  return batchPlans.find((item) => item.plan_id === selectedPlanId) || null;
}

function payloadFromForm() {
  const bulletText = getFormValue("competitor_bullet_points");
  return {
    plan_id: currentPlanId(),
    candidate_id: getFormValue("candidate_id"),
    competitor_title: getFormValue("competitor_title"),
    competitor_brand: getFormValue("competitor_brand") || null,
    competitor_category_tree: getFormValue("competitor_category_tree") || null,
    competitor_bullet_points: bulletText
      .split(/\n+/)
      .map((line) => line.trim())
      .filter(Boolean),
    competitor_main_image_url: getFormValue("competitor_main_image_url") || "https://example.com/missing-image.jpg",
    sku_draft: getFormValue("sku_draft") || null,
    product_name_draft: getFormValue("product_name_draft") || null,
    adapter_mode: "openai",
    operator: getFormValue("operator") || "tester",
  };
}

async function runRiskCheck(event) {
  event.preventDefault();
  const planId = currentPlanId();
  if (!planId) {
    setLocalStatus(detailStatus, "请先选择商品", "warning");
    return;
  }
  const button = document.querySelector("#riskCheckBtn");
  setBusy(true);
  setButtonLoading(button, true, "AI 筛选中...");
  setLocalStatus(detailStatus, `正在 AI 筛选当前商品：${planId}`, "loading");
  try {
    const data = await api(`/api/v1/product-plans/${encodeURIComponent(planId)}/risk-check`, {
      method: "POST",
      body: JSON.stringify(payloadFromForm()),
    });
    updatePlanRiskState(planId, normalizeRiskCheckState(data));
    renderResult(data);
    renderBatchPlans();
    await refreshTables();
    setLocalStatus(detailStatus, `当前商品 AI 筛选完成：${planId}`, "success");
  } catch (error) {
    renderError(error);
  } finally {
    setButtonLoading(button, false);
    setBusy(false);
  }
}

async function reviewRisk(decision) {
  const planId = currentPlanId();
  if (!planId) {
    setLocalStatus(detailStatus, "请先选择商品", "warning");
    return;
  }
  const reviewer = document.querySelector("#reviewerInput").value.trim() || "tester";
  const reason = document.querySelector("#reviewReasonInput").value.trim();
  if (!reason) {
    setLocalStatus(detailStatus, "请填写审核原因", "warning");
    return;
  }
  const button = decision === "approved" ? approveBtn : rejectBtn;
  setButtonLoading(button, true, decision === "approved" ? "放行中..." : "驳回中...");
  setLocalStatus(detailStatus, decision === "approved" ? `正在人工放行：${planId}` : `正在人工驳回：${planId}`, "loading");
  try {
    const data = await api(`/api/v1/product-plans/${encodeURIComponent(planId)}/risk-review`, {
      method: "POST",
      body: JSON.stringify({ decision, reviewer, reason }),
    });
    updatePlanRiskState(planId, data);
    renderResult(data);
    renderBatchPlans();
    await refreshTables();
    setLocalStatus(detailStatus, decision === "approved" ? `已人工放行：${planId}` : `已人工驳回：${planId}`, "success");
  } catch (error) {
    renderError(error);
  } finally {
    setButtonLoading(button, false);
  }
}

async function refreshTables() {
  const planIds = batchPlans.map((item) => item.plan_id).filter(Boolean);
  const filterText = currentBatchId() || "未选择批次";
  setLocalStatus(resultsStatus, "正在刷新当前批次结果...", "loading");
  historyFilterText.textContent = filterText;
  currentBatchText.textContent = filterText;
  if (currentBatchId() && !planIds.length) {
    renderStates({ items: [], total: 0 });
    renderChecks({ items: [], total: 0 });
    renderExceptions({ items: [], total: 0 });
    setLocalStatus(resultsStatus, "当前批次暂无可关联商品。", "info");
    return;
  }
  const stateParams = new URLSearchParams({ page: "1", page_size: "200" });
  const checkParams = new URLSearchParams({ page: "1", page_size: "200" });
  const exceptionParams = new URLSearchParams({ page: "1", page_size: "200" });
  if (planIds.length) {
    const joined = planIds.join(",");
    stateParams.set("plan_ids", joined);
    checkParams.set("plan_ids", joined);
    exceptionParams.set("plan_ids", joined);
  }
  const [states, checks, exceptions] = await Promise.all([
    api(`/api/v1/risk-states?${stateParams.toString()}`),
    api(`/api/v1/risk-checks?${checkParams.toString()}`),
    api(`/api/v1/exceptions?${exceptionParams.toString()}`),
  ]);
  renderStates(states);
  renderChecks(checks);
  renderExceptions(exceptions);
  setLocalStatus(resultsStatus, `结果已刷新：状态 ${states.total} / 历史 ${checks.total} / 异常 ${exceptions.total}`, "success");
}

async function loadBatchList() {
  setLocalStatus(toolbarStatus, "正在读取批次列表...", "loading");
  try {
    const data = await api("/api/v1/upstream/batches?page=1&page_size=50");
    const items = data.items || [];
    batchSelect.innerHTML = items.length
      ? '<option value="">请选择批次</option>' + items.map(renderBatchOption).join("")
      : '<option value="">暂无可选批次</option>';
    batchListLoaded = true;
    if (selectedBatchId) {
      batchSelect.value = selectedBatchId;
    } else if (items.length) {
      selectedBatchId = items[0].batch_id;
      batchSelect.value = selectedBatchId;
    }
    setLocalStatus(toolbarStatus, items.length ? `已选择最新批次 ${selectedBatchId}` : "暂无可选批次", items.length ? "success" : "warning");
    return items;
  } catch (error) {
    batchSelect.innerHTML = '<option value="">批次读取失败</option>';
    throw error;
  }
}

function renderBatchOption(item) {
  const label = [item.batch_id, item.site_code, item.batch_status, item.store_name].filter(Boolean).join(" / ");
  return `<option value="${escapeAttr(item.batch_id)}">${escapeHtml(label)}</option>`;
}

async function loadBatchCandidates() {
  const batchId = currentBatchId();
  if (!batchId) {
    setStatus("请选择批次");
    return;
  }
  selectedBatchId = batchId;
  batchSelect.value = batchId;
  setBatchBusy(true);
  setLocalStatus(listStatus, `正在读取批次 ${batchId} 的人工通过商品...`, "loading");
  batchPlanRows.innerHTML = '<div class="empty-state loading-state">正在读取当前批次商品...</div>';
  try {
    const params = new URLSearchParams({
      plan_status: planStatusInput.value.trim() || "manual_approved",
      max_plans: maxPlansInput.value || "200",
      page_size: "100",
      include_checked: "true",
    });
    const data = await api(`/api/v1/batches/${encodeURIComponent(batchId)}/risk-candidates?${params.toString()}`);
    batchPlans = data.items || [];
    selectedPlanId = batchPlans[0]?.plan_id || "";
    renderBatchPlans();
    if (selectedPlanId) {
      loadPlanIntoForm(selectedPlanId, { silent: true });
    } else {
      clearDetail();
    }
    await refreshTables();
    setLocalStatus(listStatus, `已读取 ${batchPlans.length} 条人工通过商品`, "success");
  } catch (error) {
    batchPlans = [];
    selectedPlanId = "";
    renderBatchPlans();
    clearDetail();
    batchPlanRows.innerHTML = `<div class="empty-state error-state">读取商品失败：${escapeHtml(error.message)}</div>`;
    setLocalStatus(listStatus, `读取商品失败：${error.message}`, "error");
    throw error;
  } finally {
    setBatchBusy(false);
  }
}

async function batchRiskCheck() {
  const targets = batchPlans.filter((item) => item.risk_bucket === "pending");
  if (!targets.length) {
    setLocalStatus(toolbarStatus, "没有待筛商品", "warning");
    return;
  }
  const concurrency = Math.max(1, Math.min(Number(concurrencyInput.value) || 5, 20));
  setBatchBusy(true);
  setButtonLoading(batchRiskCheckBtn, true, "批量筛选中...");
  setLocalStatus(toolbarStatus, `正在批量 AI 筛选：${targets.length} 条，并发 ${concurrency}`, "loading");
  setLocalStatus(listStatus, "批量筛选执行中，完成后列表会自动更新。", "loading");
  try {
    const data = await api(`/api/v1/batches/${encodeURIComponent(currentBatchId())}/risk-check`, {
      method: "POST",
      body: JSON.stringify({
        plan_status: planStatusInput.value.trim() || "manual_approved",
        max_plans: Number(maxPlansInput.value) || 200,
        page_size: 100,
        include_checked: true,
        concurrency,
        recheck_checked: false,
        adapter_mode: "openai",
        operator: getFormValue("operator") || "tester",
      }),
    });
    batchPlans = data.items || [];
    if (!selectedPlanId && batchPlans.length) {
      selectedPlanId = batchPlans[0].plan_id;
    }
    renderBatchPlans();
    if (selectedPlanId) {
      loadPlanIntoForm(selectedPlanId, { silent: true });
    }
    const summary = data.batch_check || {};
    await refreshTables();
    const message = `批量筛选完成：处理 ${summary.requested || 0}，成功 ${summary.succeeded || 0}，失败 ${summary.failed || 0}`;
    setLocalStatus(toolbarStatus, message, summary.failed ? "warning" : "success");
    setLocalStatus(listStatus, message, summary.failed ? "warning" : "success");
  } finally {
    setButtonLoading(batchRiskCheckBtn, false);
    setBatchBusy(false);
  }
}

function riskPayloadFromPlan(item) {
  return {
    plan_id: item.plan_id,
    candidate_id: item.candidate_id,
    competitor_title: item.competitor_title || item.sku_draft || item.plan_id,
    competitor_brand: item.competitor_brand || null,
    competitor_category_tree: item.competitor_category_tree || null,
    competitor_bullet_points: Array.isArray(item.competitor_bullet_points) ? item.competitor_bullet_points : [],
    competitor_main_image_url: item.competitor_main_image_url || "https://example.com/missing-image.jpg",
    sku_draft: item.sku_draft || null,
    product_name_draft: item.product_name_draft || null,
    adapter_mode: "openai",
    operator: getFormValue("operator") || "tester",
  };
}

function normalizeRiskCheckState(result) {
  return {
    latest_risk_check_id: result.risk_check_id,
    compliance_result: result.compliance_result,
    ip_risk_level: result.ip_risk_level,
    risk_tags: result.risk_tags || [],
    risk_reason: result.risk_reason,
    risk_review_required: result.risk_review_required,
    risk_review_status: result.risk_review_status,
    plan_status: result.plan_status_after,
    listing_allowed: !result.risk_review_required,
    listing_block_reasons: [],
  };
}

function classifyBucket(state) {
  if (!state) {
    return "pending";
  }
  if (state.risk_review_status === "approved") {
    return "passed";
  }
  if (state.risk_review_status === "pending") {
    return "review_pending";
  }
  if (state.risk_review_status === "rejected" || state.plan_status === "manual_rejected") {
    return "blocked";
  }
  if (state.compliance_result === "pass" && state.ip_risk_level === "low") {
    return "passed";
  }
  if (state.compliance_result === "reject" || state.ip_risk_level === "high") {
    return "blocked";
  }
  return "review_pending";
}

function updatePlanRiskState(planId, state) {
  const item = batchPlans.find((plan) => plan.plan_id === planId);
  if (!item) {
    return;
  }
  item.risk_state = state;
  item.risk_bucket = classifyBucket(state);
}

function renderBatchPlans() {
  const counts = { pending: 0, passed: 0, review_pending: 0, blocked: 0 };
  batchPlans.forEach((item) => {
    counts[item.risk_bucket] = (counts[item.risk_bucket] || 0) + 1;
  });
  document.querySelector("#countAll").textContent = batchPlans.length;
  document.querySelector("#countPending").textContent = counts.pending;
  document.querySelector("#countPassed").textContent = counts.passed;
  document.querySelector("#countReview").textContent = counts.review_pending;
  document.querySelector("#countBlocked").textContent = counts.blocked;
  currentBatchText.textContent = selectedBatchId || currentBatchId() || "未选择";
  batchSummary.textContent = `全部 ${batchPlans.length} / 待筛 ${counts.pending} / 通过 ${counts.passed} / 待审核 ${counts.review_pending} / 不通过 ${counts.blocked}`;
  const rows = batchPlans.filter((item) => activeBucket === "all" || item.risk_bucket === activeBucket);
  batchPlanRows.innerHTML = rows.length ? rows.map(renderBatchPlanRow).join("") : '<div class="empty-state">当前分组暂无商品方案。</div>';
  batchPlanRows.querySelectorAll("[data-plan-card]").forEach((card) => {
    card.addEventListener("click", (event) => {
      if (event.target.closest("button")) {
        return;
      }
      loadPlanIntoForm(card.dataset.planCard);
    });
  });
  batchPlanRows.querySelectorAll("[data-load-plan]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      loadPlanIntoForm(button.dataset.loadPlan);
    });
  });
  batchPlanRows.querySelectorAll("[data-check-plan]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      checkOneBatchPlan(button.dataset.checkPlan).catch(renderError);
    });
  });
}

function renderBatchPlanRow(item) {
  const state = item.risk_state || {};
  const risk = item.risk_bucket === "pending" ? badge("pending") : `${badge(state.compliance_result)} ${badge(state.ip_risk_level)} ${badge(state.risk_review_status)}`;
  const selectedClass = item.plan_id === selectedPlanId ? " selected" : "";
  const image = item.competitor_main_image_url || "";
  return `
    <article class="product-item${selectedClass}" data-plan-card="${escapeAttr(item.plan_id)}">
      <img src="${escapeAttr(image)}" alt="" loading="lazy" />
      <div class="product-item-body">
        <div class="product-item-title">
          <strong>${escapeHtml(item.competitor_title || item.product_name_draft || item.plan_id)}</strong>
          <span>${escapeHtml(item.plan_status || "-")}</span>
        </div>
        <p>${escapeHtml(item.plan_id)} / ${escapeHtml(item.candidate_id)}</p>
        <p>${escapeHtml(item.competitor_brand || "-")} · ${escapeHtml(item.sku_draft || "-")}</p>
        <div class="risk-line">${risk}</div>
      </div>
      <div class="product-item-actions">
        <button class="button compact secondary" type="button" data-load-plan="${escapeAttr(item.plan_id)}">查看</button>
        <button class="button compact primary" type="button" data-check-plan="${escapeAttr(item.plan_id)}">AI 筛选</button>
      </div>
    </article>`;
}

function loadPlanIntoForm(planId, options = {}) {
  const item = batchPlans.find((plan) => plan.plan_id === planId);
  if (!item) {
    return;
  }
  selectedPlanId = planId;
  setFormValue("plan_id", item.plan_id);
  setFormValue("candidate_id", item.candidate_id);
  setFormValue("competitor_title", item.competitor_title);
  setFormValue("competitor_brand", item.competitor_brand || "");
  setFormValue("competitor_category_tree", item.competitor_category_tree || "");
  setFormValue("competitor_main_image_url", item.competitor_main_image_url || "");
  setFormValue("sku_draft", item.sku_draft || "");
  setFormValue("product_name_draft", item.product_name_draft || "");
  setFormValue("competitor_bullet_points", (item.competitor_bullet_points || []).join("\n"));
  renderPlanDetail(item);
  syncSelectedCard();
  if (item.risk_state) {
    renderResult(item.risk_state);
  } else {
    renderEmptyResult();
  }
  if (!options.silent) {
    setLocalStatus(detailStatus, `已选择 ${planId}`, "info");
  }
}

function syncSelectedCard() {
  batchPlanRows.querySelectorAll("[data-plan-card]").forEach((card) => {
    card.classList.toggle("selected", card.dataset.planCard === selectedPlanId);
  });
}

async function checkOneBatchPlan(planId) {
  const item = batchPlans.find((plan) => plan.plan_id === planId);
  if (!item) {
    return;
  }
  loadPlanIntoForm(planId, { silent: true });
  setLocalStatus(listStatus, `正在 AI 筛选 ${planId}...`, "loading");
  setLocalStatus(detailStatus, `正在 AI 筛选 ${planId}...`, "loading");
  const result = await api(`/api/v1/product-plans/${encodeURIComponent(item.plan_id)}/risk-check`, {
    method: "POST",
    body: JSON.stringify(riskPayloadFromPlan(item)),
  });
  item.risk_state = normalizeRiskCheckState(result);
  item.risk_bucket = classifyBucket(item.risk_state);
  renderResult(result);
  renderBatchPlans();
  await refreshTables();
  setLocalStatus(listStatus, `${planId} AI 筛选完成`, "success");
  setLocalStatus(detailStatus, `${planId} AI 筛选完成`, "success");
}

function renderPlanDetail(item) {
  selectedPlanText.textContent = item.plan_id;
  mainImagePreview.src = item.competitor_main_image_url || "";
  document.querySelector("#detailTitle").textContent = item.competitor_title || item.product_name_draft || item.plan_id;
  document.querySelector("#detailAsin").textContent = item.competitor_asin || "-";
  document.querySelector("#detailBrand").textContent = item.competitor_brand || "-";
  document.querySelector("#detailCategory").textContent = item.competitor_category_tree || "-";
  document.querySelector("#detailSku").textContent = item.sku_draft || "-";
  document.querySelector("#detailName").textContent = item.product_name_draft || "-";
  document.querySelector("#detailPrice").textContent = `${item.our_listing_currency || ""} ${item.our_listing_price ?? "-"} / ${item.our_pcs_count || "-"}`.trim();
  const bullets = item.competitor_bullet_points || [];
  document.querySelector("#detailBullets").innerHTML = bullets.length ? bullets.map((text) => `<li>${escapeHtml(text)}</li>`).join("") : "<li>暂无商品描述</li>";
}

function clearDetail() {
  selectedPlanText.textContent = "尚未选择商品";
  mainImagePreview.removeAttribute("src");
  document.querySelector("#detailTitle").textContent = "从左侧列表选择商品";
  ["#detailAsin", "#detailBrand", "#detailCategory", "#detailSku", "#detailName", "#detailPrice"].forEach((selector) => {
    document.querySelector(selector).textContent = "-";
  });
  document.querySelector("#detailBullets").innerHTML = "<li>暂无商品描述</li>";
  setFormValue("plan_id", "");
  setFormValue("candidate_id", "");
  setFormValue("competitor_title", "");
  renderEmptyResult();
}

function setBatchBusy(isBusy) {
  batchRiskCheckBtn.disabled = isBusy;
}

function renderResult(data) {
  const compliance = data.compliance_result || "-";
  const ip = data.ip_risk_level || "-";
  const review = data.risk_review_status || "-";
  const allowed = data.listing_allowed === true ? "allowed" : data.listing_allowed === false ? "blocked" : "-";
  document.querySelector("#latestRiskCheckId").textContent = data.risk_check_id || data.latest_risk_check_id || "最新状态";
  setMetric("#complianceResult", compliance);
  setMetric("#ipRiskLevel", ip);
  setMetric("#reviewStatus", review);
  setMetric("#listingAllowed", allowed);
  renderTags(data.risk_tags || []);
  document.querySelector("#riskReason").textContent = data.risk_reason || "暂无风险原因";
  renderBlockReasons(data.listing_block_reasons || []);
  renderJson(data);
}

function renderEmptyResult() {
  document.querySelector("#latestRiskCheckId").textContent = "暂无记录";
  setMetric("#complianceResult", "-");
  setMetric("#ipRiskLevel", "-");
  setMetric("#reviewStatus", "-");
  setMetric("#listingAllowed", "-");
  renderTags([]);
  document.querySelector("#riskReason").textContent = "等待筛选。";
  renderBlockReasons([]);
  renderJson({});
}

function renderError(error) {
  setStatus(`错误：${error.message}`);
  setLocalStatus(toolbarStatus, error.message, "error");
  renderJson(error.body || { error: error.message, details: error.details || null });
}

function renderFatalError(error) {
  const message = error?.message || String(error);
  setStatus(`前端错误：${message}`);
  batchPlanRows.innerHTML = `<div class="empty-state error-state">前端错误：${escapeHtml(message)}</div>`;
  renderJson({ error: message, stack: error?.stack || null });
}

function setMetric(selector, value) {
  const element = document.querySelector(selector);
  element.textContent = value;
  element.className = "";
  element.classList.add("tag");
  const cls = String(value).replace(/[^a-z_]/gi, "").toLowerCase();
  if (cls) {
    element.classList.add(cls);
  }
}

function renderTags(tags) {
  const container = document.querySelector("#riskTags");
  container.innerHTML = tags.length ? tags.map((tag) => `<span class="tag">${escapeHtml(tag)}</span>`).join("") : '<span class="tag pass">暂无明显风险标签</span>';
}

function renderBlockReasons(reasons) {
  const container = document.querySelector("#blockReasons");
  container.innerHTML = reasons.length ? reasons.map((reason) => `<li>${escapeHtml(reason)}</li>`).join("") : "<li>无阻断原因</li>";
}

function renderStates(data) {
  document.querySelector("#riskStateCount").textContent = data.total;
  document.querySelector("#riskStateRows").innerHTML = data.items.length
    ? data.items
        .map(
          (item) => `
          <tr>
            <td><strong>${escapeHtml(item.plan_id)}</strong><small>${escapeHtml(item.candidate_id)}</small></td>
            <td>${badge(item.compliance_result)} ${badge(item.ip_risk_level)}</td>
            <td>${badge(item.risk_review_status)}<small>${escapeHtml(item.plan_status)}</small></td>
            <td>${badge(item.listing_allowed ? "allowed" : "blocked")}</td>
            <td>${escapeHtml(item.risk_reason || "-")}<small>${escapeHtml((item.listing_block_reasons || []).join("；"))}</small></td>
          </tr>`
        )
        .join("")
    : '<tr><td class="empty" colspan="5">当前批次暂无风险状态</td></tr>';
}

function renderChecks(data) {
  document.querySelector("#riskCheckCount").textContent = data.total;
  document.querySelector("#riskCheckRows").innerHTML = data.items.length
    ? data.items
        .map(
          (item) => `
          <tr>
            <td><strong>${escapeHtml(item.risk_check_id)}</strong><small>${escapeHtml(item.adapter_name)}</small></td>
            <td>${escapeHtml(item.plan_id)}<small>${escapeHtml(item.candidate_id)}</small></td>
            <td>${badge(item.compliance_result)} ${badge(item.ip_risk_level)}<small>${escapeHtml(item.risk_review_status)}</small></td>
            <td>${formatDate(item.created_at)}</td>
          </tr>`
        )
        .join("")
    : '<tr><td class="empty" colspan="4">当前批次暂无筛选历史</td></tr>';
}

function renderExceptions(data) {
  document.querySelector("#exceptionCount").textContent = data.total;
  document.querySelector("#exceptionRows").innerHTML = data.items.length
    ? data.items
        .map(
          (item) => `
          <tr>
            <td><strong>${escapeHtml(item.exception_pool)}</strong><small>${escapeHtml(item.exception_type)}</small></td>
            <td>${escapeHtml(item.related_object_id)}<small>${escapeHtml(item.related_object_type)}</small></td>
            <td>${badge(item.exception_level)}</td>
            <td>${escapeHtml(item.exception_reason || "-")}</td>
          </tr>`
        )
        .join("")
    : '<tr><td class="empty" colspan="4">当前批次暂无异常</td></tr>';
}

function renderJson(data) {
  jsonOutput.textContent = JSON.stringify(data, null, 2);
}

function setBusy(isBusy) {
  document.querySelector("#riskCheckBtn").disabled = isBusy;
}

function badge(value) {
  const safeValue = escapeHtml(value ?? "-");
  const cls = String(value ?? "").replace(/[^a-z_]/gi, "").toLowerCase();
  return `<span class="tag ${cls}">${safeValue}</span>`;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/`/g, "&#96;");
}

function formatDate(value) {
  if (!value) {
    return "-";
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? escapeHtml(value) : date.toLocaleString("zh-CN");
}

riskForm.addEventListener("submit", runRiskCheck);
approveBtn.addEventListener("click", () => reviewRisk("approved"));
rejectBtn.addEventListener("click", () => reviewRisk("rejected"));
batchSelect.addEventListener("focus", () => {
  if (!batchListLoaded) {
    loadBatchList().catch(renderError);
  }
});
batchSelect.addEventListener("change", () => {
  selectedBatchId = batchSelect.value.trim();
  batchPlans = [];
  selectedPlanId = "";
  renderBatchPlans();
  clearDetail();
  loadBatchCandidates().catch(renderError);
});
batchRiskCheckBtn.addEventListener("click", () => batchRiskCheck().catch(renderError));
document.querySelectorAll("[data-bucket]").forEach((button) =>
  button.addEventListener("click", () => {
    activeBucket = button.dataset.bucket;
    document.querySelectorAll("[data-bucket]").forEach((item) => item.classList.toggle("active", item === button));
    renderBatchPlans();
  })
);

async function initPage() {
  renderEmptyResult();
  if (currentBatchId()) {
    await loadBatchCandidates();
    loadBatchList().catch(renderError);
  } else {
    await loadBatchList();
    if (currentBatchId()) {
      await loadBatchCandidates();
      return;
    }
    await refreshTables();
  }
}

initPage().catch(renderError);
