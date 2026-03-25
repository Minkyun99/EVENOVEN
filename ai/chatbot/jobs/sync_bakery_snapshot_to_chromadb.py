import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from dotenv import load_dotenv
from google.cloud import bigquery
from google.oauth2 import service_account

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

LATEST_SNAPSHOT_QUERY = """
SELECT *
FROM `evenoven.evenoven_dataset.bakery_snapshot`
WHERE batch_id = (
    SELECT MAX(batch_id)
    FROM `evenoven.evenoven_dataset.bakery_snapshot`
)
"""

BASE_KEYWORDS_QUERY = """
SELECT category, keyword, is_active, priority
FROM `evenoven.evenoven_dataset.base_keywords`
WHERE is_active IS NULL OR is_active = TRUE
ORDER BY category, priority, keyword
"""


@dataclass
class SyncResult:
    fetched_rows: int
    uploaded_count: int
    chromadb_upserted_count: int
    collection_name: str
    batch_id: Optional[int]


def first_non_empty(row: Dict[str, Any], keys: Sequence[str], default: Any = None) -> Any:
    for key in keys:
        if key in row:
            value = row.get(key)
            if value is None:
                continue
            if isinstance(value, str) and not value.strip():
                continue
            return value
    return default


def compact_text(text: Any) -> str:
    if text is None:
        return ""
    s = str(text).replace("\n", " ").replace("\r", " ")
    return " ".join(s.split()).strip()


def try_parse_json_like(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    raw = value.strip()
    if not raw:
        return value
    if (raw.startswith("{") and raw.endswith("}")) or (raw.startswith("[") and raw.endswith("]")):
        try:
            return json.loads(raw)
        except Exception:
            return value
    return value


def as_list(value: Any) -> List[str]:
    if value is None:
        return []

    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]

    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        if raw.startswith("[") and raw.endswith("]"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x).strip()]
            except Exception:
                pass
        for sep in [",", "|", "/"]:
            if sep in raw:
                return [part.strip() for part in raw.split(sep) if part.strip()]
        return [raw]

    return [str(value).strip()] if str(value).strip() else []


def safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def safe_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(float(value))
    except Exception:
        return None


def normalize_runtime_bakery(row: Dict[str, Any]) -> Dict[str, Any]:
    bakery: Dict[str, Any] = {}
    for key, value in row.items():
        bakery[key] = try_parse_json_like(value)

    list_like_fields = [
        "keywords", "review_keywords", "tags",
        "menu_names", "menus", "menu", "대표메뉴",
        "reviews", "review_texts", "sample_reviews",
    ]
    for field in list_like_fields:
        if field in bakery:
            bakery[field] = as_list(bakery.get(field))

    for field in ["business_hours", "opening_hours", "hours", "keyword_details"]:
        if field in bakery:
            bakery[field] = try_parse_json_like(bakery.get(field))

    alias_map = {
        "name": ["bakery_name", "name", "store_name", "place_name"],
        "slug": ["slug", "bakery_slug", "slug_en"],
        "district": ["district", "gu", "sigungu"],
        "region": ["region", "city", "sido"],
        "dong": ["dong", "emd_name"],
        "address": ["address", "road_address", "full_address"],
        "latitude": ["latitude", "lat", "y"],
        "longitude": ["longitude", "lng", "lon", "x"],
        "rating": ["rating", "avg_rating", "score"],
        "review_count": ["review_count", "reviews_count", "total_review_count"],
    }
    for target, candidates in alias_map.items():
        if bakery.get(target) is None:
            bakery[target] = first_non_empty(bakery, candidates)

    if bakery.get("keywords") is None:
        bakery["keywords"] = as_list(first_non_empty(bakery, ["review_keywords", "tags"]))
    if bakery.get("menus") is None:
        bakery["menus"] = as_list(first_non_empty(bakery, ["menu_names", "menu", "대표메뉴"]))

    return bakery


