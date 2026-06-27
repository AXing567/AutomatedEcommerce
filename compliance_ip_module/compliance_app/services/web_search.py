from __future__ import annotations

import html
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from compliance_app.core.schemas import RiskCheckRequest


@dataclass(slots=True)
class WebSearchItem:
    title: str
    url: str
    snippet: str

    def model_dump(self) -> dict[str, str]:
        return {"title": self.title, "url": self.url, "snippet": self.snippet}


@dataclass(slots=True)
class WebSearchContext:
    query: str
    provider: str
    items: list[WebSearchItem]
    error: str | None = None
    attempted_queries: list[str] | None = None

    def model_dump(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "provider": self.provider,
            "items": [item.model_dump() for item in self.items],
            "error": self.error,
            "attempted_queries": self.attempted_queries or [self.query],
        }

    def to_prompt_context(self) -> str:
        if not self.items:
            return f"联网搜索未取得结果。查询词：{self.query}。错误：{self.error or '无'}"
        lines = [f"联网搜索查询词：{self.query}", f"搜索来源：{self.provider}"]
        for index, item in enumerate(self.items, start=1):
            lines.append(f"{index}. 标题：{item.title}")
            lines.append(f"   URL：{item.url}")
            if item.snippet:
                lines.append(f"   摘要：{item.snippet}")
        return "\n".join(lines)


class DuckDuckGoHtmlSearchClient:
    provider = "duckduckgo_html"

    def __init__(self, *, timeout_seconds: int = 12, max_results: int = 5) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_results = max_results

    def search(self, query: str) -> WebSearchContext:
        query = query.strip()
        if not query:
            return WebSearchContext(query=query, provider=self.provider, items=[], error="empty_query")
        url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.8",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return WebSearchContext(query=query, provider=self.provider, items=[], error=str(exc))
        return WebSearchContext(query=query, provider=self.provider, items=_parse_duckduckgo_results(body, self.max_results))


class JinaBingSearchClient:
    provider = "jina_bing"

    def __init__(self, *, timeout_seconds: int = 12, max_results: int = 5) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_results = max_results

    def search(self, query: str) -> WebSearchContext:
        query = query.strip()
        if not query:
            return WebSearchContext(query=query, provider=self.provider, items=[], error="empty_query")
        target = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query})
        url = "https://r.jina.ai/http://r.jina.ai/http://" + target
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "text/plain,text/markdown,*/*",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return WebSearchContext(query=query, provider=self.provider, items=[], error=str(exc))
        items = _parse_jina_bing_results(body, self.max_results)
        error = None if items else _detect_search_error(body)
        return WebSearchContext(query=query, provider=self.provider, items=items, error=error)


class FallbackSearchClient:
    provider = "fallback"

    def __init__(self, *, timeout_seconds: int = 12, max_results: int = 5, provider: str = "jina_bing") -> None:
        self.timeout_seconds = timeout_seconds
        self.max_results = max_results
        self.provider = provider

    def search(self, query: str) -> WebSearchContext:
        clients = _search_clients(self.provider, timeout_seconds=self.timeout_seconds, max_results=self.max_results)
        queries = _fallback_queries(query)
        errors: list[str] = []
        for candidate_query in queries:
            for client in clients:
                context = client.search(candidate_query)
                if context.items:
                    context.attempted_queries = queries[: queries.index(candidate_query) + 1]
                    return context
                if context.error:
                    errors.append(f"{candidate_query} / {context.provider}: {context.error}")
        return WebSearchContext(query=query, provider="fallback", items=[], error="; ".join(errors) or "no_results", attempted_queries=queries)


def build_compliance_search_query(payload: RiskCheckRequest) -> str:
    brand = payload.competitor_brand or ""
    title = payload.competitor_title
    if brand.strip().lower() in {"generic", "unbranded", "no brand", "n/a", "na", "none"}:
        brand = ""
    if brand and title.lower().startswith(brand.strip().lower()):
        brand = ""
    core_terms = _core_ip_terms(title)
    parts = _dedupe_query_parts(
        [
            brand,
            core_terms or _truncate_words(title, 6),
            "trademark compliance safety restrictions",
        ]
    )
    return " ".join(parts)


def create_search_client(provider: str, *, timeout_seconds: int = 12, max_results: int = 5) -> FallbackSearchClient:
    return FallbackSearchClient(timeout_seconds=timeout_seconds, max_results=max_results, provider=provider)


def _search_clients(provider: str, *, timeout_seconds: int, max_results: int) -> list[Any]:
    provider = (provider or "jina_bing").strip().lower()
    clients_by_name = {
        "jina_bing": JinaBingSearchClient(timeout_seconds=timeout_seconds, max_results=max_results),
        "duckduckgo_html": DuckDuckGoHtmlSearchClient(timeout_seconds=timeout_seconds, max_results=max_results),
    }
    if provider == "duckduckgo_html":
        return [clients_by_name["duckduckgo_html"], clients_by_name["jina_bing"]]
    return [clients_by_name["jina_bing"], clients_by_name["duckduckgo_html"]]


