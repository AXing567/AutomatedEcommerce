from __future__ import annotations

import hashlib
import http.cookiejar
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.schemas import CandidateInput, SelectionCriteria


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SELLERSPRITE_BASE = "https://www.sellersprite.com"
DEFAULT_CREDENTIAL_FILE = PROJECT_ROOT / "账密.md"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)


@dataclass(slots=True)
class SellerSpriteCollectionResult:
    candidates: list[CandidateInput]
    raw_count: int
    meta: dict[str, Any]


@dataclass(slots=True)
class SellerSpriteCredentials:
    email: str
    password: str


class CredentialMissingError(RuntimeError):
    pass


class MockSellerSpriteAdapter:
    def collect_candidates(
        self,
        *,
        site_code: str,
        mock_count: int,
        include_incomplete: bool,
        **_: Any,
    ) -> SellerSpriteCollectionResult:
        candidates: list[CandidateInput] = []
        for index in range(mock_count):
            asin = f"B0SS{site_code.upper()}{index + 1:04d}"
            candidates.append(
                CandidateInput(
                    competitor_asin=asin,
                    competitor_url=f"https://www.amazon.com/dp/{asin}",
                    competitor_title=f"SellerSprite Mock Product {index + 1}",
                    competitor_main_image_url="" if include_incomplete and index == mock_count - 1 else "/static/placeholder.svg",
                    competitor_brand="MockBrand",
                    competitor_bsr_rank=1000 + index,
                    competitor_bsr_growth_value=120 + index * 8,
                    competitor_bsr_growth_rate=3 + index * 0.1,
                    competitor_category_tree="Home > Organization",
                    competitor_price=15.99 + index,
                    competitor_currency="AUD" if site_code.upper() == "AU" else "USD",
                    competitor_bullet_points=["mock bullet one", "mock bullet two"],
                    competitor_pcs_count="1pc",
                    competitor_length_cm=10 + index,
                    competitor_width_cm=5,
                    competitor_height_cm=2,
                    monthly_sales=900 - index * 17,
                    monthly_sales_growth_rate=6,
                    monthly_revenue=12000 - index * 113,
                    variation_count=(index % 5) + 1,
                    package_weight_g=80 + index * 3,
                    package_length_cm=12 + index,
                    package_width_cm=6,
                    package_height_cm=3,
                    package_size_tier="small_standard",
                    review_count=80 + index * 3,
                    rating=4.6,
                    seller_name="Mock Seller",
                    seller_location="中国",
                    fulfillment_type="FBA",
                    listing_date="2024-01-01",
                    raw_payload={"mock_index": index},
                    source_platform="seller_sprite_mock",
                )
            )
        return SellerSpriteCollectionResult(
            candidates=candidates,
            raw_count=len(candidates),
            meta={"mode": "mock", "site_code": site_code},
        )


