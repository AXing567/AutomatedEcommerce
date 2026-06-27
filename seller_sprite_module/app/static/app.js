const statusText = document.querySelector("#statusText");
const form = document.querySelector("#selectionForm");
const refreshBtn = document.querySelector("#refreshBtn");
const searchInput = document.querySelector("#searchInput");
const filtersSection = document.querySelector("#sellerSpriteFiltersSection");
const filtersPanel = document.querySelector("#sellerSpriteFilters");
const toggleFiltersBtn = document.querySelector("#toggleFiltersBtn");
const toggleBatchHistoryBtn = document.querySelector("#toggleBatchHistoryBtn");
const batchHistoryPanel = document.querySelector("#batchHistoryPanel");
const batchRows = Array.from(document.querySelectorAll("[data-batch-row]"));
const batchPagination = document.querySelector("#batchPagination");
const batchPageText = document.querySelector("#batchPageText");
const batchPageIndicator = document.querySelector("#batchPageIndicator");
const prevBatchPageBtn = document.querySelector("#prevBatchPageBtn");
const nextBatchPageBtn = document.querySelector("#nextBatchPageBtn");
const copyBatchButtons = document.querySelectorAll(".copy-batch-id");
const batchPageSize = Number(batchPagination?.dataset.pageSize || 20);
let currentBatchPage = 1;

