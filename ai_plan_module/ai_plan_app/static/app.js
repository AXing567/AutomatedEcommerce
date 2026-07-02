const batchSelect = document.querySelector("#batchSelect");
const batchIdInput = document.querySelector("#batchIdInput");
const candidateIdInput = document.querySelector("#candidateIdInput");
const operatorInput = document.querySelector("#operatorInput");
const candidateRows = document.querySelector("#candidateRows");
const candidatePreview = document.querySelector("#candidatePreview");
const toggleCandidatesBtn = document.querySelector("#toggleCandidatesBtn");
const candidateCount = document.querySelector("#candidateCount");
const batchSummary = document.querySelector("#batchSummary");
const generateOneBtn = document.querySelector("#generateOneBtn");
const generateBatchBtn = document.querySelector("#generateBatchBtn");
const loadBatchesBtn = document.querySelector("#loadBatchesBtn");
const planRows = document.querySelector("#planRows");
const planCount = document.querySelector("#planCount");
const batchStatus = document.querySelector("#batchStatus");
const candidateStatus = document.querySelector("#candidateStatus");
const generateOneStatus = document.querySelector("#generateOneStatus");
const generateBatchStatus = document.querySelector("#generateBatchStatus");
const generateSelectedBtn = document.querySelector("#generateSelectedBtn");
const generateSelectedStatus = document.querySelector("#generateSelectedStatus");
const selectedCandidateSummary = document.querySelector("#selectedCandidateSummary");
const selectAllCandidates = document.querySelector("#selectAllCandidates");
const selectedCandidateIds = new Set();
let candidateSelectionBusy = false;

function setInlineStatus(element, state, text) {
  if (!element) return;
  element.className = `inline-status ${state}`;
  element.textContent = text || "";
}

function setRowStatus(planId, state, text) {
  const status = findRowStatus(planId);
  if (!status) return;
  status.className = `row-status ${state}`;
  status.textContent = text || "";
}

function findRowStatus(planId) {
  return Array.from(planRows.querySelectorAll(".row-status")).find((status) => status.dataset.rowStatus === planId);
}

function setRowBusy(planId, isBusy) {
  const row = planRows.querySelector(`tr[data-plan-id="${cssEscape(planId)}"]`);
  if (!row) return;
  row.querySelectorAll("button[data-action]").forEach((button) => {
    button.disabled = isBusy;
  });
}