class SellerSpriteHTTPClient:
    def __init__(
        self,
        *,
        cookie_cache_path: Path = PROJECT_ROOT / "data" / "sellersprite_cookie_cache.txt",
        use_cookie_cache: bool = True,
    ) -> None:
        self.cookie_cache_path = cookie_cache_path
        self.use_cookie_cache = use_cookie_cache
        if use_cookie_cache:
            self.cookies: http.cookiejar.CookieJar = http.cookiejar.MozillaCookieJar(str(cookie_cache_path))
            self.load_cookie_cache()
        else:
            self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def load_cookie_cache(self) -> bool:
        if not self.cookie_cache_path.exists():
            return False
        try:
            assert isinstance(self.cookies, http.cookiejar.MozillaCookieJar)
            self.cookies.load(ignore_discard=True, ignore_expires=False)
            return True
        except Exception:
            self.cookies = http.cookiejar.CookieJar()
            self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))
            return False

    def save_cookie_cache(self) -> None:
        if not self.use_cookie_cache or not isinstance(self.cookies, http.cookiejar.MozillaCookieJar):
            return
        self.cookie_cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cookies.save(ignore_discard=True, ignore_expires=True)

    def check_login(self) -> bool:
        status, url, text = self.request(
            "GET",
            "/v2/common/messages",
            headers={"X-Requested-With": "XMLHttpRequest"},
            timeout=30,
        )
        if status >= 400 or "/w/user/login" in url:
            return False
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return False
        return data.get("code") in {"OK", 0}

    def ensure_login(self, credentials: SellerSpriteCredentials, *, force_login: bool = False) -> None:
        if not force_login and self.check_login():
            return
        self.login(credentials)

    def login(self, credentials: SellerSpriteCredentials) -> None:
        status, _, _ = self.request(
            "GET",
            "/w/user/login",
            headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
            timeout=30,
        )
        if status >= 400:
            raise RuntimeError(f"登录页请求失败：HTTP {status}")

        pwd_md5 = md5_hex(credentials.password)
        form = {
            "callback": "",
            "email": credentials.email,
            "password": pwd_md5,
            "password_otn": "x" * max(1, len(credentials.password)),
            "salt": md5_hex(credentials.email + pwd_md5),
        }
        status, final_url, text = self.request(
            "POST",
            "/w/user/signin",
            data=urllib.parse.urlencode(form).encode("utf-8"),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            },
            timeout=60,
        )
        names = {cookie.name for cookie in self.cookies}
        login_cookie_ok = {"Sprite-X-Token", "rank-login-user", "rank-login-user-info"} & names
        if status >= 400 or ("/v2/welcome" not in final_url and not login_cookie_ok):
            raise RuntimeError(
                "SellerSprite 登录失败："
                f"status={status}, final_url={final_url}, cookies={sorted(names)}, body={text[:300]}"
            )
        self.save_cookie_cache()

    def get_json(self, path: str, timeout: int = 60) -> Any:
        status, url, text = self.request(
            "GET",
            path,
            headers={"X-Requested-With": "XMLHttpRequest"},
            timeout=timeout,
        )
        if status >= 400:
            raise RuntimeError(f"GET 请求失败：{url}，HTTP {status}，{text[:300]}")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"GET 返回内容不是 JSON：{url}，{text[:300]}") from exc

    def post_json(self, path: str, payload: dict[str, Any], timeout: int = 60) -> Any:
        status, url, text = self.request(
            "POST",
            path,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json;charset=UTF-8", "X-Requested-With": "XMLHttpRequest"},
            timeout=timeout,
        )
        if status >= 400:
            raise RuntimeError(f"POST 请求失败：{url}，HTTP {status}，{text[:300]}")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"POST 返回内容不是 JSON：{url}，{text[:300]}") from exc

    def request(
        self,
        method: str,
        path_or_url: str,
        *,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: int = 60,
    ) -> tuple[int, str, str]:
        url = path_or_url if path_or_url.startswith("http") else SELLERSPRITE_BASE + path_or_url
        req_headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Origin": SELLERSPRITE_BASE,
            "Referer": SELLERSPRITE_BASE + "/",
        }
        if headers:
            req_headers.update(headers)
        last_exc: BaseException | None = None
        for attempt in range(3):
            req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
            try:
                with self.opener.open(req, timeout=timeout) as resp:
                    body = resp.read()
                    charset = resp.headers.get_content_charset() or "utf-8"
                    return resp.status, resp.geturl(), body.decode(charset, errors="replace")
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                return exc.code, exc.geturl(), body
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_exc = exc
                if attempt == 2:
                    break
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"SellerSprite 请求网络异常：{url}，{last_exc}") from last_exc


