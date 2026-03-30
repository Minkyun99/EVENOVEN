from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple


def _safe_str(value: Any, default: str = "") -> str:
    if value is None:
        return default
    try:
        s = str(value).strip()
        return s if s else default
    except Exception:
        return default


def _safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "None"):
        return default
    try:
        return float(value)
    except Exception:
        return default


def _safe_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    if value in (None, "", "None"):
        return default
    try:
        return int(value)
    except Exception:
        try:
            return int(float(value))
        except Exception:
            return default

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple


def _json_unwrap(value: Any, max_depth: int = 3) -> Any:
    """
    BigQuery JSON_EXTRACT 결과처럼
    - '{"a":1}'
    - '"{\\"a\\":1}"'
    - '["x","y"]'
    - '"[\\"x\\", \\"y\\"]"'
    처럼 들어오는 이중/삼중 JSON 문자열을 안전하게 언랩한다.
    """
    cur = value
    for _ in range(max_depth):
        if not isinstance(cur, str):
            return cur

        s = cur.strip()
        if not s:
            return s

        try:
            loaded = json.loads(s)
        except Exception:
            return cur

        # 더 이상 문자열이 아니면 종료
        if not isinstance(loaded, str):
            return loaded

        # 문자열이면 한 번 더 벗겨본다
        cur = loaded

    return cur


def _safe_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value

    value = _json_unwrap(value)
    if isinstance(value, dict):
        return value

    if isinstance(value, str):
        s = value.strip()
        if not s:
            return {}
        try:
            loaded = json.loads(s)
            return loaded if isinstance(loaded, dict) else {}
        except Exception:
            return {}

    return {}


def _safe_list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value

    value = _json_unwrap(value)
    if isinstance(value, list):
        return value

    if isinstance(value, str):
        s = value.strip()
        if not s:
            return []
        try:
            loaded = json.loads(s)
            return loaded if isinstance(loaded, list) else []
        except Exception:
            return []

    return []

def _clean_text_tokens(items: Optional[List[Any]]) -> List[str]:
    if not items:
        return []

    result: List[str] = []
    seen = set()
    for item in items:
        s = _safe_str(item)
        if not s:
            continue
        if s in seen:
            continue
        seen.add(s)
        result.append(s)
    return result


