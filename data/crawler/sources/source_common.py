from __future__ import annotations

import json
import os
import re
from collections import OrderedDict
from copy import deepcopy
from typing import Any, Dict, Iterable, List, Sequence, Tuple
from urllib.parse import parse_qs, quote, unquote, urlparse, urlunparse

from ..retry import retry
from ..runtime import stable_hash, utc_now_iso


DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
)

BAKERY_HINT_TERMS = ["베이커리", "빵집", "디저트", "카페", "브런치"]
REVIEW_NOISE_PATTERNS = (
    r"review unavailable$",
    r"리뷰\s*없음",
    r"리뷰\s*준비중",
    r"유저들의\s*평가를\s*확인해\s*보세요",
    r"유저들의\s*평가를\s*확인해보세요",
    r"리뷰를\s*확인해\s*보세요",
    r"리뷰를\s*확인해보세요",
    r"terms of service",
    r"가입한\s*카페의\s*활동\s*알림",
    r"블로그\s*리뷰",
    r"blog\s*review",
    r"m\.blog\.naver\.com",
    r"blog\.naver\.com",
)

_DISCOVERY_CACHE: "OrderedDict[str, Tuple[List[str], List[Dict[str, Any]]]]" = OrderedDict()
_HTML_CACHE: "OrderedDict[str, str]" = OrderedDict()


class RetriableHttpError(Exception):
    pass


class NonRetriableHttpError(Exception):
    pass


def _env_int(name: str, default: int, *, min_value: int = 1, max_value: int = 200) -> int:
    raw = str(os.getenv(name, "")).strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except Exception:
        return default
    return max(min_value, min(max_value, value))


def _env_bool(name: str, default: bool = False) -> bool:
    raw = str(os.getenv(name, "")).strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "y", "yes", "on"}


def _cache_get(cache: OrderedDict, key: str):
    if key not in cache:
        return None
    cache.move_to_end(key)
    return cache[key]


def _cache_set(cache: OrderedDict, key: str, value: Any, *, max_entries: int) -> None:
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > max_entries:
        cache.popitem(last=False)