class SellerSpriteSelectionAdapter:
    def __init__(self, client: SellerSpriteHTTPClient | None = None) -> None:
        self.client = client or SellerSpriteHTTPClient()

    def collect_candidates(
        self,
        *,
        site_code: str,
        keyword_or_node: str,
        market_id: str,
        table: str,
        month: str,
        page_count: int,
        page_size: int,
        top_n: int,
        new_release_num: int | None,
        select_index: int,
        credentials: SellerSpriteCredentials,
        force_login: bool,
        criteria: SelectionCriteria | None = None,
        **_: Any,
    ) -> SellerSpriteCollectionResult:
        self.client.ensure_login(credentials, force_login=force_login)
        criteria = criteria or SelectionCriteria()
        product_result = self.collect_product_research(
            site_code=site_code,
            keyword_or_node=keyword_or_node,
            market_id=market_id,
            table=table,
            page_count=page_count,
            page_size=page_size,
            top_n=top_n,
            select_index=select_index,
            criteria=criteria,
        )
        if product_result.candidates or not keyword_or_node.strip():
            return product_result

        category = self.resolve_category(keyword_or_node, market_id=market_id, table=table, select_index=select_index)
        path = report_path(
            market_id=market_id,
            node_id_path=category["id"],
            report_type="PRODUCT",
            top=top_n,
            nrn=new_release_num or 12,
            month=month,
            sortType="total_units",
        )
        payload = self.client.get_json(path)
        rows = payload.get("data") if isinstance(payload, dict) else []
        if not isinstance(rows, list):
            rows = []
        candidates = [candidate_from_sellersprite_row(row, site_code=site_code, market_id=market_id, category=category) for row in rows[:top_n]]
        return SellerSpriteCollectionResult(
            candidates=candidates,
            raw_count=len(rows),
            meta={
                "mode": "real",
                "api": "market-research-report",
                "category": category,
                "path": path,
                "payload_code": payload.get("code") if isinstance(payload, dict) else None,
            },
        )

    def collect_product_research(
        self,
        *,
        site_code: str,
        keyword_or_node: str,
        market_id: str,
        table: str,
        page_count: int,
        page_size: int,
        top_n: int,
        select_index: int,
        criteria: SelectionCriteria,
    ) -> SellerSpriteCollectionResult:
        rows: list[dict[str, Any]] = []
        total: int | None = None
        category = self.optional_category(keyword_or_node, market_id=market_id, table=table, select_index=select_index)
        node_id_paths = [category["id"]] if category else []
        pages_requested = max(1, page_count)
        requested_size = max(1, min(page_size, 100))
        request_size = max(60, requested_size)
        max_rows = min(top_n, pages_requested * requested_size)
        last_payload_code: Any = None
        last_request: dict[str, Any] | None = None

        for page in range(1, pages_requested + 1):
            request_payload = product_research_payload(
                criteria=criteria,
                market_code=market_code_from_id(market_id),
                month_name=table or "bsr_sales_nearly",
                page=page,
                size=request_size,
                node_id_paths=node_id_paths,
            )
            last_request = request_payload
            payload = self.client.post_json("/v3/api/product-research", request_payload)
            last_payload_code = payload.get("code") if isinstance(payload, dict) else None
            page_rows, page_total = extract_product_research_rows(payload)
            if total is None:
                total = page_total
            rows.extend(page_rows)
            if len(rows) >= max_rows or not page_rows or (total is not None and len(rows) >= total):
                break

        rows = rows[:max_rows]
        candidates = [candidate_from_sellersprite_row(row, site_code=site_code, market_id=market_id, category=category or {}) for row in rows]
        return SellerSpriteCollectionResult(
            candidates=candidates,
            raw_count=total if total is not None else len(rows),
            meta={
                "mode": "real",
                "api": "product-research",
                "category": category,
                "page_count": page_count,
                "page_size": requested_size,
                "request_page_size": request_size,
                "payload_code": last_payload_code,
                "last_request": last_request,
            },
        )

    def optional_category(self, keyword_or_node: str, *, market_id: str, table: str, select_index: int) -> dict[str, Any] | None:
        if not keyword_or_node.strip():
            return None
        return self.resolve_category(keyword_or_node, market_id=market_id, table=table, select_index=select_index)

    def resolve_category(self, keyword_or_node: str, *, market_id: str, table: str, select_index: int) -> dict[str, Any]:
        value = keyword_or_node.strip()
        if is_node_id_path(value) and (":" in value or value.isdigit()):
            data = self.client.get_json(
                "/v2/competitor-lookup/nodes?"
                + urllib.parse.urlencode({"marketId": market_id, "table": table, "nodeIdPath": value})
            )
            parent = data.get("parent") or {}
            return {"input": value, "id": value, "label": parent.get("label"), "products": parent.get("products"), "source": "nodeIdPath"}

        suggestions = self.client.get_json(
            "/v2/competitor-lookup/nodesList?"
            + urllib.parse.urlencode({"marketId": market_id, "table": table, "nodeLabelPath": value})
        )
        if not isinstance(suggestions, list) or not suggestions:
            raise RuntimeError(f"未找到类目建议：{value}")
        if select_index < 0 or select_index >= len(suggestions):
            raise RuntimeError(f"类目选择序号越界：{select_index}")
        chosen = suggestions[select_index]
        return {"input": value, "id": chosen["id"], "label": chosen.get("label"), "products": chosen.get("products"), "source": "nodesList"}