def prepare_runtime_bakeries(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [normalize_runtime_bakery(row) for row in rows]


def stable_document_id(row: Dict[str, Any]) -> str:
    bakery_id = first_non_empty(row, ["bakery_id", "id", "bakery_uuid"])
    if bakery_id is not None:
        bakery_id_text = compact_text(bakery_id)
        if bakery_id_text:
            return f"bakery:{bakery_id_text}"

    slug = first_non_empty(row, ["slug", "bakery_slug", "slug_en"])
    if slug is not None:
        slug_text = compact_text(slug)
        if slug_text:
            return f"slug:{slug_text}"

    name = first_non_empty(row, ["bakery_name", "name", "store_name", "place_name"], "")
    address = first_non_empty(row, ["address", "road_address", "full_address"], "")
    digest = hashlib.sha1(f"{name}|{address}".encode("utf-8")).hexdigest()[:20]
    return f"bakery:sha1:{digest}"


def build_bakery_document(row: Dict[str, Any]) -> str:
    bakery_id = first_non_empty(row, ["bakery_id", "id", "bakery_uuid"])
    name = first_non_empty(row, ["bakery_name", "name", "store_name", "place_name"])
    branch_name = first_non_empty(row, ["branch_name", "branch"])
    slug = first_non_empty(row, ["slug", "bakery_slug", "slug_en"])
    region = first_non_empty(row, ["region", "city", "sido"])
    district = first_non_empty(row, ["district", "gu", "sigungu"])
    dong = first_non_empty(row, ["dong", "emd_name"])
    address = first_non_empty(row, ["address", "road_address", "full_address"])
    rating = first_non_empty(row, ["rating", "avg_rating", "score"])
    review_count = first_non_empty(row, ["review_count", "reviews_count", "total_review_count"])
    summary = first_non_empty(row, ["summary", "description", "intro", "store_summary"])
    business_hours = first_non_empty(row, ["business_hours", "opening_hours", "hours"])
    phone = first_non_empty(row, ["phone", "phone_number", "tel"])
    latitude = first_non_empty(row, ["latitude", "lat", "y"])
    longitude = first_non_empty(row, ["longitude", "lng", "lon", "x"])

    menus = as_list(first_non_empty(row, ["menu_names", "menus", "menu", "대표메뉴"]))
    keywords = as_list(first_non_empty(row, ["keywords", "review_keywords", "tags"]))
    review_texts = as_list(first_non_empty(row, ["reviews", "review_texts", "sample_reviews"]))

    parts: List[str] = []

    if name:
        parts.append(f"빵집 이름은 {name}{' ' + str(branch_name) if branch_name else ''}입니다.")
    if bakery_id is not None:
        parts.append(f"빵집 식별자는 {bakery_id}입니다.")
    if slug:
        parts.append(f"매장 slug 는 {slug}입니다.")

    location_tokens = [token for token in [region, district, dong] if compact_text(token)]
    if location_tokens:
        parts.append(f"지역은 {' '.join(map(str, location_tokens))}입니다.")

    if address:
        parts.append(f"주소는 {address}입니다.")
    if latitude is not None and longitude is not None:
        parts.append(f"좌표는 위도 {latitude}, 경도 {longitude}입니다.")
    if menus:
        parts.append(f"대표 메뉴는 {', '.join(menus[:12])}입니다.")
    if keywords:
        parts.append(f"리뷰 키워드는 {', '.join(keywords[:20])}입니다.")
    if rating is not None:
        if review_count is not None:
            parts.append(f"평점은 {rating}이고 리뷰 수는 {review_count}입니다.")
        else:
            parts.append(f"평점은 {rating}입니다.")
    elif review_count is not None:
        parts.append(f"리뷰 수는 {review_count}입니다.")
    if business_hours:
        if isinstance(business_hours, dict):
            parts.append(f"영업시간 정보는 {json.dumps(business_hours, ensure_ascii=False)}입니다.")
        else:
            parts.append(f"영업시간 정보는 {business_hours}입니다.")
    if phone:
        parts.append(f"전화번호는 {phone}입니다.")
    if summary:
        parts.append(f"설명은 {compact_text(summary)}입니다.")
    if review_texts:
        parts.append(f"리뷰 예시는 {' / '.join(compact_text(x) for x in review_texts[:5])} 입니다.")

    return compact_text(" ".join(part for part in parts if compact_text(part)))


def build_metadata(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "bakery_id": compact_text(first_non_empty(row, ["bakery_id", "id", "bakery_uuid"])),
        "batch_id": safe_int(first_non_empty(row, ["batch_id"])),
        "slug": compact_text(first_non_empty(row, ["slug", "bakery_slug", "slug_en"])),
        "name": compact_text(first_non_empty(row, ["bakery_name", "name", "store_name", "place_name"])),
        "branch_name": compact_text(first_non_empty(row, ["branch_name", "branch"])),
        "region": compact_text(first_non_empty(row, ["region", "city", "sido"])),
        "district": compact_text(first_non_empty(row, ["district", "gu", "sigungu"])),
        "dong": compact_text(first_non_empty(row, ["dong", "emd_name"])),
        "address": compact_text(first_non_empty(row, ["address", "road_address", "full_address"])),
        "latitude": safe_float(first_non_empty(row, ["latitude", "lat", "y"])),
        "longitude": safe_float(first_non_empty(row, ["longitude", "lng", "lon", "x"])),
        "rating": safe_float(first_non_empty(row, ["rating", "avg_rating", "score"])),
        "review_count": safe_int(first_non_empty(row, ["review_count", "reviews_count", "total_review_count"])),
        "menus": as_list(first_non_empty(row, ["menu_names", "menus", "menu", "대표메뉴"])),
        "keywords": as_list(first_non_empty(row, ["keywords", "review_keywords", "tags"])),
    }


def dedupe_items_by_id(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    unique_map: Dict[str, Dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        doc_id = str(item.get("id") or "").strip()
        if not doc_id:
            continue
        unique_map[doc_id] = item
    return list(unique_map.values())


def run_bigquery_query_rows(*, key_path: str, project_id: str, query: str) -> List[Dict[str, Any]]:
    credentials = service_account.Credentials.from_service_account_file(key_path)
    client = bigquery.Client(project=project_id, credentials=credentials)
    query_job = client.query(query)
    rows = query_job.result()
    return [dict(row.items()) for row in rows]


def fetch_latest_snapshot_rows(*, key_path: str, project_id: str, query: str = LATEST_SNAPSHOT_QUERY) -> List[Dict[str, Any]]:
    return run_bigquery_query_rows(key_path=key_path, project_id=project_id, query=query)


def normalize_base_keywords_rows(rows: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    grouped: Dict[str, List[str]] = {}
    for row in rows:
        category_raw = row.get("category")
        keyword_raw = row.get("keyword")
        if category_raw is None or keyword_raw is None:
            continue

        category = compact_text(category_raw).lower()
        keyword = compact_text(keyword_raw)
        if not category or not keyword:
            continue

        bucket = grouped.setdefault(category, [])
        if keyword not in bucket:
            bucket.append(keyword)

    return grouped


def fetch_base_keywords_map(*, key_path: str, project_id: str, query: str = BASE_KEYWORDS_QUERY) -> Dict[str, List[str]]:
    rows = run_bigquery_query_rows(key_path=key_path, project_id=project_id, query=query)
    return normalize_base_keywords_rows(rows)


def prepare_documents(rows: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    items: List[Dict[str, Any]] = []
    batch_id: Optional[int] = None

    for row in rows:
        document = build_bakery_document(row)
        metadata = build_metadata(row)
        if not document:
            continue

        current_batch = metadata.get("batch_id")
        if batch_id is None and current_batch is not None:
            batch_id = current_batch

        items.append(
            {
                "id": stable_document_id(row),
                "document": document,
                "metadata": metadata,
            }
        )

    return dedupe_items_by_id(items), batch_id


def _get_existing_ids_from_chromadb(collection: Any) -> set:
    """
    ChromaDB collection에 현재 저장된 모든 document ID를 가져온다.
    count()가 0이면 빈 set 반환.
    """
    try:
        total = collection.count()
        if total == 0:
            return set()
        # ChromaDB는 get()에 limit이 없으면 전체 반환
        result = collection.get(include=[])  # embeddings/documents 제외, IDs만
        return set(result.get("ids") or [])
    except Exception as e:
        print(f"⚠️ ChromaDB ID 조회 실패 (전체 재동기화로 진행): {e}")
        return set()


def sync_bakery_snapshot_to_chromadb(
    *,
    rag: Any,
    key_path: Optional[str] = None,
    project_id: Optional[str] = None,
    collection_name: Optional[str] = None,
    batch_size: Optional[int] = None,
    bq_query: Optional[str] = None,
    force: bool = False,
) -> SyncResult:
    """
    force=False (기본값):
        BigQuery에서 가져온 문서 ID가 ChromaDB에 이미 모두 존재하면
        임베딩/업서트를 건너뛰고 즉시 반환한다. (빠른 서버 기동)

    force=True:
        기존 데이터 여부와 관계없이 항상 전체 재동기화한다.
    """
    key_path = (
        key_path
        or os.getenv("GCP_KEY_PATH")
        or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        or "./evenoven-d66f623187ed.json"
    )
    project_id = project_id or os.getenv("GCP_PROJECT_ID", "evenoven")
    bq_query = bq_query or os.getenv("BAKERY_SNAPSHOT_QUERY", LATEST_SNAPSHOT_QUERY)
    collection_name = collection_name or getattr(rag, "bakery_collection_name", "bakery_collection")

    if not os.path.exists(key_path):
        raise FileNotFoundError(f"GCP 서비스 계정 키 파일을 찾을 수 없습니다: {key_path}")

    print("============================================================")
    print("📥 BigQuery 최신 bakery_snapshot → ChromaDB 동기화 시작")
    print("============================================================")
    print(f" - key_path: {key_path}")
    print(f" - project_id: {project_id}")
    print(f" - collection_name: {collection_name}")
    print(f" - force: {force}")

    rows = fetch_latest_snapshot_rows(key_path=key_path, project_id=project_id, query=bq_query)
    print(f"📦 BigQuery 조회 완료: {len(rows)}건")

    items, batch_id = prepare_documents(rows)
    print(f"📝 문서 변환 완료(중복 제거 후): {len(items)}건")

    # --------------------------------------------------
    # 스킵 판정: force=False일 때 기존 ID와 비교
    # --------------------------------------------------
    if not force:
        collection = getattr(rag, "bakery_collection", None)
        if collection is not None:
            incoming_ids = {item["id"] for item in items if item.get("id")}
            existing_ids = _get_existing_ids_from_chromadb(collection)

            new_ids = incoming_ids - existing_ids
            print(f"🔍 신규 문서: {len(new_ids)}건 / 기존 벡터 DB: {len(existing_ids)}건")

            if not new_ids:
                print("✅ 모든 문서가 이미 ChromaDB에 존재합니다. 임베딩을 건너뜁니다.")
                print("============================================================")
                return SyncResult(
                    fetched_rows=len(rows),
                    uploaded_count=0,
                    chromadb_upserted_count=0,
                    collection_name=collection_name,
                    batch_id=batch_id,
                )

            # 신규/변경된 문서만 필터링
            items = [item for item in items if item.get("id") in new_ids]
            print(f"⚡ 신규 문서 {len(items)}건만 임베딩/업서트합니다.")

    # --------------------------------------------------
    # 임베딩 & 업서트
    # --------------------------------------------------
    if batch_size and batch_size > 0:
        uploaded_count = 0
        for idx in range(0, len(items), batch_size):
            chunk = items[idx: idx + batch_size]
            uploaded_count += int(rag.upsert_documents(chunk) or 0)
    else:
        uploaded_count = int(rag.upsert_documents(items) or 0)

    print("============================================================")
    print("✅ bakery_snapshot → ChromaDB 동기화 완료")
    print("============================================================")
    print(f" - fetched_rows: {len(rows)}")
    print(f" - uploaded_count: {uploaded_count}")
    print(f" - batch_id: {batch_id}")

    return SyncResult(
        fetched_rows=len(rows),
        uploaded_count=uploaded_count,
        chromadb_upserted_count=uploaded_count,
        collection_name=collection_name,
        batch_id=batch_id,
    )


def main():
    from bakery_rag_chatbot import BakeryExpertRAG

    rag = BakeryExpertRAG()
    result = sync_bakery_snapshot_to_chromadb(rag=rag)
    print(result)


if __name__ == "__main__":
    main()