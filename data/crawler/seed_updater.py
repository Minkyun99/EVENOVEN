from __future__ import annotations

import csv
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Tuple
from urllib.parse import urljoin

from .franchise_filter import FranchiseFilter
from .retry import retry
from .runtime import in_part


DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def _now_tag() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")


def _normalize_key(key: str) -> str:
    return "".join(ch for ch in str(key or "").lower() if ch.isalnum())


def _pick(row: Dict[str, Any], candidates: Iterable[str]) -> Any:
    if not isinstance(row, dict):
        return None

    normalized = {_normalize_key(k): v for k, v in row.items()}
    for key in candidates:
        value = normalized.get(_normalize_key(key))
        if value not in (None, ""):
            return value
    return None


def _to_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _infer_district(road_address: str | None, jibun_address: str | None) -> str | None:
    base = (road_address or jibun_address or "").strip()
    if not base:
        return None
    tokens = base.split()
    if len(tokens) >= 2:
        return f"{tokens[0]} {tokens[1]}"
    return tokens[0]


def _collect_dict_lists(node: Any, collector: List[List[Dict[str, Any]]]) -> None:
    if isinstance(node, list):
        if node and all(isinstance(x, dict) for x in node):
            collector.append(node)
        for item in node:
            _collect_dict_lists(item, collector)
    elif isinstance(node, dict):
        for value in node.values():
            _collect_dict_lists(value, collector)


def _extract_items_from_json(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list) and all(isinstance(x, dict) for x in data):
            return data

    collector: List[List[Dict[str, Any]]] = []
    _collect_dict_lists(payload, collector)
    if not collector:
        return []
    return max(collector, key=len)


def _extract_total_count(payload: Any) -> int | None:
    keys = {"totalcount", "total", "count", "numofrows", "total_cnt"}

    def walk(node: Any) -> int | None:
        if isinstance(node, dict):
            for k, v in node.items():
                if _normalize_key(k) in keys:
                    try:
                        return int(v)
                    except (TypeError, ValueError):
                        pass
                found = walk(v)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for x in node:
                found = walk(x)
                if found is not None:
                    return found
        return None

    return walk(payload)