def candidate_from_sellersprite_row(row: dict[str, Any], *, site_code: str, category: dict[str, Any], market_id: str | None = None) -> CandidateInput:
    asin = first_text(row, "asin", "parentAsin", "childAsin", "id")
    title = first_text(row, "title", "productTitle", "name", "productName")
    image = first_text(row, "imageUrl", "imgUrl", "image", "smallImageUrl", "mainImageUrl")
    price = first_number(row, "price", "listingPrice", "avgPrice", "averagePrice")
    market_code = infer_market_code(row, market_id=market_id, site_code=site_code)
    monthly_sales = first_int(
        row,
        "totalSales",
        "total_sales",
        "total_units",
        "totalUnits",
        "units",
        "monthlySales",
        "sales",
        "salesVolumeLst30d",
    )
    monthly_sales_growth_rate = normalize_percent(
        first_number(
            row,
            "total_units_growth",
            "totalUnitsGrowth",
            "totalSalesGrowthRate",
            "salesGrowthRate",
            "monthlySalesGrowthRate",
            "salesGrowthRatio",
            "salesGrowth",
            "total_sales_growth_rate",
            "total_units_growth_rate",
            "salesVolumeGr30d",
        )
    )
    monthly_revenue = first_number(
        row,
        "totalRevenue",
        "total_revenue",
        "total_amount",
        "totalAmount",
        "revenue",
        "monthlyRevenue",
        "salesLst30d",
    )
    variation_count = first_int(row, "variations", "variationCount", "variantCount", "variants")
    package_weight_g = first_weight_grams(row, "pkgWeights", "packageWeightG", "packageWeight", "weightG", "weight", "pkgWeight")
    package_size_tier = first_text(
        row,
        "pkgDimensionType",
        "pkgDimensionTypeName",
        "packageSizeTier",
        "package_size_tier",
        "sizeTier",
        "size_tier",
    )
    product_dimensions = parse_dimensions_cm(first_text(row, "dimensions", "dimensionsTag", "dimension", "productDimensions"))
    package_dimensions = parse_dimensions_cm(
        first_text(row, "pkgDimensions", "pkgDimensionsTag", "packageDimensions", "packageDimension", "pkgDimension")
    )
    review_count = first_int(row, "reviews", "reviewCount", "ratings_total", "ratingsTotal")
    rating = first_number(row, "rating", "ratings", "star")
    brand = first_text(row, "brand", "brandName")
    seller = first_text(row, "sellerName", "seller", "shopName")
    seller_location = normalize_seller_location(first_text(row, "sellerNation", "sellerCountry", "sellerLocation", "seller_nation", "nation"))
    fulfillment_type = first_text(row, "sellerType", "fulfillment", "fulfillmentType", "deliveryType")
    bsr = first_int(row, "ranking", "rank", "bsr", "bsrRank", "bsr_rank", "subBsrRank", "sub_bsr_rank")
    bsr_growth_value = first_number(
        row,
        "bsr_rank_cv",
        "bsrRankCv",
        "bsrGrowth",
        "bsrGrowthValue",
        "rankGrowth",
        "rankGrowthValue",
        "rankingGrowth",
        "rankingChange",
    )
    bsr_growth_rate = normalize_percent(
        first_number(row, "bsr_rank_cr", "bsrRankCr", "bsrGrowthRate", "rankGrowthRate", "rankingGrowthRate")
    )
    return CandidateInput(
        competitor_asin=asin or f"UNKNOWN_{abs(hash(json.dumps(row, ensure_ascii=False, default=str))) % 100000}",
        competitor_url=amazon_product_url(asin, market_code=market_code) if asin else SELLERSPRITE_BASE,
        competitor_title=title or asin or "Unknown SellerSprite Product",
        competitor_main_image_url=image or "",
        competitor_brand=brand,
        competitor_bsr_rank=bsr,
        competitor_bsr_growth_value=bsr_growth_value,
        competitor_bsr_growth_rate=bsr_growth_rate,
        competitor_category_tree=category.get("label") or first_text(row, "nodeLabelPath", "nodeLabelPathLocale", "categoryPath", "category"),
        competitor_price=price,
        competitor_currency=currency_from_sellersprite_row(row, market_code=market_code),
        competitor_length_cm=product_dimensions[0],
        competitor_width_cm=product_dimensions[1],
        competitor_height_cm=product_dimensions[2],
        monthly_sales=monthly_sales,
        monthly_sales_growth_rate=monthly_sales_growth_rate,
        monthly_revenue=monthly_revenue,
        variation_count=variation_count,
        package_weight_g=package_weight_g,
        package_length_cm=package_dimensions[0],
        package_width_cm=package_dimensions[1],
        package_height_cm=package_dimensions[2],
        package_size_tier=normalize_package_size_tier(package_size_tier),
        review_count=review_count,
        rating=rating,
        seller_name=seller,
        seller_location=seller_location,
        fulfillment_type=fulfillment_type,
        listing_date=normalize_listing_date(first_text(row, "shelfDate", "availableDate", "listingDate", "releaseDate", "publishDate")),
        raw_payload=row,
        source_platform="seller_sprite",
    )