def _dedupe_preserve_order(items: List[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for item in items:
        if not item:
            continue
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def _first_non_empty(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", [], {}, "None"):
            return value
    return None


def _get_nested(d: Dict[str, Any], *path: str) -> Any:
    cur: Any = d
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur


def _normalize_review_keywords(value: Any) -> List[Dict[str, Any]]:
    raw_list = _safe_list(value)
    result: List[Dict[str, Any]] = []

    for item in raw_list:
        if isinstance(item, dict):
            keyword = _safe_str(item.get("keyword"))
            if not keyword:
                continue
            result.append(
                {
                    "keyword": keyword,
                    "count": _safe_int(item.get("count"), 0) or 0,
                }
            )
        else:
            keyword = _safe_str(item)
            if keyword:
                result.append({"keyword": keyword, "count": 0})

    return result


def _normalize_keywords(value: Any) -> List[str]:
    if isinstance(value, dict):
        merged: List[str] = []
        for v in value.values():
            if isinstance(v, list):
                merged.extend([_safe_str(x) for x in v])
            elif isinstance(v, str):
                merged.extend(_safe_list(v))
        return _dedupe_preserve_order([x for x in _clean_text_tokens(merged) if x])

    return _clean_text_tokens(_safe_list(value))


def _normalize_keyword_details(value: Any) -> Dict[str, Any]:
    data = _safe_dict(value)
    result: Dict[str, Any] = {}

    for key, val in data.items():
        if isinstance(val, list):
            result[key] = _clean_text_tokens(val)
        elif isinstance(val, dict):
            result[key] = val
        else:
            parsed_list = _safe_list(val)
            parsed_dict = _safe_dict(val)

            if parsed_list:
                result[key] = _clean_text_tokens(parsed_list)
            elif parsed_dict:
                result[key] = parsed_dict
            else:
                s = _safe_str(val)
                result[key] = s if s else val

    if "final_keywords" not in result or not isinstance(result.get("final_keywords"), list):
        result["final_keywords"] = []

    if "keyword_stats" not in result or not isinstance(result.get("keyword_stats"), dict):
        result["keyword_stats"] = {}

    result["final_keywords"] = _clean_text_tokens(result["final_keywords"])
    return result


def _normalize_waiting_prediction(value: Any) -> Dict[str, Any]:
    return _safe_dict(value)


def _pick_lat(raw: Dict[str, Any]) -> Optional[float]:
    candidates = [
        raw.get("latitude"),
        raw.get("lat"),
        raw.get("y"),
        _get_nested(raw, "location", "latitude"),
        _get_nested(raw, "location", "lat"),
        _get_nested(raw, "location", "y"),
        _get_nested(raw, "coord", "latitude"),
        _get_nested(raw, "coord", "lat"),
        _get_nested(raw, "coord", "y"),
        _get_nested(raw, "coords", "latitude"),
        _get_nested(raw, "coords", "lat"),
        _get_nested(raw, "coords", "y"),
        _get_nested(raw, "position", "latitude"),
        _get_nested(raw, "position", "lat"),
        _get_nested(raw, "position", "y"),
    ]
    for value in candidates:
        parsed = _safe_float(value, None)
        if parsed is not None:
            return parsed
    return None


def _pick_lon(raw: Dict[str, Any]) -> Optional[float]:
    candidates = [
        raw.get("longitude"),
        raw.get("lng"),
        raw.get("lon"),
        raw.get("x"),
        _get_nested(raw, "location", "longitude"),
        _get_nested(raw, "location", "lng"),
        _get_nested(raw, "location", "lon"),
        _get_nested(raw, "location", "x"),
        _get_nested(raw, "coord", "longitude"),
        _get_nested(raw, "coord", "lng"),
        _get_nested(raw, "coord", "lon"),
        _get_nested(raw, "coord", "x"),
        _get_nested(raw, "coords", "longitude"),
        _get_nested(raw, "coords", "lng"),
        _get_nested(raw, "coords", "lon"),
        _get_nested(raw, "coords", "x"),
        _get_nested(raw, "position", "longitude"),
        _get_nested(raw, "position", "lng"),
        _get_nested(raw, "position", "lon"),
        _get_nested(raw, "position", "x"),
    ]
    for value in candidates:
        parsed = _safe_float(value, None)
        if parsed is not None:
            return parsed
    return None


def _pick_region(raw: Dict[str, Any]) -> str:
    return _safe_str(
        _first_non_empty(
            raw.get("region"),
            raw.get("city"),
            raw.get("sido"),
            raw.get("_city"),
            _get_nested(raw, "address_info", "region"),
        )
    )


def _pick_district(raw: Dict[str, Any]) -> str:
    return _safe_str(
        _first_non_empty(
            raw.get("district"),
            raw.get("sigungu"),
            raw.get("gu"),
            raw.get("_district"),
            _get_nested(raw, "address_info", "district"),
        )
    )


def _pick_dong(raw: Dict[str, Any]) -> str:
    return _safe_str(
        _first_non_empty(
            raw.get("dong"),
            raw.get("emd"),
            raw.get("legal_dong"),
            raw.get("administrative_dong"),
            _get_nested(raw, "address_info", "dong"),
        )
    )


def _pick_address(raw: Dict[str, Any]) -> str:
    return _safe_str(
        _first_non_empty(
            raw.get("address"),
            raw.get("road_address"),
            raw.get("jibun_address"),
            _get_nested(raw, "address_info", "address"),
            _get_nested(raw, "address_info", "road_address"),
            _get_nested(raw, "address_info", "jibun_address"),
        )
    )


def _pick_road_address(raw: Dict[str, Any]) -> str:
    return _safe_str(
        _first_non_empty(
            raw.get("road_address"),
            _get_nested(raw, "address_info", "road_address"),
        )
    )


def _pick_jibun_address(raw: Dict[str, Any]) -> str:
    return _safe_str(
        _first_non_empty(
            raw.get("jibun_address"),
            _get_nested(raw, "address_info", "jibun_address"),
        )
    )


def _split_region_district_from_snapshot_district(value: Any) -> Tuple[str, str]:
    """
    snapshot top-level district가 '부산광역시 사하구'처럼 들어오는 경우 분리.
    """
    s = _safe_str(value)
    if not s:
        return "", ""

    parts = s.split()
    if len(parts) >= 2:
        return parts[0], parts[1]

    return "", s


def _derive_region_from_addresses(road_address: str, jibun_address: str) -> str:
    for src in [road_address, jibun_address]:
        s = _safe_str(src)
        if not s:
            continue
        parts = s.split()
        if len(parts) >= 1:
            return parts[0]
    return ""


def _derive_district_from_addresses(road_address: str, jibun_address: str) -> str:
    for src in [road_address, jibun_address]:
        s = _safe_str(src)
        if not s:
            continue
        parts = s.split()
        if len(parts) >= 2:
            return parts[1]
    return ""


def _derive_dong_from_addresses(road_address: str, jibun_address: str) -> str:
    for src in [road_address, jibun_address]:
        s = _safe_str(src)
        if not s:
            continue
        parts = s.split()
        for token in parts:
            if token.endswith(("동", "읍", "면", "리", "가")):
                return token
    return ""


def _merge_seed_and_raw(seed: Dict[str, Any], raw: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(raw or {})

    for k, v in (seed or {}).items():
        if v not in (None, "", [], {}, "None"):
            merged[k] = v
        elif k not in merged:
            merged[k] = v

    embedded_raw = _safe_dict(merged.get("raw_data"))
    if embedded_raw:
        for field_name in ("review_keywords", "keywords", "keyword_details", "waiting_prediction", "waiting"):
            if merged.get(field_name) in (None, "", [], {}, "None") and embedded_raw.get(field_name) not in (
                None,
                "",
                [],
                {},
                "None",
            ):
                merged[field_name] = embedded_raw.get(field_name)

    return merged


@dataclass
class CanonicalBakeryRecord:
    bakery_id: str = ""
    id: str = ""
    batch_id: str = ""
    source: str = "bigquery_snapshot"

    name: str = ""
    bakery_name: str = ""
    category: str = ""

    region: str = ""
    district: str = ""
    dong: str = ""

    address: str = ""
    road_address: str = ""
    jibun_address: str = ""

    latitude: Optional[float] = None
    longitude: Optional[float] = None

    phone: str = ""
    url: str = ""
    slug: str = ""
    slug_en: str = ""
    slug_ko: str = ""

    business_hours_raw: str = ""
    businessHours: Any = None
    monday: str = ""
    tuesday: str = ""
    wednesday: str = ""
    thursday: str = ""
    friday: str = ""
    saturday: str = ""
    sunday: str = ""

    rating: Optional[float] = None
    review_count: Optional[int] = None

    review_keywords: List[Dict[str, Any]] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    keyword_details: Dict[str, Any] = field(default_factory=lambda: {"final_keywords": [], "keyword_stats": {}})
    waiting_prediction: Dict[str, Any] = field(default_factory=dict)

    final_keywords: List[str] = field(default_factory=list)
    raw_data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["_doc_id"] = self.id or self.bakery_id
        data["lat"] = self.latitude
        data["lon"] = self.longitude
        data["lng"] = self.longitude
        data["_city"] = self.region
        data["_district"] = self.district
        data["bakeryId"] = self.bakery_id
        data["roadAddress"] = self.road_address
        data["jibunAddress"] = self.jibun_address
        data["reviewCount"] = self.review_count
        data["waitingPrediction"] = self.waiting_prediction
        return data

    def to_metadata(self) -> Dict[str, Any]:
        return self.to_dict()

    def to_document_text(self) -> str:
        review_keyword_text = ", ".join(
            [
                f"{item.get('keyword')}:{item.get('count', 0)}"
                for item in self.review_keywords
                if isinstance(item, dict) and _safe_str(item.get("keyword"))
            ]
        )

        keyword_text = ", ".join(self.keywords)
        final_keyword_text = ", ".join(self.final_keywords)
        waiting_text = json.dumps(self.waiting_prediction, ensure_ascii=False) if self.waiting_prediction else ""

        area_text = " ".join([x for x in [self.region, self.district, self.dong] if _safe_str(x)]).strip()

        lines = [
            f"빵집 이름: {self.name}" if self.name else "",
            f"카테고리: {self.category}" if self.category else "",
            f"주소: {self.address}" if self.address else "",
            f"도로명주소: {self.road_address}" if self.road_address else "",
            f"지번주소: {self.jibun_address}" if self.jibun_address else "",
            f"지역구: {area_text}" if area_text else "",
            f"영업시간: {self.business_hours_raw}" if self.business_hours_raw else "",
            f"평점: {self.rating}" if self.rating is not None else "",
            f"리뷰수: {self.review_count}" if self.review_count is not None else "",
            f"키워드: {keyword_text}" if keyword_text else "",
            f"최종 키워드: {final_keyword_text}" if final_keyword_text else "",
            f"리뷰 키워드: {review_keyword_text}" if review_keyword_text else "",
            f"대기 예측: {waiting_text}" if waiting_text else "",
        ]
        return "\n".join([line for line in lines if line]).strip()

    def to_vector_item(self) -> Dict[str, Any]:
        return {
            "id": self.id or self.bakery_id,
            "bakery_id": self.bakery_id or self.id,
            "batch_id": self.batch_id,
            "name": self.name,
            "region": self.region,
            "district": self.district,
            "dong": self.dong,
            "address": self.address,
            "road_address": self.road_address,
            "jibun_address": self.jibun_address,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "document": self.to_document_text(),
            "metadata": self.to_metadata(),
        }


def normalize_bakery_record(
    *,
    raw_data: Dict[str, Any],
    bakery_id: Any,
    batch_id: Any,
    place_name: Any = None,
    source: str = "bigquery_snapshot",
    seed: Optional[Dict[str, Any]] = None,
) -> CanonicalBakeryRecord:
    raw = _safe_dict(raw_data)
    seed_data = _safe_dict(seed)
    merged = _merge_seed_and_raw(seed_data, raw)

    review_keywords = _normalize_review_keywords(
        _first_non_empty(
            merged.get("review_keywords"),
            _get_nested(merged, "raw_data", "review_keywords"),
        )
    )
    keywords = _normalize_keywords(
        _first_non_empty(
            merged.get("keywords"),
            _get_nested(merged, "raw_data", "keywords"),
        )
    )
    keyword_details = _normalize_keyword_details(
        _first_non_empty(
            merged.get("keyword_details"),
            _get_nested(merged, "raw_data", "keyword_details"),
        )
    )
    waiting_prediction = _normalize_waiting_prediction(
        _first_non_empty(
            merged.get("waiting_prediction"),
            merged.get("waiting"),
            _get_nested(merged, "raw_data", "waiting_prediction"),
            _get_nested(merged, "raw_data", "waiting"),
        )
    )

    raw_final_keywords = _safe_list(keyword_details.get("final_keywords"))

    review_keyword_tokens: List[str] = []
    for item in review_keywords:
        if not isinstance(item, dict):
            continue
        kw = _safe_str(item.get("keyword"))
        if kw:
            review_keyword_tokens.append(kw)

    final_keywords = _clean_text_tokens(
        list(raw_final_keywords or [])
        + list(keywords or [])
        + review_keyword_tokens
    )

    bakery_id_str = _safe_str(_first_non_empty(bakery_id, merged.get("bakery_id"), merged.get("bakeryId"), merged.get("id")))
    name = _safe_str(_first_non_empty(place_name, merged.get("name"), merged.get("bakery_name"), merged.get("bakeryName"), merged.get("title")))

    seed_region, seed_district = _split_region_district_from_snapshot_district(seed_data.get("district"))

    road_address = _safe_str(_first_non_empty(seed_data.get("road_address"), merged.get("road_address"), _pick_road_address(merged)))
    jibun_address = _safe_str(_first_non_empty(seed_data.get("jibun_address"), merged.get("jibun_address"), _pick_jibun_address(merged)))

    region = _safe_str(
        _first_non_empty(
            merged.get("region"),
            seed_region,
            _pick_region(merged),
            _derive_region_from_addresses(road_address, jibun_address),
        )
    )

    district = _safe_str(
        _first_non_empty(
            merged.get("district"),
            seed_district,
            _pick_district(merged),
            _derive_district_from_addresses(road_address, jibun_address),
        )
    )

    dong = _safe_str(
        _first_non_empty(
            merged.get("dong"),
            _pick_dong(merged),
            _derive_dong_from_addresses(road_address, jibun_address),
        )
    )

    address = _safe_str(
        _first_non_empty(
            merged.get("address"),
            road_address,
            jibun_address,
            _pick_address(merged),
        )
    )

    latitude = _pick_lat(merged)
    longitude = _pick_lon(merged)

    rating = _safe_float(
        _first_non_empty(
            merged.get("rating"),
            merged.get("float_rate"),
            merged.get("text_rate"),
        ),
        None,
    )

    review_count = _safe_int(
        _first_non_empty(
            merged.get("review_count"),
            merged.get("reviewCount"),
        ),
        None,
    )

    record = CanonicalBakeryRecord(
        bakery_id=bakery_id_str,
        id=bakery_id_str,
        batch_id=_safe_str(_first_non_empty(batch_id, merged.get("batch_id"))),
        source=_safe_str(source, "bigquery_snapshot"),

        name=name,
        bakery_name=_safe_str(_first_non_empty(merged.get("bakery_name"), merged.get("bakeryName"), name)),
        category=_safe_str(merged.get("category")),

        region=region,
        district=district,
        dong=dong,

        address=address,
        road_address=road_address,
        jibun_address=jibun_address,

        latitude=latitude,
        longitude=longitude,

        phone=_safe_str(merged.get("phone")),
        url=_safe_str(merged.get("url")),
        slug=_safe_str(merged.get("slug")),
        slug_en=_safe_str(merged.get("slug_en")),
        slug_ko=_safe_str(merged.get("slug_ko")),

        business_hours_raw=_safe_str(
            _first_non_empty(
                merged.get("business_hours_raw"),
                merged.get("businessHoursRaw"),
            )
        ),
        businessHours=_first_non_empty(merged.get("businessHours"), merged.get("business_hours")),
        monday=_safe_str(_first_non_empty(seed_data.get("monday"), merged.get("monday"))),
        tuesday=_safe_str(_first_non_empty(seed_data.get("tuesday"), merged.get("tuesday"))),
        wednesday=_safe_str(_first_non_empty(seed_data.get("wednesday"), merged.get("wednesday"))),
        thursday=_safe_str(_first_non_empty(seed_data.get("thursday"), merged.get("thursday"))),
        friday=_safe_str(_first_non_empty(seed_data.get("friday"), merged.get("friday"))),
        saturday=_safe_str(_first_non_empty(seed_data.get("saturday"), merged.get("saturday"))),
        sunday=_safe_str(_first_non_empty(seed_data.get("sunday"), merged.get("sunday"))),

        rating=rating,
        review_count=review_count,

        review_keywords=review_keywords,
        keywords=keywords,
        keyword_details=keyword_details,
        waiting_prediction=waiting_prediction,

        final_keywords=final_keywords,
        raw_data=merged,
    )

    target_name = _safe_str(
    _first_non_empty(
        place_name,
        merged.get("name"),
        merged.get("place_name"),
        merged.get("bakery_name"),
    )
)


    return record


def flatten_canonical_metadata(
    metadata: Dict[str, Any],
    *,
    doc_id: Optional[str] = None,
    score: Optional[float] = None,
) -> Dict[str, Any]:
    data = _safe_dict(metadata)

    record = normalize_bakery_record(
        raw_data=data,
        bakery_id=_first_non_empty(data.get("bakery_id"), data.get("id"), doc_id),
        batch_id=data.get("batch_id"),
        place_name=_first_non_empty(data.get("name"), data.get("bakery_name")),
        source=_safe_str(data.get("source"), "pgvector"),
    ).to_dict()

    for k, v in data.items():
        if record.get(k) in (None, "", [], {}):
            record[k] = v

    record["id"] = _safe_str(_first_non_empty(record.get("id"), record.get("bakery_id"), doc_id))
    record["bakery_id"] = _safe_str(_first_non_empty(record.get("bakery_id"), record.get("id"), doc_id))
    record["_doc_id"] = _safe_str(_first_non_empty(doc_id, record.get("_doc_id"), record.get("id")))

    if score is not None:
        record["_score"] = float(score)
        record["_similarity"] = float(score)

    return record


def normalize_vector_upload_item(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    업로드 payload가 아래 둘 중 어느 형태여도 canonical vector item으로 변환한다.

    1) {"id","document","metadata"} 중심 형태
    2) BigQuery row/view_for_vector row 그대로 들어온 형태
    """
    payload = item if isinstance(item, dict) else {}

    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        metadata = _safe_dict(metadata)

    payload_raw_data = _safe_dict(payload.get("raw_data"))
    metadata_raw_data = _safe_dict(metadata.get("raw_data"))

    merged_source: Dict[str, Any] = {}
    merged_source.update(payload_raw_data)
    merged_source.update(metadata_raw_data)
    merged_source.update(payload)
    merged_source.update(metadata)

    # 키워드 관련 필드는 explicit fallback 우선순위를 다시 태운다.
    review_keywords_value = _first_non_empty(
        payload.get("review_keywords"),
        metadata.get("review_keywords"),
        payload_raw_data.get("review_keywords"),
        metadata_raw_data.get("review_keywords"),
        merged_source.get("review_keywords"),
    )
    keywords_value = _first_non_empty(
        payload.get("keywords"),
        metadata.get("keywords"),
        payload_raw_data.get("keywords"),
        metadata_raw_data.get("keywords"),
        merged_source.get("keywords"),
    )
    keyword_details_value = _first_non_empty(
        payload.get("keyword_details"),
        metadata.get("keyword_details"),
        payload_raw_data.get("keyword_details"),
        metadata_raw_data.get("keyword_details"),
        merged_source.get("keyword_details"),
    )
    waiting_prediction_value = _first_non_empty(
        payload.get("waiting_prediction"),
        payload.get("waiting"),
        metadata.get("waiting_prediction"),
        metadata.get("waiting"),
        payload_raw_data.get("waiting_prediction"),
        payload_raw_data.get("waiting"),
        metadata_raw_data.get("waiting_prediction"),
        metadata_raw_data.get("waiting"),
        merged_source.get("waiting_prediction"),
        merged_source.get("waiting"),
    )

    merged_source["review_keywords"] = review_keywords_value
    merged_source["keywords"] = keywords_value
    merged_source["keyword_details"] = keyword_details_value
    merged_source["waiting_prediction"] = waiting_prediction_value

    record = normalize_bakery_record(
        raw_data=merged_source,
        bakery_id=_first_non_empty(
            payload.get("id"),
            payload.get("bakery_id"),
            payload.get("bakeryId"),
            metadata.get("id"),
            metadata.get("bakery_id"),
            metadata.get("bakeryId"),
        ),
        batch_id=_first_non_empty(
            payload.get("batch_id"),
            metadata.get("batch_id"),
            payload_raw_data.get("batch_id"),
            metadata_raw_data.get("batch_id"),
        ),
        place_name=_first_non_empty(
            payload.get("name"),
            metadata.get("name"),
            payload.get("bakery_name"),
            metadata.get("bakery_name"),
        ),
        source=_safe_str(
            _first_non_empty(
                payload.get("source"),
                metadata.get("source"),
                "upload_api",
            )
        ),
        seed=payload,
    )

    vector_item = record.to_vector_item()

    incoming_document = _safe_str(payload.get("document"))
    if incoming_document:
        vector_item["document"] = incoming_document

    vector_item["metadata"]["review_keywords"] = record.review_keywords
    vector_item["metadata"]["keywords"] = record.keywords
    vector_item["metadata"]["keyword_details"] = record.keyword_details
    vector_item["metadata"]["waiting_prediction"] = record.waiting_prediction
    vector_item["metadata"]["final_keywords"] = record.final_keywords

    return vector_item