# jobs/sync_bakery_snapshot_to_vectordb.py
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


@dataclass
class SyncResult:
    fetched_rows: int
    uploaded_count: int
    pgvector_upserted_count: int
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


def compact_text(text: Any) -> str:
    if text is None:
        return ""
    s = str(text).replace("\n", " ").replace("\r", " ")
    return " ".join(s.split()).strip()


def stable_document_id(row: Dict[str, Any]) -> str:
    bakery_id = first_non_empty(row, ["bakery_id", "id", "bakery_uuid"])
    if bakery_id is not None:
        return f"bakery:{bakery_id}"

    name = first_non_empty(row, ["bakery_name", "name", "store_name", "place_name"], "")
    address = first_non_empty(row, ["address", "road_address", "full_address"], "")
    digest = hashlib.sha1(f"{name}|{address}".encode("utf-8")).hexdigest()[:20]
    return f"bakery:sha1:{digest}"


def build_bakery_document(row: Dict[str, Any]) -> str:
    bakery_id = first_non_empty(row, ["bakery_id", "id", "bakery_uuid"])
    name = first_non_empty(row, ["bakery_name", "name", "store_name", "place_name"])
    branch_name = first_non_empty(row, ["branch_name", "branch"])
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
        "bakery_id": first_non_empty(row, ["bakery_id", "id", "bakery_uuid"]),
        "batch_id": first_non_empty(row, ["batch_id"]),
        "name": first_non_empty(row, ["bakery_name", "name", "store_name", "place_name"]),
        "branch_name": first_non_empty(row, ["branch_name", "branch"]),
        "region": first_non_empty(row, ["region", "city", "sido"]),
        "district": first_non_empty(row, ["district", "gu", "sigungu"]),
        "dong": first_non_empty(row, ["dong", "emd_name"]),
        "address": first_non_empty(row, ["address", "road_address", "full_address"]),
        "latitude": first_non_empty(row, ["latitude", "lat", "y"]),
        "longitude": first_non_empty(row, ["longitude", "lng", "lon", "x"]),
        "rating": first_non_empty(row, ["rating", "avg_rating", "score"]),
        "review_count": first_non_empty(row, ["review_count", "reviews_count", "total_review_count"]),
        "menus": as_list(first_non_empty(row, ["menu_names", "menus", "menu", "대표메뉴"])),
        "keywords": as_list(first_non_empty(row, ["keywords", "review_keywords", "tags"])),
    }


def fetch_latest_snapshot_rows(
    *,
    key_path: str,
    project_id: str,
    query: str = LATEST_SNAPSHOT_QUERY,
) -> List[Dict[str, Any]]:
    credentials = service_account.Credentials.from_service_account_file(key_path)
    client = bigquery.Client(project=project_id, credentials=credentials)
    query_job = client.query(query)
    rows = query_job.result()
    return [dict(row.items()) for row in rows]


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
            try:
                batch_id = int(current_batch)
            except Exception:
                batch_id = None

        items.append(
            {
                "id": stable_document_id(row),
                "document": document,
                "metadata": metadata,
            }
        )

    return items, batch_id


def chunked(seq: List[Dict[str, Any]], size: int) -> List[List[Dict[str, Any]]]:
    return [seq[i:i + size] for i in range(0, len(seq), size)]


def sync_bakery_snapshot_to_vectordb(
    *,
    rag: Any,
    key_path: Optional[str] = None,
    project_id: Optional[str] = None,
    collection_name: Optional[str] = None,
    batch_size: Optional[int] = None,
    bq_query: Optional[str] = None,
) -> SyncResult:
    key_path = (
        key_path
        or os.getenv("GCP_KEY_PATH")
        or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        or "./evenoven-d66f623187ed.json"
    )
    project_id = project_id or os.getenv("GCP_PROJECT_ID", "evenoven")
    bq_query = bq_query or os.getenv("BAKERY_SNAPSHOT_QUERY", LATEST_SNAPSHOT_QUERY)
    batch_size = batch_size or int(os.getenv("VECTOR_SYNC_BATCH_SIZE", "128"))

    if not os.path.exists(key_path):
        raise FileNotFoundError(f"GCP 서비스 계정 키 파일을 찾을 수 없습니다: {key_path}")

    print("============================================================")
    print("📥 BigQuery 최신 bakery_snapshot → evenoven_vector 동기화 시작")
    print("============================================================")
    print(f" - key_path: {key_path}")
    print(f" - project_id: {project_id}")
    print(f" - pgvector_table: {getattr(rag, 'pgvector_table', 'bakery_embedding')}")
    print(f" - batch_size: {batch_size}")

    rows = fetch_latest_snapshot_rows(
        key_path=key_path,
        project_id=project_id,
        query=bq_query,
    )
    print(f"📦 BigQuery 조회 완료: {len(rows)}건")

    items, batch_id = prepare_documents(rows)
    print(f"📝 문서 변환 완료: {len(items)}건")

    uploaded_count = 0
    for batch in chunked(items, batch_size):
        uploaded_count += rag.upsert_documents(batch)

    print("============================================================")
    print("✅ bakery_snapshot → evenoven_vector 동기화 완료")
    print("============================================================")
    print(f" - fetched_rows: {len(rows)}")
    print(f" - uploaded_count: {uploaded_count}")
    print(f" - batch_id: {batch_id}")

    return SyncResult(
        fetched_rows=len(rows),
        uploaded_count=uploaded_count,
        pgvector_upserted_count=uploaded_count,
        collection_name=collection_name or "pgvector",
        batch_id=batch_id,
    )


def main():
    from bakery_rag_chatbot import BakeryExpertRAG

    rag = BakeryExpertRAG()
    result = sync_bakery_snapshot_to_vectordb(rag=rag)
    print(result)


if __name__ == "__main__":
    main()