def load_credentials(credential_file: str | None = None) -> SellerSpriteCredentials:
    email = os.environ.get("SELLERSPRITE_LOGIN_EMAIL", "").strip()
    password = os.environ.get("SELLERSPRITE_LOGIN_PASSWORD", "")
    credential_path = Path(credential_file) if credential_file else default_credential_path()
    if credential_path:
        file_email, file_password = parse_env_file(credential_path)
        email = file_email or email
        password = file_password or password
    if not email or not password:
        raise CredentialMissingError("未配置 SellerSprite 账号密码，请提供 credential_file 或环境变量")
    return SellerSpriteCredentials(email=email, password=password)


def parse_env_file(path: Path) -> tuple[str | None, str | None]:
    if not path.exists():
        raise CredentialMissingError(f"凭证文件不存在：{path}")
    text = path.read_text(encoding="utf-8")
    values: dict[str, str] = {}
    for name in ("SELLERSPRITE_LOGIN_EMAIL", "SELLERSPRITE_LOGIN_PASSWORD", "email", "password"):
        match = re.search(rf'{name}"?\s*,?\s*[=:]\s*["\']?([^"\'\r\n]+)', text, flags=re.IGNORECASE)
        if not match:
            match = re.search(rf'{name}"\s*,\s*"([^"]+)"', text, flags=re.IGNORECASE)
        if match:
            values[name] = match.group(1)
    for line in text.splitlines():
        key, sep, value = line.partition("：")
        if not sep:
            key, sep, value = line.partition(":")
        if not sep:
            continue
        key = key.strip().lower()
        value = value.strip().strip('"').strip("'")
        if key in {"账", "账号", "账户", "用户名", "邮箱", "email", "user", "username"} and value:
            values["SELLERSPRITE_LOGIN_EMAIL"] = value
        if key in {"密", "密码", "口令", "password", "pass"} and value:
            values["SELLERSPRITE_LOGIN_PASSWORD"] = value
    return (
        values.get("SELLERSPRITE_LOGIN_EMAIL") or values.get("email"),
        values.get("SELLERSPRITE_LOGIN_PASSWORD") or values.get("password"),
    )


def default_credential_path() -> Path | None:
    path = DEFAULT_CREDENTIAL_FILE.resolve()
    return path if path.exists() else None