def _fallback_queries(query: str) -> list[str]:
    queries = [query]
    simpler = re.sub(r"\btrademark\b", "", query, flags=re.IGNORECASE)
    simpler = re.sub(r"\bIP\b", "", simpler, flags=re.IGNORECASE)
    simpler = re.sub(r"\s+", " ", simpler).strip()
    if simpler and simpler.lower() != query.lower():
        queries.append(simpler)
    return queries


def _parse_jina_bing_results(body: str, max_results: int) -> list[WebSearchItem]:
    results: list[WebSearchItem] = []
    pattern = re.compile(
        r"^\s*\d+\.\s*## \[(?P<title>[^\]]+)\]\((?P<url>[^)]+)\)\s*\n+(?P<snippet>.*?)(?=^\s*\d+\.\s*## |\Z)",
        flags=re.MULTILINE | re.DOTALL,
    )
    for match in pattern.finditer(body):
        title = _clean_markdown(match.group("title"))
        url = _clean_bing_url(match.group("url"))
        snippet = _clean_markdown(match.group("snippet"))
        if not title or _looks_like_navigation_result(title, url):
            continue
        results.append(WebSearchItem(title=title, url=url, snippet=snippet[:600]))
        if len(results) >= max_results:
            break
    return results


def _parse_duckduckgo_results(body: str, max_results: int) -> list[WebSearchItem]:
    results: list[WebSearchItem] = []
    result_pattern = re.compile(
        r'<a[^>]+class="result__a"[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>.*?'
        r'(?:<a[^>]+class="result__snippet"[^>]*>(?P<snippet_link>.*?)</a>|<div[^>]+class="result__snippet"[^>]*>(?P<snippet_div>.*?)</div>)?',
        flags=re.IGNORECASE | re.DOTALL,
    )
    for match in result_pattern.finditer(body):
        title = _clean_html(match.group("title"))
        if not title:
            continue
        href = _normalize_duckduckgo_url(html.unescape(match.group("href")))
        snippet = _clean_html(match.group("snippet_link") or match.group("snippet_div") or "")
        results.append(WebSearchItem(title=title, url=href, snippet=snippet))
        if len(results) >= max_results:
            break
    return results


def _clean_bing_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    if "u" in query:
        decoded = query["u"][0]
        if decoded.startswith("a1"):
            try:
                import base64

                padded = decoded[2:] + "=" * (-len(decoded[2:]) % 4)
                return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
            except Exception:
                return url
    return url


def _clean_markdown(value: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = re.sub(r"[*_`#>\-]+", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _looks_like_navigation_result(title: str, url: str) -> bool:
    lowered = f"{title} {url}".lower()
    blocked = ["login", "signup", "sign up", "official home for all things disney", "bing.com/images"]
    return any(value in lowered for value in blocked)


def _detect_search_error(body: str) -> str | None:
    lowered = body.lower()
    if "captcha" in lowered or "unusual traffic" in lowered or "not a robot" in lowered:
        return "captcha_or_bot_challenge"
    if "unauthorized" in lowered:
        return "unauthorized"
    return "no_results"


def _normalize_duckduckgo_url(url: str) -> str:
    if url.startswith("//"):
        url = "https:" + url
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    if parsed.path.startswith("/l/") and "uddg" in query:
        return query["uddg"][0]
    return url


def _category_text(category: str | dict[str, Any] | list[Any] | None) -> str:
    if category is None:
        return ""
    if isinstance(category, str):
        return category
    return str(category)


def _clean_query_part(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _dedupe_query_parts(values: list[str]) -> list[str]:
    parts: list[str] = []
    lowered_text = ""
    for value in values:
        part = _clean_query_part(value)
        if not part:
            continue
        lowered_part = part.lower()
        if lowered_part in lowered_text:
            continue
        parts.append(part)
        lowered_text = " ".join(parts).lower()
    return parts


def _truncate_words(value: str, max_words: int) -> str:
    stop_words = {"generic", "unbranded", "brand", "no", "n", "a", "na", "none"}
    words = [word for word in re.findall(r"[A-Za-z0-9]+", value) if word.lower() not in stop_words]
    return " ".join(words[:max_words])


def _core_ip_terms(value: str) -> str:
    known_terms = [
        "Disney",
        "Mickey",
        "Marvel",
        "Pokemon",
        "Nintendo",
        "Lego",
        "Barbie",
        "Hello Kitty",
        "Harry Potter",
        "Star Wars",
        "Nike",
        "Apple",
        "Tesla",
        "Dyson",
        "Cocomelon",
        "Stanley",
    ]
    lowered = value.lower()
    found = [term for term in known_terms if term.lower() in lowered]
    return " ".join(found)


def _clean_html(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()