def _parse_xml_items(xml_text: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    root = ET.fromstring(xml_text)

    nodes = root.findall(".//item")
    if not nodes:
        nodes = root.findall(".//row")

    for node in nodes:
        item: Dict[str, Any] = {}
        for child in list(node):
            item[child.tag] = (child.text or "").strip()
        if item:
            rows.append(item)
    return rows


def _business_open(row: Dict[str, Any]) -> bool:
    statuses = [
        _pick(row, ["TRDSTATENM", "DTLSTATENM", "영업상태명", "상세영업상태명", "영업상태구분코드"]),
    ]
    status_text = " ".join(str(x or "") for x in statuses).lower()

    if not status_text:
        return True
    if any(word in status_text for word in ["폐업", "취소", "말소", "휴업", "closed"]):
        return False
    if any(word in status_text for word in ["영업", "정상", "open"]):
        return True
    return True


def _matches_keyword(row: Dict[str, Any], keywords: Tuple[str, ...]) -> bool:
    if not keywords:
        return True

    probes = [
        _pick(row, ["업태구분명", "위생업태명", "업종명", "UPTAENM", "SANITTNUPTAENM", "category"]),
        _pick(row, ["BPLCNM", "업소명", "상호명", "사업장명", "name"]),
    ]
    blob = " ".join(str(x or "") for x in probes).lower()
    if not blob:
        return False

    return any(k.lower() in blob for k in keywords)


def _row_to_seed(row: Dict[str, Any]) -> Dict[str, Any] | None:
    name = _pick(row, ["BPLCNM", "사업장명", "업소명", "상호명", "업체명", "name"])
    road_address = _pick(
        row,
        [
            "RDNWHLADDR",
            "소재지도로명주소",
            "도로명주소",
            "ROAD_ADDR",
            "road_address",
            "address_road",
            "소재지전체주소",
        ],
    )
    jibun_address = _pick(
        row,
        [
            "SITEWHLADDR",
            "소재지지번주소",
            "지번주소",
            "JIBUN_ADDR",
            "jibun_address",
            "소재지전체주소",
        ],
    )

    if not name:
        return None
    if not (road_address or jibun_address):
        return None

    lat = _to_float(_pick(row, ["Y", "LAT", "위도", "latitude", "lat", "좌표정보(y)"]))
    lng = _to_float(_pick(row, ["X", "LON", "LNG", "경도", "longitude", "lng", "좌표정보(x)"]))

    if lat is not None and not (-90.0 <= lat <= 90.0):
        lat = None
    if lng is not None and not (-180.0 <= lng <= 180.0):
        lng = None

    phone = _pick(row, ["소재지전화", "전화번호", "TELNO", "PHONE", "phone"])
    category = _pick(row, ["업태구분명", "위생업태명", "업종명", "UPTAENM", "SANITTNUPTAENM", "category"])

    district = _pick(row, ["시군구명", "SIGUNGU", "district"])
    if not district:
        district = _infer_district(str(road_address or ""), str(jibun_address or ""))

    return {
        "name": str(name).strip(),
        "district": str(district).strip() if district else None,
        "road_address": str(road_address).strip() if road_address else None,
        "jibun_address": str(jibun_address).strip() if jibun_address else None,
        "lat": lat,
        "lng": lng,
        "phone": str(phone).strip() if phone else None,
        "category": str(category).strip() if category else None,
        "raw": row,
    }


def _seed_key(seed: Dict[str, Any]) -> str:
    return "|".join(
        [
            str(seed.get("name") or "").strip().lower(),
            str(seed.get("district") or "").strip().lower(),
            str(seed.get("road_address") or "").strip().lower(),
            str(seed.get("jibun_address") or "").strip().lower(),
        ]
    )


FLOOR_TOKEN_PATTERN = re.compile(
    r"(?:지하\s*)?\d+\s*층|[A-Za-z]?\d+[A-Za-z]?\s*호|(?:지상|지하)\s*\d+\s*층",
    re.IGNORECASE,
)


def _normalize_address_without_floor(address: Any) -> str:
    if not isinstance(address, str):
        return ""

    text = FLOOR_TOKEN_PATTERN.sub(" ", address)
    text = text.replace("(", " ").replace(")", " ")
    text = re.sub(r"[,/]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


def _seed_floorless_key(seed: Dict[str, Any]) -> str:
    return "|".join(
        [
            str(seed.get("name") or "").strip().lower(),
            str(seed.get("district") or "").strip().lower(),
            _normalize_address_without_floor(seed.get("road_address")),
            _normalize_address_without_floor(seed.get("jibun_address")),
        ]
    )


def _decode_csv_bytes(csv_bytes: bytes) -> str:
    candidates: List[Tuple[str, str]] = []
    for enc in ["utf-8-sig", "utf-8", "cp949", "euc-kr"]:
        try:
            text = csv_bytes.decode(enc)
            candidates.append((enc, text))
        except Exception:
            continue

    if not candidates:
        return csv_bytes.decode("latin1", errors="replace")

    def score(text: str) -> Tuple[int, int, int]:
        sample = text[:50000]
        replacement = sample.count("\ufffd") + sample.count("?")
        hangul = sum(1 for ch in sample if "\uac00" <= ch <= "\ud7a3")
        cjk = sum(1 for ch in sample if "\u4e00" <= ch <= "\u9fff")
        # Prefer lower replacement, higher Hangul, lower unexpected CJK
        return (replacement, -hangul, cjk)

    best_text = min(candidates, key=lambda x: score(x[1]))[1]
    return best_text


def _parse_csv_rows(csv_text: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    reader = csv.DictReader(csv_text.splitlines())
    for row in reader:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k or "").strip(): (str(v).strip() if v is not None else "") for k, v in row.items()}
        if cleaned:
            rows.append(cleaned)
    return rows


def _get_text(url: str, headers: Dict[str, str], timeout_sec: int) -> str:
    def _call() -> Any:
        import requests

        resp = requests.get(url, headers=headers, timeout=timeout_sec)
        resp.raise_for_status()
        return resp

    response = retry(_call, attempts=3, base_delay=1.0, max_delay=6.0)
    return response.text


def _get_bytes(url: str, headers: Dict[str, str], timeout_sec: int) -> bytes:
    def _call() -> Any:
        import requests

        resp = requests.get(url, headers=headers, timeout=timeout_sec)
        resp.raise_for_status()
        return resp

    response = retry(_call, attempts=3, base_delay=1.0, max_delay=6.0)
    return bytes(response.content)


def _resolve_file_download_url(file_url: str, timeout_sec: int) -> str:
    file_url = str(file_url or "").strip()
    if not file_url:
        raise ValueError("PUBLIC_DATA_FILE_URL is required for file mode")

    if "/file/download/" in file_url:
        return file_url

    if not file_url.endswith("/info"):
        # Best effort fallback for known localdata path style
        return file_url.rstrip("/") + "/download"

    headers = {
        "User-Agent": DEFAULT_UA,
        "Referer": "https://www.data.go.kr/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
    }
    html = _get_text(file_url, headers=headers, timeout_sec=timeout_sec)

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    target = soup.select_one(".download-btn[data-download-urls]")
    if target:
        raw = str(target.get("data-download-urls") or "").strip()
        if raw:
            first = raw.split("|")[0].strip()
            return urljoin(file_url, first)

    for a in soup.select("a[href]"):
        href = str(a.get("href") or "").strip()
        if "/file/download/" in href:
            return urljoin(file_url, href)

    raise ValueError(f"Could not resolve download URL from file page: {file_url}")


def _fetch_file_rows(config: "PublicSeedUpdateConfig") -> List[Dict[str, Any]]:
    if not config.file_url:
        raise ValueError("PUBLIC_DATA_FILE_URL (or PUBLIC_DATA_ENDPOINT) is required for file mode")

    download_url = _resolve_file_download_url(config.file_url, timeout_sec=config.timeout_sec)

    headers = {
        "User-Agent": DEFAULT_UA,
        "Referer": config.file_url,
        "Accept": "*/*",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
    }
    content = _get_bytes(download_url, headers=headers, timeout_sec=config.timeout_sec)
    text = _decode_csv_bytes(content)
    return _parse_csv_rows(text)


@dataclass
class PublicSeedUpdateConfig:
    endpoint: str
    api_key: str
    data_root: str
    output_path: str
    part: int = -1
    page_size: int = 200
    max_pages: int = 100
    timeout_sec: int = 20
    response_format: str = "auto"
    backup_existing: bool = True
    include_closed: bool = False
    keywords: Tuple[str, ...] = ("제과", "베이커리", "빵", "디저트")
    source_kind: str = "auto"  # auto|api|file
    file_url: str = ""

    @classmethod
    def from_env(cls, data_root: str, part: int = -1) -> "PublicSeedUpdateConfig":
        endpoint = os.getenv("PUBLIC_DATA_ENDPOINT", "").strip()
        api_key = os.getenv("PUBLIC_DATA_API_KEY", "").strip() or os.getenv("PUBLIC_DATA_SERVICE_KEY", "").strip()
        file_url = os.getenv("PUBLIC_DATA_FILE_URL", "").strip() or endpoint

        keyword_raw = os.getenv("PUBLIC_DATA_KEYWORDS", "제과,베이커리,빵,디저트")
        keywords = tuple(x.strip() for x in keyword_raw.split(",") if x.strip())

        return cls(
            endpoint=endpoint,
            api_key=api_key,
            data_root=data_root,
            output_path=os.path.join(data_root, "seed", "seed_places.jsonl"),
            part=part,
            page_size=int(os.getenv("PUBLIC_DATA_PAGE_SIZE", "200")),
            max_pages=int(os.getenv("PUBLIC_DATA_MAX_PAGES", "100")),
            timeout_sec=int(os.getenv("PUBLIC_DATA_TIMEOUT_SEC", "20")),
            response_format=os.getenv("PUBLIC_DATA_RESPONSE_FORMAT", "auto").strip().lower(),
            backup_existing=os.getenv("PUBLIC_DATA_BACKUP", "1") == "1",
            include_closed=os.getenv("PUBLIC_DATA_INCLUDE_CLOSED", "0") == "1",
            keywords=keywords,
            source_kind=os.getenv("PUBLIC_DATA_SOURCE", "auto").strip().lower(),
            file_url=file_url,
        )

    def resolved_source_kind(self) -> str:
        if self.source_kind in {"api", "file"}:
            return self.source_kind

        probe = (self.file_url or self.endpoint or "").lower()
        if "file.localdata.go.kr" in probe or "/file/" in probe:
            return "file"
        return "api"

    def validate(self) -> None:
        mode = self.resolved_source_kind()
        if mode == "file":
            if not self.file_url:
                raise ValueError("PUBLIC_DATA_FILE_URL (or PUBLIC_DATA_ENDPOINT) is required for file mode")
            return

        if not self.endpoint:
            raise ValueError("PUBLIC_DATA_ENDPOINT is required for seed update")
        if not self.api_key:
            raise ValueError("PUBLIC_DATA_API_KEY (or PUBLIC_DATA_SERVICE_KEY) is required for seed update")


def _request_page(config: PublicSeedUpdateConfig, page: int) -> tuple[List[Dict[str, Any]], int | None]:
    params = {
        "serviceKey": config.api_key,
        "pageNo": page,
        "numOfRows": config.page_size,
        "page": page,
        "perPage": config.page_size,
        "type": "json",
        "returnType": "JSON",
    }

    def _call() -> Any:
        import requests

        resp = requests.get(config.endpoint, params=params, timeout=config.timeout_sec)
        resp.raise_for_status()
        return resp

    response = retry(_call, attempts=3, base_delay=1.0, max_delay=6.0)

    parse_mode = config.response_format
    content_type = str(response.headers.get("Content-Type") or "").lower()

    if parse_mode == "auto":
        parse_mode = "json" if ("json" in content_type or response.text.strip().startswith("{")) else "xml"

    if parse_mode == "json":
        payload = response.json()
        items = _extract_items_from_json(payload)
        total_count = _extract_total_count(payload)
        return items, total_count

    items = _parse_xml_items(response.text)
    return items, None


def _write_seed_jsonl(path: str, rows: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix="seed_places_", suffix=".jsonl.tmp", dir=os.path.dirname(path))
    os.close(fd)

    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def _fetch_raw_rows(config: PublicSeedUpdateConfig, logger: Any) -> tuple[List[Dict[str, Any]], int | None]:
    mode = config.resolved_source_kind()
    if mode == "file":
        rows = _fetch_file_rows(config)
        logger.info("seed update file mode rows=%s file_url=%s", len(rows), config.file_url)
        return rows, None

    raw_rows: List[Dict[str, Any]] = []
    total_count: int | None = None

    for page in range(1, config.max_pages + 1):
        page_rows, reported_total = _request_page(config, page)
        if reported_total is not None and total_count is None:
            total_count = reported_total

        if not page_rows:
            logger.info("seed update page=%s no rows; stop", page)
            break

        raw_rows.extend(page_rows)
        logger.info("seed update page=%s fetched=%s cumulative=%s", page, len(page_rows), len(raw_rows))

        if len(page_rows) < config.page_size:
            break
        if total_count is not None and len(raw_rows) >= total_count:
            break

    return raw_rows, total_count


def update_seed_from_public_data(config: PublicSeedUpdateConfig, logger: Any) -> Dict[str, Any]:
    config.validate()

    raw_rows, total_count = _fetch_raw_rows(config, logger)
    franchise_filter = FranchiseFilter.from_env(data_root=config.data_root, logger=logger)

    normalized: List[Dict[str, Any]] = []
    seen = set()
    seen_floorless = set()
    skipped_franchise = 0
    skipped_duplicate = 0

    for row in raw_rows:
        if not config.include_closed and not _business_open(row):
            continue
        if not _matches_keyword(row, config.keywords):
            continue

        seed = _row_to_seed(row)
        if not seed:
            continue

        if config.part in {0, 1, 2, 3, 4, 5} and not in_part(seed, config.part):
            continue

        key = _seed_key(seed)
        if key in seen:
            skipped_duplicate += 1
            continue

        floorless_key = _seed_floorless_key(seed)
        if floorless_key in seen_floorless:
            skipped_duplicate += 1
            continue

        seen.add(key)
        seen_floorless.add(floorless_key)

        if franchise_filter.is_franchise(seed):
            skipped_franchise += 1
            continue

        normalized.append(seed)

    previous_exists = os.path.exists(config.output_path)
    backup_path = None
    if previous_exists and config.backup_existing:
        backup_path = os.path.join(
            os.path.dirname(config.output_path),
            f"seed_places.backup_{_now_tag()}.jsonl",
        )
        os.replace(config.output_path, backup_path)

    _write_seed_jsonl(config.output_path, normalized)

    stats = {
        "source_kind": config.resolved_source_kind(),
        "endpoint": config.endpoint,
        "file_url": config.file_url,
        "fetched_rows": len(raw_rows),
        "written_rows": len(normalized),
        "output_path": config.output_path,
        "backup_path": backup_path,
        "part_filter": config.part,
        "total_count_reported": total_count,
        "skipped_franchise_rows": skipped_franchise,
        "skipped_duplicate_rows": skipped_duplicate,
    }
    logger.info(
        "seed update complete fetched=%s written=%s skipped_franchise=%s skipped_duplicate=%s output=%s",
        len(raw_rows),
        len(normalized),
        skipped_franchise,
        skipped_duplicate,
        config.output_path,
    )
    return stats