def md5_hex(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def is_node_id_path(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]+(?::[A-Za-z0-9_-]+)*", value or ""))


def product_research_payload(
    *,
    criteria: SelectionCriteria,
    market_code: str,
    month_name: str,
    page: int,
    size: int,
    node_id_paths: list[str],
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "market": market_code,
        "page": page,
        "size": size,
        "symbolFlag": False,
        "monthName": month_name or "bsr_sales_nearly",
        "video": product_research_video_value(criteria.main_image_video),
        "selectType": product_research_match_type(criteria.keyword_match_type),
        "filterSub": bool(criteria.sub_bsr_rank_min is not None or criteria.sub_bsr_rank_max is not None),
        "weightUnit": "g",
        "subCategoryCode": "",
        "subCategoryDesc": "",
        "order": {"field": "amz_unit", "desc": True},
        "productTags": product_research_tags(criteria.product_tags),
        "nodeIdPaths": node_id_paths,
        "sellerTypes": criteria.fulfillment_types,
        "eligibility": ["Y"] if criteria.low_price_product else [],
        "lowPrice": "Y" if criteria.low_price_product else "N",
        "pkgDimensionTypeList": product_research_package_sizes(criteria.package_size_tiers, market_code=market_code),
        "sellerNationList": product_research_seller_nations(criteria.seller_locations),
    }
    add_range(payload, "minSales", "maxSales", criteria.monthly_sales_min, criteria.monthly_sales_max)
    add_range(payload, "minAmount", "maxAmount", criteria.monthly_revenue_min, criteria.monthly_revenue_max)
    add_range(payload, "minAmzUnit", "maxAmzUnit", criteria.sub_sales_min, criteria.sub_sales_max)
    add_range(payload, "minTotalUnitsGrowth", "maxTotalUnitsGrowth", criteria.monthly_sales_growth_rate_min, criteria.monthly_sales_growth_rate_max)
    add_range(payload, "minRanking", "maxRanking", criteria.bsr_rank_min, criteria.bsr_rank_max)
    add_range(payload, "minSubBsrRank", "maxSubBsrRank", criteria.sub_bsr_rank_min, criteria.sub_bsr_rank_max)
    add_range(payload, "minRankingCv", "maxRankingCv", criteria.bsr_growth_value_min, criteria.bsr_growth_value_max)
    add_range(payload, "minRankingCr", "maxRankingCr", criteria.bsr_growth_rate_min, criteria.bsr_growth_rate_max)
    add_range(payload, "minVariations", "maxVariations", criteria.variation_count_min, criteria.variation_count_max)
    add_range(payload, "minPrice", "maxPrice", criteria.price_min, criteria.price_max)
    add_range(payload, "minQuestions", "maxQuestions", criteria.qa_min, criteria.qa_max)
    add_range(payload, "minReviews", "maxReviews", criteria.review_count_min, criteria.review_count_max)
    add_range(payload, "minReviewRating", "maxReviewRating", criteria.rating_value_min or criteria.rating_min, criteria.rating_value_max or criteria.rating_max)
    add_range(payload, "minReviewsRate", "maxReviewsRate", criteria.return_rate_min, criteria.return_rate_max)
    add_range(payload, "minFba", "maxFba", criteria.fba_fee_min, criteria.fba_fee_max)
    add_range(payload, "minProfit", "maxProfit", criteria.gross_margin_min, criteria.gross_margin_max)
    add_range(payload, "lqsFrom", "lqsTo", criteria.lqs_min, criteria.lqs_max)
    add_range(payload, "minWeights", "maxWeights", criteria.package_weight_min_g, criteria.package_weight_max_g)
    add_range(payload, "minSellers", "maxSellers", criteria.seller_count_min, criteria.seller_count_max)
    if criteria.listing_age_months_max is not None:
        payload["putawayMonth"] = str(criteria.listing_age_months_max)
    add_csv(payload, "includeBrands", criteria.include_brands)
    add_csv(payload, "excludeBrands", criteria.exclude_brands)
    add_csv(payload, "includeSellers", criteria.include_sellers)
    add_csv(payload, "excludeSellers", criteria.exclude_sellers)
    add_csv(payload, "outOfKeywords", criteria.exclude_keywords)
    add_csv(payload, "keywords", criteria.include_keywords)
    return {key: value for key, value in payload.items() if value not in (None, "")}


def add_range(payload: dict[str, Any], min_key: str, max_key: str, min_value: Any, max_value: Any) -> None:
    if min_value is not None:
        payload[min_key] = min_value
    if max_value is not None:
        payload[max_key] = max_value


def add_csv(payload: dict[str, Any], key: str, values: list[str]) -> None:
    cleaned = [value.strip() for value in values if value.strip()]
    if cleaned:
        payload[key] = ",".join(cleaned)


def extract_product_research_rows(payload: Any) -> tuple[list[dict[str, Any]], int | None]:
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)], len(data)
    if not isinstance(data, dict):
        return [], None
    rows = data.get("list") or data.get("items") or data.get("records") or data.get("rows") or []
    if not isinstance(rows, list):
        rows = []
    total = first_int(data, "total", "count", "totalCount")
    return [row for row in rows if isinstance(row, dict)], total