function setStatus(text) {
  statusText.textContent = text;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const body = await response.json();
  if (!body.success) {
    throw new Error(`${body.error.code}: ${body.error.message}`);
  }
  return body.data;
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitForTask(taskId) {
  for (let attempt = 0; attempt < 240; attempt += 1) {
    const task = await api(`/api/v1/seller-sprite/collection-tasks/${taskId}`);
    if (["success", "partial_success", "failed", "cancelled"].includes(task.task_status)) {
      return task;
    }
    setStatus(`采集中... 当前状态：${task.task_status}`);
    await delay(1500);
  }
  throw new Error("采集任务仍在运行，请稍后刷新查看任务历史");
}

function numberOrNull(value) {
  if (value === undefined || value === null || value === "") {
    return null;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function csvList(value) {
  return String(value || "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function checkedValues(name) {
  return Array.from(form.querySelectorAll(`input[name="${name}"]:checked`)).map((input) => input.value);
}

async function copyText(text) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const input = document.createElement("textarea");
  input.value = text;
  input.setAttribute("readonly", "");
  input.style.position = "fixed";
  input.style.opacity = "0";
  document.body.appendChild(input);
  input.select();
  document.execCommand("copy");
  input.remove();
}

function readForm() {
  const data = Object.fromEntries(new FormData(form).entries());
  const criteria = {
    monthly_sales_min: numberOrNull(data.monthly_sales_min),
    monthly_sales_max: numberOrNull(data.monthly_sales_max),
    monthly_revenue_min: numberOrNull(data.monthly_revenue_min),
    monthly_revenue_max: numberOrNull(data.monthly_revenue_max),
    sub_sales_min: numberOrNull(data.sub_sales_min),
    sub_sales_max: numberOrNull(data.sub_sales_max),
    monthly_sales_growth_rate_min: numberOrNull(data.monthly_sales_growth_rate_min),
    monthly_sales_growth_rate_max: numberOrNull(data.monthly_sales_growth_rate_max),
    price_min: numberOrNull(data.price_min),
    price_max: numberOrNull(data.price_max),
    qa_min: numberOrNull(data.qa_min),
    qa_max: numberOrNull(data.qa_max),
    review_count_min: numberOrNull(data.review_count_min),
    review_count_max: numberOrNull(data.review_count_max),
    rating_value_min: numberOrNull(data.rating_value_min),
    rating_value_max: numberOrNull(data.rating_value_max),
    return_rate_min: numberOrNull(data.return_rate_min),
    return_rate_max: numberOrNull(data.return_rate_max),
    gross_margin_min: numberOrNull(data.gross_margin_min),
    gross_margin_max: numberOrNull(data.gross_margin_max),
    fba_fee_min: numberOrNull(data.fba_fee_min),
    fba_fee_max: numberOrNull(data.fba_fee_max),
    lqs_min: numberOrNull(data.lqs_min),
    lqs_max: numberOrNull(data.lqs_max),
    variation_count_min: numberOrNull(data.variation_count_min),
    variation_count_max: numberOrNull(data.variation_count_max),
    package_weight_min_g: numberOrNull(data.package_weight_min_g),
    package_weight_max_g: numberOrNull(data.package_weight_max_g),
    package_size_tiers: checkedValues("package_size_tiers"),
    listing_age_months_max: numberOrNull(data.listing_age_months_max),
    bsr_rank_min: numberOrNull(data.bsr_rank_min),
    bsr_rank_max: numberOrNull(data.bsr_rank_max),
    sub_bsr_rank_min: numberOrNull(data.sub_bsr_rank_min),
    sub_bsr_rank_max: numberOrNull(data.sub_bsr_rank_max),
    bsr_growth_value_min: numberOrNull(data.bsr_growth_value_min),
    bsr_growth_value_max: numberOrNull(data.bsr_growth_value_max),
    bsr_growth_rate_min: numberOrNull(data.bsr_growth_rate_min),
    bsr_growth_rate_max: numberOrNull(data.bsr_growth_rate_max),
    seller_count_min: numberOrNull(data.seller_count_min),
    seller_count_max: numberOrNull(data.seller_count_max),
    seller_locations: csvList(data.seller_locations),
    include_brands: csvList(data.include_brands),
    exclude_brands: csvList(data.exclude_brands),
    include_sellers: csvList(data.include_sellers),
    exclude_sellers: csvList(data.exclude_sellers),
    exclude_keywords: csvList(data.exclude_keywords),
    include_keywords: csvList(data.include_keywords),
    keyword_match_type: data.keyword_match_type || "fuzzy",
    fulfillment_types: checkedValues("fulfillment_types"),
    main_image_video: data.main_image_video || "any",
    product_tags: checkedValues("product_tags"),
    low_price_product: Boolean(data.low_price_product),
    missing_values_pass: Boolean(data.missing_values_pass),
  };
  return {
    mode: "real",
    site_code: data.site_code,
    store_name: data.store_name,
    brand_name: data.brand_name,
    owner_name: data.owner_name,
    owner_initials: data.owner_initials,
    keyword_or_node: data.keyword_or_node,
    market_id: data.market_id,
    table: "bsr_sales_nearly",
    month: "210001",
    page_count: Number(data.page_count || 2),
    page_size: Number(data.page_size || 50),
    top_n: Number(data.page_count || 2) * Number(data.page_size || 50),
    select_index: 0,
    credential_file: null,
    force_login: false,
    criteria,
  };
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = readForm();
  try {
    setStatus("创建批次...");
    const batch = await api("/api/v1/batches", {
      method: "POST",
      body: JSON.stringify({
        site_code: data.site_code,
        store_name: data.store_name,
        brand_name: data.brand_name,
        owner_name: data.owner_name,
        owner_initials: data.owner_initials,
        selection_criteria: {
          user_site_code: data.site_code,
          sellersprite_market_id: data.market_id,
          keyword_or_node: data.keyword_or_node,
          mode: data.mode,
          page_count: data.page_count,
          page_size: data.page_size,
          top_n: data.top_n,
          criteria: data.criteria,
        },
      }),
    });
    setStatus("正在登录卖家精灵并采集真实数据...");
    const task = await api(`/api/v1/batches/${batch.batch_id}/seller-sprite-collection-tasks`, {
      method: "POST",
      body: JSON.stringify({
        operator: data.owner_name,
        mode: data.mode,
        keyword_or_node: data.keyword_or_node,
        market_id: data.market_id,
        table: data.table,
        month: data.month,
        page_count: data.page_count,
        page_size: data.page_size,
        top_n: data.top_n,
        select_index: data.select_index,
        credential_file: data.credential_file,
        force_login: data.force_login,
        criteria: data.criteria,
      }),
    });
    const finishedTask = await waitForTask(task.integration_task_id);
    if (finishedTask.task_status === "success" || finishedTask.task_status === "partial_success") {
      const saved = finishedTask.response_payload?.saved_count ?? 0;
      const raw = finishedTask.response_payload?.raw_count ?? 0;
      setStatus(`真实采集完成：原始 ${raw}，筛选后 ${saved}`);
    } else {
      setStatus(`采集失败：${finishedTask.error_message || "请查看任务历史"}`);
    }
    location.reload();
  } catch (error) {
    setStatus(error.message);
  }
});

refreshBtn.addEventListener("click", () => location.reload());

function setFiltersCollapsed(isCollapsed) {
  if (!toggleFiltersBtn || !filtersSection || !filtersPanel) {
    return;
  }
  filtersSection.classList.toggle("is-collapsed", isCollapsed);
  filtersPanel.hidden = isCollapsed;
  toggleFiltersBtn.textContent = isCollapsed ? "展开指标" : "收起指标";
  toggleFiltersBtn.setAttribute("aria-expanded", String(!isCollapsed));
}

function setBatchHistoryOpen(isOpen) {
  if (!toggleBatchHistoryBtn || !batchHistoryPanel) {
    return;
  }
  batchHistoryPanel.hidden = !isOpen;
  toggleBatchHistoryBtn.textContent = isOpen ? "收起历史批次" : "查看历史批次";
  toggleBatchHistoryBtn.setAttribute("aria-expanded", String(isOpen));
}

function renderBatchPage() {
  if (!batchRows.length || !batchPagination || !batchPageIndicator) {
    return;
  }
  const totalPages = Math.max(1, Math.ceil(batchRows.length / batchPageSize));
  currentBatchPage = Math.min(Math.max(1, currentBatchPage), totalPages);
  const start = (currentBatchPage - 1) * batchPageSize;
  const end = start + batchPageSize;
  batchRows.forEach((row, index) => {
    row.hidden = index < start || index >= end;
  });
  batchPageIndicator.textContent = `第 ${currentBatchPage} / ${totalPages} 页`;
  if (batchPageText) {
    batchPageText.textContent = `共 ${batchRows.length} 个批次，每页 ${batchPageSize} 条`;
  }
  if (prevBatchPageBtn) {
    prevBatchPageBtn.disabled = currentBatchPage <= 1;
  }
  if (nextBatchPageBtn) {
    nextBatchPageBtn.disabled = currentBatchPage >= totalPages;
  }
  batchPagination.hidden = batchRows.length <= batchPageSize;
}

setFiltersCollapsed(true);
renderBatchPage();

if (toggleFiltersBtn && filtersSection && filtersPanel) {
  toggleFiltersBtn.addEventListener("click", () => {
    setFiltersCollapsed(!filtersPanel.hidden);
  });
}

if (toggleBatchHistoryBtn && batchHistoryPanel) {
  toggleBatchHistoryBtn.addEventListener("click", () => {
    setBatchHistoryOpen(batchHistoryPanel.hidden);
  });
}

if (prevBatchPageBtn) {
  prevBatchPageBtn.addEventListener("click", () => {
    currentBatchPage -= 1;
    renderBatchPage();
  });
}

if (nextBatchPageBtn) {
  nextBatchPageBtn.addEventListener("click", () => {
    currentBatchPage += 1;
    renderBatchPage();
  });
}

copyBatchButtons.forEach((button) => {
  button.addEventListener("click", async () => {
    const batchId = button.dataset.copy;
    if (!batchId) {
      return;
    }
    const originalText = button.textContent;
    try {
      await copyText(batchId);
      button.textContent = "已复制";
      setStatus(`已复制批次ID：${batchId}`);
    } catch (error) {
      button.textContent = "复制失败";
      setStatus(`复制失败：${error.message}`);
    } finally {
      window.setTimeout(() => {
        button.textContent = originalText;
      }, 1600);
    }
  });
});

searchInput.addEventListener("input", () => {
  const q = searchInput.value.trim().toLowerCase();
  document.querySelectorAll("#candidateTable tbody tr").forEach((row) => {
    row.style.display = row.innerText.toLowerCase().includes(q) ? "" : "none";
  });
});