function cssEscape(value) {
  if (window.CSS?.escape) return window.CSS.escape(value);
  return String(value).replace(/["\\]/g, "\\$&");
}

function visibleCandidateIds() {
  return Array.from(candidateRows.querySelectorAll(".candidate-checkbox"))
    .map((input) => input.dataset.candidateId)
    .filter(Boolean);
}

function clearCandidateSelection() {
  selectedCandidateIds.clear();
  candidateRows.querySelectorAll(".candidate-checkbox").forEach((input) => {
    input.checked = false;
  });
  updateSelectedCandidateUi();
}

function updateSelectedCandidateUi() {
  const selectedCount = selectedCandidateIds.size;
  const visibleIds = visibleCandidateIds();
  const selectedVisibleCount = visibleIds.filter((candidateId) => selectedCandidateIds.has(candidateId)).length;

  if (selectedCandidateSummary) {
    selectedCandidateSummary.textContent = `已选择 ${formatInt(selectedCount)} 个候选品`;
  }
  if (generateSelectedBtn) {
    generateSelectedBtn.disabled = candidateSelectionBusy || selectedCount === 0;
  }
  if (selectAllCandidates) {
    selectAllCandidates.checked = visibleIds.length > 0 && selectedVisibleCount === visibleIds.length;
    selectAllCandidates.indeterminate = selectedVisibleCount > 0 && selectedVisibleCount < visibleIds.length;
    selectAllCandidates.disabled = candidateSelectionBusy || visibleIds.length === 0;
  }
}

function setCandidateSelectionBusy(isBusy) {
  candidateSelectionBusy = isBusy;
  candidateRows.querySelectorAll(".candidate-checkbox").forEach((input) => {
    input.disabled = isBusy;
  });
  updateSelectedCandidateUi();
}

function setCandidateRowStatus(candidateId, state, text) {
  const status = candidateRows.querySelector(`[data-candidate-result="${cssEscape(candidateId)}"]`);
  if (!status) return;
  status.className = `candidate-row-status ${state}`;
  status.textContent = text || "";
}

function clearCandidateRowStatuses(candidateIds = visibleCandidateIds()) {
  candidateIds.forEach((candidateId) => setCandidateRowStatus(candidateId, "idle", ""));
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
  if (!response.ok) {
    throw new Error(formatApiError(body.error || {}, response.status, response.statusText));
  }
  if (!body.success) {
    throw new Error(formatApiError(body.error || {}, "ERROR", "请求失败"));
  }
  return body.data;
}

async function loadBatches({ keepCurrent = true } = {}) {
  const currentBatchId = keepCurrent ? batchIdInput.value.trim() : "";
  setInlineStatus(batchStatus, "loading", "读取卖家精灵批次...");
  try {
    const data = await api("/api/v1/upstream/batches?page=1&page_size=20&sort_by=id&sort_order=desc&has_candidates=true");
    renderBatchOptions(data.items || [], currentBatchId);
    setInlineStatus(batchStatus, data.items?.length ? "success" : "idle", data.items?.length ? "批次读取完成" : "暂无可用批次");
  } catch (error) {
    setInlineStatus(batchStatus, "error", error.message);
  }
}

function renderBatchOptions(batches, preferredBatchId) {
  batchSelect.innerHTML = "";
  if (!batches.length) {
    batchSelect.insertAdjacentHTML("beforeend", '<option value="">暂无有候选品的批次</option>');
    batchIdInput.value = "";
    batchSummary.textContent = "暂无可用批次";
    renderEmptyPlans("暂无可用批次");
    syncSelectedBatchUrl("");
    return;
  }
  batches.forEach((batch) => {
    const option = document.createElement("option");
    option.value = batch.batch_id;
    option.textContent = formatBatchOption(batch);
    option.dataset.batch = JSON.stringify(batch);
    batchSelect.appendChild(option);
  });
  const selectedBatch = batches.find((batch) => batch.batch_id === preferredBatchId) || batches[0];
  selectBatch(selectedBatch);
}

function selectBatch(batch) {
  batchSelect.value = batch.batch_id;
  batchIdInput.value = batch.batch_id;
  candidateIdInput.value = "";
  candidateRows.innerHTML = "";
  clearCandidateSelection();
  clearCandidateRowStatuses();
  candidateCount.textContent = `${formatInt(batch.candidate_count)} 个候选品，点击预览后读取`;
  hideCandidatePreview();
  setInlineStatus(candidateStatus, "idle", "等待预览");
  setInlineStatus(generateSelectedStatus, "idle", "等待选择候选品");
  batchSummary.textContent = [
    batch.batch_id,
    batch.site_code,
    batch.store_name,
    `负责人 ${batch.owner_name || "-"}`,
    `${formatInt(batch.candidate_count)} 个候选品`,
    batch.batch_status || "",
  ]
    .filter(Boolean)
    .join("｜");
  syncSelectedBatchUrl(batch.batch_id);
  loadProductPlans(batch.batch_id, { statusElement: batchStatus }).catch((error) => setInlineStatus(batchStatus, "error", error.message));
}

function selectedBatchFromOption() {
  const option = batchSelect.selectedOptions[0];
  if (!option?.dataset.batch) return null;
  try {
    return JSON.parse(option.dataset.batch);
  } catch (_error) {
    return null;
  }
}

function formatBatchOption(batch) {
  return `${batch.batch_id}｜${batch.site_code || "-"}｜${batch.store_name || "-"}｜${batch.owner_name || "-"}｜${formatInt(batch.candidate_count)}个候选品`;
}

function syncSelectedBatchUrl(batchId) {
  const url = new URL(window.location.href);
  if (batchId) {
    url.searchParams.set("batch_id", batchId);
  } else {
    url.searchParams.delete("batch_id");
  }
  window.history.replaceState({}, "", url);
}

async function loadProductPlans(batchId = batchIdInput.value.trim(), { statusElement = null } = {}) {
  if (!batchId) {
    renderEmptyPlans("请先选择批次");
    return;
  }
  if (statusElement) setInlineStatus(statusElement, "loading", "读取当前批次方案...");
  const data = await api(`/api/v1/product-plans?batch_id=${encodeURIComponent(batchId)}&page=1&page_size=100&sort_by=id&sort_order=desc`);
  renderPlanRows(data.items || [], data.total || 0, batchId);
  if (statusElement) setInlineStatus(statusElement, "success", `方案读取完成：当前批次 ${formatInt(data.total || 0)} 条`);
}

function renderEmptyPlans(message) {
  planCount.textContent = "0";
  planRows.innerHTML = `
    <tr>
      <td class="empty-row" colspan="7">${escapeHtml(message)}</td>
    </tr>`;
}

function renderPlanRows(plans, total, batchId) {
  const approvedCount = plans.filter((plan) => plan.plan_status === "manual_approved").length;
  planCount.textContent = `当前批次 ${formatInt(total)} 条｜已人工通过 ${formatInt(approvedCount)} 条`;
  if (!plans.length) {
    renderEmptyPlans(`当前批次 ${batchId} 暂无方案`);
    return;
  }
  planRows.innerHTML = plans.map((plan) => `
    <tr data-plan-id="${escapeAttr(plan.plan_id)}" class="${plan.plan_status === "manual_approved" ? "approved-row" : ""}">
      <td>
        <strong>${escapeHtml(plan.plan_id)}</strong>
        <small>ASIN ${escapeHtml(plan.competitor_asin || "-")}</small>
        <small>${escapeHtml(plan.candidate_id || "-")}</small>
      </td>
      <td>
        <strong>${escapeHtml(plan.our_listing_currency || "")} ${formatPrice(plan.our_listing_price)}</strong>
        <small>我们的数量 ${escapeHtml(plan.our_pcs_count || "-")}</small>
        <small>竞品原价 ${escapeHtml(plan.competitor_original_currency || plan.source_asin_currency || "")} ${formatPrice(plan.competitor_original_price ?? plan.source_asin_price)}</small>
        <small>竞品原数量 ${escapeHtml(plan.competitor_original_pcs_count || plan.source_asin_pcs_count || plan.competitor_pcs_count || "-")}</small>
      </td>
      <td>
        <strong>${escapeHtml(plan.sku_draft || "-")}</strong>
        <small>${escapeHtml(plan.product_name_draft || "-")}</small>
      </td>
      <td>
        ${renderTag("采", plan.estimated_purchase_price_tag)}
        ${renderTag("重", plan.estimated_weight_tag)}
        ${renderTag("体", plan.estimated_volume_tag)}
      </td>
      <td class="reason-cell">
        <small><b>推荐</b>${escapeHtml(plan.ai_recommendation_reason || plan.ai_recommend_reason || "-")}</small>
        <small><b>风险</b>${escapeHtml(plan.ai_risk_reason || plan.ai_risk_note || "-")}</small>
      </td>
      <td>
        <span class="status-pill ${statusClass(plan.plan_status)}">${escapeHtml(statusLabel(plan.plan_status))}</span>
        ${plan.plan_status === "manual_approved" ? '<small class="next-round-note">可被下一轮模块读取</small>' : ''}
      </td>
      <td>${renderPlanActions(plan)}</td>
    </tr>`).join("");
}

function renderTag(label, value) {
  const tag = value || "-";
  return `<span class="tag ${escapeAttr(tag)}">${escapeHtml(label)} ${escapeHtml(tag)}</span>`;
}

function renderPlanActions(plan) {
  const status = `<div class="row-status idle" data-row-status="${escapeAttr(plan.plan_id)}" aria-live="polite"></div>`;
  if (plan.plan_status === "manual_approved") {
    return `
      <div class="row-action-panel">
        <div class="approved-note">
          <strong>已人工通过</strong>
          <small>已进入下一轮池</small>
        </div>
        <div class="row-actions compact-actions">
          <button class="small secondary" type="button" data-action="retry" data-plan-id="${escapeAttr(plan.plan_id)}">重试</button>
          <button class="small danger" type="button" data-action="delete" data-plan-id="${escapeAttr(plan.plan_id)}">删除</button>
        </div>
        ${status}
      </div>`;
  }
  return `
    <div class="row-action-panel">
      <div class="row-actions">
        <button class="small success" type="button" data-action="approve" data-plan-id="${escapeAttr(plan.plan_id)}">人工通过</button>
        <button class="small secondary" type="button" data-action="retry" data-plan-id="${escapeAttr(plan.plan_id)}">重试</button>
        <button class="small danger" type="button" data-action="delete" data-plan-id="${escapeAttr(plan.plan_id)}">删除</button>
      </div>
      ${status}
    </div>`;
}

function statusClass(status) {
  if (status === "manual_approved") return "approved";
  if (status === "ai_rejected" || status === "manual_rejected") return "rejected";
  if (status === "ai_passed") return "passed";
  return "";
}

function statusLabel(status) {
  const labels = {
    ai_passed: "AI通过，待人工确认",
    ai_rejected: "AI建议拒绝",
    manual_approved: "已人工通过",
    manual_rejected: "人工拒绝",
    ai_failed: "AI生成失败",
  };
  return labels[status] || status || "-";
}

function actionPayload(defaultReason) {
  return {
    operator: operatorInput.value || "system",
    reason: defaultReason,
  };
}

async function approvePlan(planId) {
  setRowBusy(planId, true);
  setRowStatus(planId, "loading", "正在标记人工通过...");
  try {
    await api(`/api/v1/product-plans/${encodeURIComponent(planId)}/approve`, {
      method: "POST",
      body: JSON.stringify(actionPayload("人工确认进入下一轮")),
    });
    await loadProductPlans();
    setRowStatus(planId, "success", "已人工通过，可进入下一轮");
  } catch (error) {
    setRowStatus(planId, "error", error.message);
  } finally {
    setRowBusy(planId, false);
  }
}

async function retryPlan(planId) {
  setRowBusy(planId, true);
  setRowStatus(planId, "loading", "正在重试生成方案...");
  try {
    const result = await api(`/api/v1/product-plans/${encodeURIComponent(planId)}/retry`, {
      method: "POST",
      body: JSON.stringify({
        ...actionPayload("人工重试生成方案"),
        prompt_version: currentPromptVersion(),
        adapter_mode: "auto",
        regenerate: true,
      }),
    });
    await loadProductPlans(result.batch_id || batchIdInput.value.trim());
    const message = `重试完成：新增 ${formatInt(result.plans?.length || 0)} 条方案`;
    setRowStatus(planId, "success", message);
    if (!findRowStatus(planId)) setInlineStatus(generateOneStatus, "success", message);
  } catch (error) {
    setRowStatus(planId, "error", error.message);
  } finally {
    setRowBusy(planId, false);
  }
}

async function deletePlan(planId) {
  const confirmed = window.confirm(`删除方案 ${planId}？删除后当前结果列表不再显示。`);
  if (!confirmed) return;
  setRowBusy(planId, true);
  setRowStatus(planId, "loading", "正在删除...");
  try {
    await api(`/api/v1/product-plans/${encodeURIComponent(planId)}`, {
      method: "DELETE",
      body: JSON.stringify(actionPayload("人工删除方案结果")),
    });
    setRowStatus(planId, "success", "已删除，正在刷新列表");
    await wait(550);
    await loadProductPlans();
  } catch (error) {
    setRowStatus(planId, "error", error.message);
  } finally {
    setRowBusy(planId, false);
  }
}

async function loadCandidates() {
  const batchId = batchIdInput.value.trim();
  if (!batchId) {
    setInlineStatus(candidateStatus, "error", "请先选择卖家精灵批次");
    return;
  }
  setInlineStatus(candidateStatus, "loading", "读取上游候选品...");
  try {
    const data = await api(
      `/api/v1/upstream/candidates?batch_id=${encodeURIComponent(batchId)}&page=1&page_size=50&sort_by=id&sort_order=asc`
    );
    showCandidatePreview();
    clearCandidateSelection();
    clearCandidateRowStatuses();
    candidateCount.textContent = `共 ${formatInt(data.total)} 个，当前预览 ${formatInt(data.items.length)} 个`;
    candidateRows.innerHTML = data.items
      .map(
        (item) => `
      <tr data-candidate-row="${escapeAttr(item.candidate_id)}">
        <td class="select-column">
          <input class="candidate-checkbox" type="checkbox" data-candidate-id="${escapeAttr(item.candidate_id)}" aria-label="选择 ${escapeAttr(item.candidate_id)}" />
        </td>
        <td>
          <div class="product">
            <img src="${escapeAttr(item.competitor_main_image_url || "/static/placeholder.svg")}" alt="" />
            <div>
              <a href="${escapeAttr(item.competitor_url || "#")}" target="_blank">${escapeHtml(item.competitor_asin)}</a>
              <p>${escapeHtml(item.competitor_title || "")}</p>
              <small>${escapeHtml(item.competitor_brand || "-")}</small>
              <small>${escapeHtml(item.candidate_id)}</small>
            </div>
          </div>
        </td>
        <td>
          <strong>${escapeHtml(item.competitor_currency || "")} ${formatPrice(item.competitor_price)}</strong>
        </td>
        <td>
          <strong>${formatInt(item.monthly_sales)}</strong>
          <small>${formatPrice(item.monthly_revenue)}</small>
        </td>
        <td>
          <strong>${formatPercent(item.monthly_sales_growth_rate)}</strong>
          <small>月销量增长率</small>
        </td>
        <td>
          <strong>${formatInt(item.competitor_bsr_rank)}</strong>
          <small>增长数 ${formatNumber(item.competitor_bsr_growth_value)}</small>
          <small>增长率 ${formatPercent(item.competitor_bsr_growth_rate)}</small>
        </td>
        <td>
          <strong>变体 ${formatInt(item.variation_count)}</strong>
          <small>重量 ${formatWeight(item.package_weight_g)}</small>
          <small>上架 ${escapeHtml(item.listing_date || "-")}</small>
        </td>
        <td>
          <strong>${formatNumber(item.rating)}</strong>
          <small>${formatInt(item.review_count)}</small>
        </td>
        <td>
          <span>${escapeHtml(item.competitor_category_tree || "-")}</span>
          <small>${escapeHtml(item.seller_name || "-")}</small>
        </td>
        <td>
          <button class="secondary" type="button" data-candidate-id="${escapeAttr(item.candidate_id)}">选择</button>
          <small>${escapeHtml(item.source_platform || "")}</small>
          <small class="status-pill compact">${escapeHtml(item.candidate_status || "")}</small>
          <small class="candidate-row-status idle" data-candidate-result="${escapeAttr(item.candidate_id)}" aria-live="polite"></small>
        </td>
      </tr>`
      )
      .join("");
    candidateRows.querySelectorAll(".candidate-checkbox").forEach((input) => {
      input.addEventListener("change", () => {
        const candidateId = input.dataset.candidateId;
        if (!candidateId) return;
        const row = input.closest("tr");
        if (input.checked) {
          selectedCandidateIds.add(candidateId);
          row?.classList.add("selected-candidate-row");
        } else {
          selectedCandidateIds.delete(candidateId);
          row?.classList.remove("selected-candidate-row");
        }
        updateSelectedCandidateUi();
      });
    });
    candidateRows.querySelectorAll("button[data-candidate-id]").forEach((button) => {
      button.addEventListener("click", () => {
        candidateIdInput.value = button.dataset.candidateId;
        setInlineStatus(candidateStatus, "success", `已选择 ${button.dataset.candidateId}`);
      });
    });
    updateSelectedCandidateUi();
    setInlineStatus(candidateStatus, "success", "候选品读取完成");
  } catch (error) {
    setInlineStatus(candidateStatus, "error", error.message);
  }
}

async function selectFirstCandidateForCurrentBatch(statusElement) {
  const batchId = batchIdInput.value.trim();
  if (!batchId) {
    throw new Error("请先选择卖家精灵批次");
  }
  setInlineStatus(statusElement, "loading", "未选择候选品，正在自动选择当前批次第一条...");
  const data = await api(
    `/api/v1/upstream/candidates?batch_id=${encodeURIComponent(batchId)}&page=1&page_size=1&sort_by=id&sort_order=asc`
  );
  const candidate = data.items?.[0];
  if (!candidate) {
    throw new Error("当前批次没有可生成方案的候选品");
  }
  candidateIdInput.value = candidate.candidate_id;
  setInlineStatus(statusElement, "success", `已自动选择 ${candidate.candidate_id}`);
  return candidate.candidate_id;
}

async function generateOne() {
  setGenerating(true);
  try {
    let candidateId = candidateIdInput.value.trim();
    if (!candidateId) {
      candidateId = await selectFirstCandidateForCurrentBatch(generateOneStatus);
    }
    setInlineStatus(generateOneStatus, "loading", "AI 正在生成单品方案...");
    const result = await api(`/api/v1/candidates/${encodeURIComponent(candidateId)}/generate-plans`, {
      method: "POST",
      body: JSON.stringify({ operator: operatorInput.value || "system", prompt_version: currentPromptVersion() }),
    });
    await loadProductPlans(result.batch_id || batchIdInput.value.trim());
    setInlineStatus(generateOneStatus, "success", `生成完成：${formatInt(result.plans?.length || 0)} 条方案`);
  } catch (error) {
    setInlineStatus(generateOneStatus, "error", error.message);
  } finally {
    setGenerating(false);
  }
}

async function generateBatch() {
  const batchId = batchIdInput.value.trim();
  if (!batchId) {
    setInlineStatus(generateBatchStatus, "error", "请先选择卖家精灵批次");
    return;
  }
  setGenerating(true);
  try {
    setInlineStatus(generateBatchStatus, "loading", "AI 正在批量生成方案...");
    const result = await api(`/api/v1/batches/${encodeURIComponent(batchId)}/generate-plans`, {
      method: "POST",
      body: JSON.stringify({ operator: operatorInput.value || "system", prompt_version: currentPromptVersion(), max_candidates: 20 }),
    });
    await loadProductPlans(batchId);
    setInlineStatus(generateBatchStatus, "success", `批量完成：处理 ${formatInt(result.processed_count)}，创建 ${formatInt(result.created_count)}`);
  } catch (error) {
    setInlineStatus(generateBatchStatus, "error", error.message);
  } finally {
    setGenerating(false);
  }
}

async function generateSelectedCandidates() {
  const batchId = batchIdInput.value.trim();
  const candidateIds = Array.from(selectedCandidateIds);
  if (!batchId) {
    setInlineStatus(generateSelectedStatus, "error", "请先选择批次");
    return;
  }
  if (!candidateIds.length) {
    setInlineStatus(generateSelectedStatus, "error", "请先勾选候选品");
    return;
  }

  setGenerating(true);
  setCandidateSelectionBusy(true);
  clearCandidateRowStatuses(candidateIds);
  candidateIds.forEach((candidateId) => setCandidateRowStatus(candidateId, "loading", "等待 AI 生成"));
  setInlineStatus(generateSelectedStatus, "loading", `AI 正在生成已选 ${formatInt(candidateIds.length)} 个候选品...`);
  try {
    const result = await api(`/api/v1/batches/${encodeURIComponent(batchId)}/generate-selected-plans`, {
      method: "POST",
      body: JSON.stringify({
        candidate_ids: candidateIds,
        operator: operatorInput.value || "system",
        prompt_version: currentPromptVersion(),
        adapter_mode: "auto",
        regenerate: true,
      }),
    });
    await loadProductPlans(batchId);

    const errorByCandidate = new Map((result.errors || []).map((error) => [error.candidate_id, error]));
    const planCountByCandidate = new Map();
    (result.plans || []).forEach((plan) => {
      const candidateId = plan.candidate_id;
      if (!candidateId) return;
      planCountByCandidate.set(candidateId, (planCountByCandidate.get(candidateId) || 0) + 1);
    });
    candidateIds.forEach((candidateId) => {
      const error = errorByCandidate.get(candidateId);
      if (error) {
        setCandidateRowStatus(candidateId, "error", error.message || error.error_code || "生成失败");
        return;
      }
      const createdCount = planCountByCandidate.get(candidateId) || 0;
      setCandidateRowStatus(candidateId, createdCount ? "success" : "idle", createdCount ? `已生成 ${formatInt(createdCount)} 条方案` : "完成，未生成方案");
    });

    const failedCount = result.errors?.length || 0;
    const summary = `完成：处理 ${formatInt(result.processed_count)}，创建 ${formatInt(result.created_count)}，失败 ${formatInt(failedCount)}`;
    setInlineStatus(generateSelectedStatus, failedCount ? "error" : "success", summary);
  } catch (error) {
    candidateIds.forEach((candidateId) => setCandidateRowStatus(candidateId, "error", "批量生成失败"));
    setInlineStatus(generateSelectedStatus, "error", error.message);
  } finally {
    setCandidateSelectionBusy(false);
    setGenerating(false);
  }
}

function showCandidatePreview() {
  candidatePreview.classList.remove("is-hidden");
  toggleCandidatesBtn.textContent = "收起预览";
}

function hideCandidatePreview() {
  candidatePreview.classList.add("is-hidden");
  toggleCandidatesBtn.textContent = "预览候选品";
}

async function toggleCandidatePreview() {
  if (!candidatePreview.classList.contains("is-hidden")) {
    hideCandidatePreview();
    setInlineStatus(candidateStatus, "idle", "预览已收起");
    return;
  }
  if (candidateRows.children.length > 0) {
    showCandidatePreview();
    setInlineStatus(candidateStatus, "success", "候选品预览已展开");
    return;
  }
  await loadCandidates();
}

function formatApiError(error, fallbackCode, fallbackMessage) {
  const code = error.code || fallbackCode;
  const details = error.details || {};
  const detailText = details.reason || details.error || details.message || details.body || "";
  return detailText ? `${code}: ${error.message || fallbackMessage}｜${detailText}` : `${code}: ${error.message || fallbackMessage}`;
}

function currentPromptVersion() {
  return "jingpu_ai_plan_v1";
}

function setGenerating(isGenerating) {
  generateOneBtn.disabled = isGenerating;
  generateBatchBtn.disabled = isGenerating;
  if (isGenerating) {
    generateSelectedBtn.disabled = true;
  } else {
    updateSelectedCandidateUi();
  }
}

function wait(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/`/g, "&#96;");
}

function formatInt(value) {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  return Number.isFinite(number) ? Math.round(number).toLocaleString("zh-CN") : escapeHtml(value);
}

function formatNumber(value) {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  return Number.isFinite(number) ? number.toLocaleString("zh-CN", { maximumFractionDigits: 2 }) : escapeHtml(value);
}

function formatPrice(value) {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  return Number.isFinite(number) ? number.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : escapeHtml(value);
}

function formatPercent(value) {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  return Number.isFinite(number) ? `${number.toFixed(2)}%` : escapeHtml(value);
}

function formatWeight(value) {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  return Number.isFinite(number) ? `${number.toFixed(1)} g` : escapeHtml(value);
}

planRows.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const planId = button.dataset.planId;
  const action = button.dataset.action;
  if (action === "approve") approvePlan(planId);
  if (action === "retry") retryPlan(planId);
  if (action === "delete") deletePlan(planId);
});

loadBatchesBtn.addEventListener("click", () => loadBatches({ keepCurrent: false }));
toggleCandidatesBtn.addEventListener("click", () => toggleCandidatePreview());
batchSelect.addEventListener("change", () => {
  const batch = selectedBatchFromOption();
  if (!batch) {
    batchIdInput.value = "";
    batchSummary.textContent = "请选择批次";
    renderEmptyPlans("请选择批次");
    syncSelectedBatchUrl("");
    candidateRows.innerHTML = "";
    clearCandidateSelection();
    setInlineStatus(batchStatus, "idle", "请选择批次");
    setInlineStatus(generateSelectedStatus, "idle", "等待选择候选品");
    return;
  }
  setInlineStatus(batchStatus, "loading", `正在切换 ${batch.batch_id}...`);
  selectBatch(batch);
});
generateOneBtn.addEventListener("click", () => generateOne());
generateBatchBtn.addEventListener("click", () => generateBatch());
generateSelectedBtn.addEventListener("click", () => generateSelectedCandidates());
selectAllCandidates.addEventListener("change", () => {
  const checked = selectAllCandidates.checked;
  candidateRows.querySelectorAll(".candidate-checkbox").forEach((input) => {
    const candidateId = input.dataset.candidateId;
    if (!candidateId) return;
    input.checked = checked;
    input.closest("tr")?.classList.toggle("selected-candidate-row", checked);
    if (checked) {
      selectedCandidateIds.add(candidateId);
    } else {
      selectedCandidateIds.delete(candidateId);
    }
  });
  updateSelectedCandidateUi();
  setInlineStatus(generateSelectedStatus, selectedCandidateIds.size ? "idle" : "idle", selectedCandidateIds.size ? `已选择 ${formatInt(selectedCandidateIds.size)} 个候选品` : "等待选择候选品");
});
loadBatches();