def market_code_from_id(market_id: str) -> str:
    mapping = {
        "1": "COM",
        "7": "CA",
        "3": "UK",
        "4": "DE",
        "5": "FR",
        "6": "JP",
        "35691": "IT",
        "44551": "ES",
        "44571": "IN",
        "771770": "MX",
        "111172": "AU",
    }
    return mapping.get(str(market_id), str(market_id).upper())


def infer_market_code(row: dict[str, Any], *, market_id: str | None, site_code: str | None) -> str:
    row_market_id = first_int(row, "marketId", "market_id")
    if row_market_id is not None:
        return market_code_from_id(str(row_market_id))

    row_market = first_text(row, "market", "marketCode", "market_code", "site", "siteCode", "country", "countryCode")
    if row_market:
        normalized = row_market.strip().upper()
        if normalized == "US":
            return "COM"
        return normalized

    row_id = first_text(row, "id")
    if row_id:
        match = re.match(r"([A-Z]{2,5})B0", row_id.strip().upper())
        if match:
            prefix = match.group(1)
            if prefix == "US":
                return "COM"
            return prefix

    if market_id:
        return market_code_from_id(market_id)

    normalized_site = (site_code or "").strip().upper()
    if normalized_site == "US":
        return "COM"
    return normalized_site or "COM"


def currency_from_sellersprite_row(row: dict[str, Any], *, market_code: str) -> str:
    explicit = first_text(row, "currency", "currencyCode", "currency_code")
    if explicit:
        return explicit.strip().upper()
    mapping = {
        "COM": "USD",
        "US": "USD",
        "CA": "CAD",
        "UK": "GBP",
        "GB": "GBP",
        "DE": "EUR",
        "FR": "EUR",
        "IT": "EUR",
        "ES": "EUR",
        "NL": "EUR",
        "SE": "SEK",
        "PL": "PLN",
        "JP": "JPY",
        "AU": "AUD",
        "MX": "MXN",
        "IN": "INR",
    }
    return mapping.get(market_code.upper(), "USD")


def amazon_product_url(asin: str, *, market_code: str) -> str:
    mapping = {
        "COM": "www.amazon.com",
        "US": "www.amazon.com",
        "CA": "www.amazon.ca",
        "UK": "www.amazon.co.uk",
        "GB": "www.amazon.co.uk",
        "DE": "www.amazon.de",
        "FR": "www.amazon.fr",
        "IT": "www.amazon.it",
        "ES": "www.amazon.es",
        "JP": "www.amazon.co.jp",
        "AU": "www.amazon.com.au",
        "MX": "www.amazon.com.mx",
        "IN": "www.amazon.in",
    }
    domain = mapping.get(market_code.upper(), "www.amazon.com")
    return f"https://{domain}/dp/{asin}"


def product_research_package_sizes(values: list[str], *, market_code: str) -> list[str]:
    market = market_code.upper()
    us_like_mapping = {
        "small_standard": "SS",
        "large_standard": "LS",
        "small_oversize": "SB",
        "large_oversize": "LB",
        "extra_large_oversize": "ELO",
    }
    eu_like_mapping = {
        "small_standard": "SL",
        "normal_large": "NL",
        "small_oversize": "SM",
        "large_oversize": "LL",
        "extra_large_standard": "ELL",
    }
    mapping = eu_like_mapping if market in {"UK", "DE", "FR", "IT", "ES"} else us_like_mapping
    return [mapping.get(value, value) for value in values if value]


def product_research_seller_nations(values: list[str]) -> list[str]:
    mapping = {
        "中国": "CN",
        "中國": "CN",
        "cn": "CN",
        "china": "CN",
        "美国": "US",
        "us": "US",
        "usa": "US",
        "日本": "JP",
        "jp": "JP",
        "英国": "GB",
        "uk": "GB",
        "gb": "GB",
        "德国": "DE",
        "de": "DE",
        "法国": "FR",
        "fr": "FR",
    }
    result: list[str] = []
    for value in values:
        key = value.strip().lower()
        if key:
            result.append(mapping.get(key, value.strip().upper()))
    return result


def product_research_match_type(value: str) -> str:
    return {"fuzzy": "2", "phrase": "3", "exact": "4"}.get(value, "2")


def product_research_video_value(value: str) -> Any:
    if value == "has_video":
        return "Y"
    if value == "no_video":
        return "N"
    return ""