def _clean_query(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text[:180]


def _seed_text(seed: Dict[str, Any], key: str) -> str:
    return _clean_query(str(seed.get(key) or ""))


def build_query(seed: Dict[str, Any]) -> str:
    return " ".join(
        x for x in [_seed_text(seed, "district"), _seed_text(seed, "name"), _seed_text(seed, "road_address")] if x
    ).strip()


def build_query_variants(seed: Dict[str, Any], max_items: int = 6, include_bakery_terms: bool = True) -> List[str]:
    district = _seed_text(seed, "district")
    name = _seed_text(seed, "name")
    road = _seed_text(seed, "road_address")
    jibun = _seed_text(seed, "jibun_address")
    category = _seed_text(seed, "category")

    variants: List[str] = []

    def add(q: str) -> None:
        q = _clean_query(q)
        if q and q not in variants:
            variants.append(q)

    add(f"{district} {name} {road}")
    add(f"{name} {district}")
    add(f"{name} {road}")
    add(name)
    add(f"{district} {road}")
    add(f"{district} {name} {jibun}")
    if category:
        add(f"{district} {name} {category}")
        add(f"{name} {category}")

    raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
    keywords = raw.get("keywords") if isinstance(raw, dict) else None
    if isinstance(keywords, list):
        for kw in keywords[:2]:
            kw_text = _clean_query(str(kw or ""))
            if kw_text:
                add(f"{name} {kw_text}")

    if include_bakery_terms:
        joined = f"{name} {category}".lower()
        has_hint = any(term in joined for term in ["bakery", "bread", "베이커리", "빵", "카페", "dessert", "디저트"])
        if not has_hint:
            for term in BAKERY_HINT_TERMS[:3]:
                add(f"{district} {name} {term}")

    if not variants:
        add(" ".join(x for x in [district, name, road] if x))

    return variants[:max_items]


def fetch_html(url: str, timeout: int = 18) -> str:
    use_cache = _env_bool("FETCH_HTML_CACHE", True)
    cache_key = f"{url}|timeout={timeout}"
    if use_cache:
        cached = _cache_get(_HTML_CACHE, cache_key)
        if isinstance(cached, str):
            return cached

    import requests

    def _decode_response(resp: Any) -> str:
        body = resp.content or b""
        if not body:
            return ""

        encodings: List[str] = []
        for enc in [resp.encoding, getattr(resp, "apparent_encoding", None), "utf-8", "cp949", "euc-kr"]:
            if not enc:
                continue
            enc = str(enc).strip().lower()
            if enc and enc not in encodings:
                encodings.append(enc)

        best_text = ""
        best_score = 10**9
        for enc in encodings:
            try:
                text = body.decode(enc, errors="replace")
            except Exception:
                continue
            score = (text.count("\ufffd") * 3) + text.count("?")
            if score < best_score:
                best_score = score
                best_text = text
                if score == 0:
                    break
        return best_text or resp.text

    def _call() -> str:
        resp = requests.get(url, timeout=timeout, headers={"User-Agent": DEFAULT_UA})
        status = int(resp.status_code)
        if status >= 500 or status in {408, 409, 425, 429}:
            raise RetriableHttpError(f"status={status} url={url}")
        if status >= 400:
            raise NonRetriableHttpError(f"status={status} url={url}")
        return _decode_response(resp)

    try:
        html = retry(
            _call,
            attempts=_env_int("FETCH_RETRY_ATTEMPTS", 2, min_value=1, max_value=5),
            base_delay=0.6,
            max_delay=2.0,
            exceptions=(
                RetriableHttpError,
                requests.exceptions.Timeout,
                requests.exceptions.ConnectionError,
                requests.exceptions.ChunkedEncodingError,
            ),
        )
    except NonRetriableHttpError:
        raise

    if use_cache:
        _cache_set(_HTML_CACHE, cache_key, html, max_entries=_env_int("HTML_CACHE_MAX_ENTRIES", 300))
    return html


def _normalize_url(url: str) -> str:
    url = str(url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = f"https:{url}"

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return ""

    cleaned = parsed._replace(fragment="")
    return urlunparse(cleaned)


def _domain_roots(domain: str) -> List[str]:
    domain = (domain or "").strip().lower()
    if not domain:
        return []
    return [domain]


def _domain_matches(netloc: str, domain: str, extra_domains: Sequence[str] | None = None) -> bool:
    netloc = (netloc or "").lower()
    domains = _domain_roots(domain)
    for d in extra_domains or []:
        domains.extend(_domain_roots(d))

    checked = []
    for d in domains:
        d = d.strip().lower()
        if not d:
            continue
        if d in checked:
            continue
        checked.append(d)
        if netloc == d or netloc.endswith(f".{d}"):
            return True
    return False


def _extract_redirect_url(href: str, domain: str, extra_domains: Sequence[str] | None = None) -> str:
    parsed = urlparse(href)
    params = parse_qs(parsed.query)
    for key in ["url", "u", "target", "dest", "redirect", "redirect_url", "rurl"]:
        for value in params.get(key, []):
            candidate = _normalize_url(unquote(value))
            if not candidate:
                continue
            c_parsed = urlparse(candidate)
            if _domain_matches(c_parsed.netloc, domain=domain, extra_domains=extra_domains):
                return candidate
    return ""


def _candidate_from_href(href: str, domain: str, extra_domains: Sequence[str] | None = None) -> str:
    href = (href or "").strip()
    if not href:
        return ""

    direct = _normalize_url(href)
    if direct:
        parsed = urlparse(direct)
        if _domain_matches(parsed.netloc, domain=domain, extra_domains=extra_domains):
            return direct
        redirected = _extract_redirect_url(direct, domain=domain, extra_domains=extra_domains)
        if redirected:
            return redirected
    return ""


def _extract_links(html: str, domain: str, max_links: int, extra_domains: Sequence[str] | None = None) -> List[str]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    out: List[str] = []
    seen = set()
    for a in soup.select("a[href]"):
        candidate = _candidate_from_href(a.get("href") or "", domain=domain, extra_domains=extra_domains)
        if not candidate:
            continue
        if candidate in seen:
            continue
        seen.add(candidate)
        out.append(candidate)
        if len(out) >= max_links:
            break
    return out


def _format_search_url(template: str, query: str, seed: Dict[str, Any], domain: str) -> str:
    tokens = {
        "query": quote(query),
        "query_raw": query,
        "name": quote(_seed_text(seed, "name")),
        "district": quote(_seed_text(seed, "district")),
        "road_address": quote(_seed_text(seed, "road_address")),
        "jibun_address": quote(_seed_text(seed, "jibun_address")),
        "lat": str(seed.get("lat") or ""),
        "lng": str(seed.get("lng") or ""),
        "domain": domain,
    }
    try:
        return template.format(**tokens)
    except Exception:
        return template.replace("{query}", quote(query))


def _extract_seed_urls(seed: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    direct_fields = [
        "url",
        "place_url",
        "source_url",
        "homepage",
        "website",
        "blog_url",
        "instagram_url",
        "x_url",
        "tiktok_url",
    ]

    for key in direct_fields:
        value = seed.get(key)
        if isinstance(value, str):
            v = _normalize_url(value)
            if v:
                urls.append(v)

    raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
    for key in ["url", "place_url", "homepage", "website", "source_url", "blog_url"]:
        value = raw.get(key)
        if isinstance(value, str):
            v = _normalize_url(value)
            if v:
                urls.append(v)

    return list(dict.fromkeys(urls))


def discover_candidate_urls(
    seed: Dict[str, Any],
    domain: str,
    source_search_url: str,
    max_links: int = 5,
    max_queries: int = 5,
    extra_domains: Sequence[str] | None = None,
    extra_search_urls: Sequence[str] | None = None,
) -> Tuple[List[str], List[Dict[str, Any]]]:
    discovery_cache_on = _env_bool("DISCOVERY_CACHE", True)
    cache_key_payload = {
        "seed": {
            "name": seed.get("name"),
            "district": seed.get("district"),
            "road_address": seed.get("road_address"),
            "jibun_address": seed.get("jibun_address"),
            "lat": seed.get("lat"),
            "lng": seed.get("lng"),
            "url": seed.get("url"),
            "raw_url": (seed.get("raw") or {}).get("url") if isinstance(seed.get("raw"), dict) else None,
        },
        "domain": domain,
        "source_search_url": source_search_url,
        "max_links": max_links,
        "max_queries": max_queries,
        "extra_domains": list(extra_domains or []),
        "extra_search_urls": list(extra_search_urls or []),
    }
    cache_key = stable_hash(json.dumps(cache_key_payload, ensure_ascii=False, sort_keys=True))
    if discovery_cache_on:
        cached = _cache_get(_DISCOVERY_CACHE, cache_key)
        if cached is not None:
            return deepcopy(cached[0]), deepcopy(cached[1])

    query_variants = build_query_variants(seed, max_items=max_queries)
    routes: List[Dict[str, Any]] = []
    candidates: List[str] = []

    for idx, seed_url in enumerate(_extract_seed_urls(seed)):
        parsed = urlparse(seed_url)
        if _domain_matches(parsed.netloc, domain=domain, extra_domains=extra_domains):
            candidates.append(seed_url)
            routes.append({"route": f"seed_url_{idx}", "url": seed_url, "status": "ok"})
        else:
            routes.append({"route": f"seed_url_{idx}", "url": seed_url, "status": "skip_domain_mismatch"})

    max_route_calls = _env_int("DISCOVERY_MAX_ROUTE_CALLS", 10, min_value=4, max_value=30)
    max_query_variants = _env_int("DISCOVERY_MAX_QUERY_VARIANTS", min(3, max_queries), min_value=1, max_value=8)
    portal_query_variants = _env_int("DISCOVERY_PORTAL_QUERY_VARIANTS", 1, min_value=0, max_value=6)
    use_google_portal = _env_bool("DISCOVERY_USE_GOOGLE_PORTAL", False)
    max_source_errors = _env_int("DISCOVERY_MAX_SOURCE_ERRORS", 6, min_value=1, max_value=30)

    route_calls = 0
    source_error_count = 0
    requested_urls: set[str] = set()

    search_templates: List[Tuple[str, str]] = [("source_search", source_search_url)]
    for idx, tpl in enumerate(extra_search_urls or []):
        search_templates.append((f"source_search_extra_{idx}", tpl))

    for query in query_variants[:max_query_variants]:
        for route_name, template in search_templates:
            if route_calls >= max_route_calls:
                break
            route_calls += 1
            route_url = _format_search_url(template=template, query=query, seed=seed, domain=domain)
            if route_url in requested_urls:
                routes.append({"route": route_name, "query": query, "url": route_url, "status": "skip_duplicate_url"})
                continue
            requested_urls.add(route_url)
            try:
                source_html = fetch_html(route_url, timeout=10)
                links = _extract_links(source_html, domain=domain, extra_domains=extra_domains, max_links=max_links)
                routes.append(
                    {
                        "route": route_name,
                        "query": query,
                        "url": route_url,
                        "status": "ok",
                        "links": len(links),
                    }
                )
                candidates.extend(links)
            except Exception:
                source_error_count += 1
                routes.append({"route": route_name, "query": query, "url": route_url, "status": "error"})
                if source_error_count >= max_source_errors and not candidates:
                    break
        if source_error_count >= max_source_errors and not candidates:
            break

    site_domains = _domain_roots(domain)
    for d in extra_domains or []:
        site_domains.extend(_domain_roots(d))
    site_domains = list(dict.fromkeys(site_domains))[:3]

    portal_queries: List[Tuple[str, str]] = []
    for q in query_variants[:portal_query_variants]:
        for site_domain in site_domains:
            portal_queries.append((q, f"site:{site_domain} {q}"))

    for q, site_q in portal_queries:
        if route_calls >= max_route_calls:
            break

        portal_urls = [("portal_naver", f"https://search.naver.com/search.naver?query={quote(site_q)}")]
        if _env_bool("DISCOVERY_USE_DAUM_PORTAL", True):
            portal_urls.append(("portal_daum", f"https://search.daum.net/search?q={quote(site_q)}"))
        if use_google_portal:
            portal_urls.append(("portal_google", f"https://www.google.com/search?q={quote(site_q)}"))

        for route_name, portal_url in portal_urls:
            if route_calls >= max_route_calls:
                break
            route_calls += 1
            if portal_url in requested_urls:
                routes.append(
                    {
                        "route": route_name,
                        "query": q,
                        "site_query": site_q,
                        "url": portal_url,
                        "status": "skip_duplicate_url",
                    }
                )
                continue
            requested_urls.add(portal_url)

            try:
                portal_html = fetch_html(portal_url, timeout=8)
                links = _extract_links(portal_html, domain=domain, extra_domains=extra_domains, max_links=max_links)
                routes.append(
                    {
                        "route": route_name,
                        "query": q,
                        "site_query": site_q,
                        "url": portal_url,
                        "status": "ok",
                        "links": len(links),
                    }
                )
                candidates.extend(links)
            except Exception:
                routes.append(
                    {
                        "route": route_name,
                        "query": q,
                        "site_query": site_q,
                        "url": portal_url,
                        "status": "error",
                    }
                )

    deduped: List[str] = []
    seen = set()
    for u in candidates:
        if u in seen:
            continue
        seen.add(u)
        deduped.append(u)

    if discovery_cache_on:
        _cache_set(
            _DISCOVERY_CACHE,
            cache_key,
            (deepcopy(deduped), deepcopy(routes)),
            max_entries=_env_int("DISCOVERY_CACHE_MAX_ENTRIES", 1500),
        )

    return deduped, routes


def make_source_place_id(source: str, seed: Dict[str, Any], url: str | None = None) -> str:
    base = f"{source}|{seed.get('name','')}|{seed.get('road_address','')}|{seed.get('district','')}|{url or ''}"
    return stable_hash(base)[:24]


def seed_review_fallback(source: str, source_place_id: str, seed: Dict[str, Any], max_items: int = 20) -> List[Dict[str, Any]]:
    raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
    review_keywords = raw.get("review_keywords") if isinstance(raw, dict) else None
    rows: List[Dict[str, Any]] = []

    if isinstance(review_keywords, list) and _env_bool("ALLOW_SEED_KEYWORD_REVIEW_FALLBACK", False):
        for idx, item in enumerate(review_keywords[:max_items]):
            kw = str(item.get("keyword") or "").strip()
            cnt = item.get("count")
            text = f"{kw} (count={cnt})" if kw else ""
            if not text:
                continue
            rows.append(
                {
                    "source": source,
                    "source_place_id": source_place_id,
                    "source_review_id": stable_hash(f"{source_place_id}|kw|{idx}|{text}")[:24],
                    "collected_at": utc_now_iso(),
                    "review_text": text,
                    "seed_name": seed.get("name"),
                    "raw": {"kind": "seed_review_keywords"},
                }
            )

    if not rows and _env_bool("ALLOW_PLACEHOLDER_REVIEW", False):
        fallback = f"{seed.get('name')} review unavailable"
        rows.append(
            {
                "source": source,
                "source_place_id": source_place_id,
                "source_review_id": stable_hash(f"{source_place_id}|fallback")[:24],
                "collected_at": utc_now_iso(),
                "review_text": fallback,
                "seed_name": seed.get("name"),
                "raw": {"kind": "fallback"},
            }
        )
    return rows


def is_noise_review_text(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", str(text or "")).strip().lower()
    if len(normalized) < 4:
        return True
    for pattern in REVIEW_NOISE_PATTERNS:
        if re.search(pattern, normalized, flags=re.IGNORECASE):
            return True
    return False


def seed_menu_fallback(source: str, source_place_id: str, seed: Dict[str, Any], max_items: int = 20) -> List[Dict[str, Any]]:
    raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
    labels: List[str] = []

    if isinstance(raw.get("keyword_details"), dict):
        kd = raw["keyword_details"]
        if isinstance(kd.get("menu_labels"), list):
            labels.extend(str(x) for x in kd.get("menu_labels") if x)

    if not labels and isinstance(raw.get("keywords"), list):
        labels.extend(str(x) for x in raw.get("keywords") if x)

    rows: List[Dict[str, Any]] = []
    for idx, label in enumerate(labels[:max_items]):
        rows.append(
            {
                "source": source,
                "source_place_id": source_place_id,
                "menu_id": stable_hash(f"{source_place_id}|menu|{idx}|{label}")[:24],
                "collected_at": utc_now_iso(),
                "menu_name": label,
                "raw": {"kind": "seed_keywords"},
            }
        )
    return rows


def extract_json_ld_objects(html: str) -> List[Dict[str, Any]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    out: List[Dict[str, Any]] = []
    for node in soup.select("script[type='application/ld+json']"):
        raw = (node.string or "").strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except Exception:
            continue

        if isinstance(obj, dict):
            out.append(obj)
            graph = obj.get("@graph")
            if isinstance(graph, list):
                out.extend(x for x in graph if isinstance(x, dict))
        elif isinstance(obj, list):
            out.extend(x for x in obj if isinstance(x, dict))
    return out


def unique_texts(values: Iterable[str], min_len: int = 6, max_items: int = 30) -> List[str]:
    out: List[str] = []
    seen = set()
    for v in values:
        t = re.sub(r"\s+", " ", str(v or "")).strip()
        if len(t) < min_len:
            continue
        if t in seen:
            continue
        seen.add(t)
        out.append(t)
        if len(out) >= max_items:
            break
    return out