def product_research_tags(values: list[str]) -> list[str]:
    mapping = {
        "APlus": "A+",
        "NoAPlus": "NonA+",
    }
    return [mapping.get(value, value) for value in values if value]


def report_path(market_id: str, node_id_path: str, report_type: str, top: int, nrn: int, month: str, **extra: Any) -> str:
    params: dict[str, Any] = {"reportType": report_type, "t": top, "nrn": nrn, "m": month}
    params.update({key: value for key, value in extra.items() if value not in (None, "")})
    return f"/v2/market-research/report/{market_id}/{node_id_path}?" + urllib.parse.urlencode(params)


def first_text(row: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value)
    return None


def first_number(row: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = row.get(key)
        if value in (None, ""):
            continue
        try:
            if isinstance(value, str):
                value = value.strip().replace(",", "").removesuffix("%")
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def first_weight_grams(row: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = row.get(key)
        if value in (None, ""):
            continue
        if isinstance(value, str):
            parsed = parse_weight_grams(value)
            if parsed is not None:
                return parsed
        number = first_number({key: value}, key)
        if number is not None:
            return number
    return None


def parse_dimensions_cm(value: str | None) -> tuple[float | None, float | None, float | None]:
    if not value:
        return (None, None, None)
    text = value.strip().lower().replace(",", "")
    numbers = [float(match.group(0)) for match in re.finditer(r"-?\d+(?:\.\d+)?", text)]
    if not numbers:
        return (None, None, None)
    multiplier = dimension_unit_to_cm_multiplier(text)
    values = [round(number * multiplier, 4) for number in numbers[:3]]
    while len(values) < 3:
        values.append(None)
    return (values[0], values[1], values[2])


def dimension_unit_to_cm_multiplier(text: str) -> float:
    if re.search(r"\bmm\b", text) or "毫米" in text:
        return 0.1
    if re.search(r"\bcm\b", text) or "厘米" in text:
        return 1
    if re.search(r"\bm\b", text) or "米" in text:
        return 100
    if '"' in text or "inch" in text or re.search(r"\bin\b", text):
        return 2.54
    return 1


def parse_weight_grams(value: str) -> float | None:
    text = value.strip().lower().replace(",", "")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    amount = float(match.group(0))
    if "ounce" in text or re.search(r"\boz\b", text):
        return amount * 28.349523125
    if "pound" in text or re.search(r"\blb\b", text):
        return amount * 453.59237
    if re.search(r"\bkg\b", text) or "千克" in text or "公斤" in text:
        return amount * 1000
    return amount


def normalize_listing_date(value: str | None) -> str | None:
    if not value:
        return None
    stripped = value.strip()
    if re.fullmatch(r"\d{12,}", stripped):
        try:
            return datetime.fromtimestamp(int(stripped) / 1000, tz=UTC).date().isoformat()
        except (OSError, ValueError):
            return stripped
    if re.fullmatch(r"\d{9,11}", stripped):
        try:
            return datetime.fromtimestamp(int(stripped), tz=UTC).date().isoformat()
        except (OSError, ValueError):
            return stripped
    return stripped


def normalize_percent(value: float | None) -> float | None:
    if value is None:
        return None
    if -1 < value < 1 and value != 0:
        return value * 100
    return value


def normalize_package_size_tier(value: str | None) -> str | None:
    if not value:
        return None
    compact = re.sub(r"[\s_-]+", "", value.strip().lower())
    mapping = {
        "ss": "small_standard",
        "sl": "small_standard",
        "smallstandard": "small_standard",
        "小号标准尺寸": "small_standard",
        "nl": "normal_large",
        "ls": "large_standard",
        "ll": "large_standard",
        "ell": "extra_large_standard",
        "sb": "small_oversize",
        "sm": "small_oversize",
    }
    return mapping.get(compact, value)


def normalize_seller_location(value: str | None) -> str | None:
    if not value:
        return None
    mapping = {
        "CN": "中国",
        "HK": "中国香港",
        "US": "美国",
        "JP": "日本",
        "GB": "英国",
        "DE": "德国",
        "FR": "法国",
        "IT": "意大利",
        "ES": "西班牙",
        "CA": "加拿大",
        "IN": "印度",
    }
    return mapping.get(value.strip().upper(), value)


def first_int(row: dict[str, Any], *keys: str) -> int | None:
    value = first_number(row, *keys)
    return int(value) if value is not None else None
