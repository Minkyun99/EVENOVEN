"""
민경님 naver_bakery_full.json → 전처리 → GCS 업로드

처리 로직:
  1단계: source_place_id로 BQ 조회
    → 있음: 리뷰 있으면 place만 / 없으면 place+review
    → 없음: UUID 생성 후 BQ 조회
        → UUID 있음: 기존 가게 (리뷰 있/없 분기)
        → UUID도 없음: 진짜 신규 → place+review

로그 파일: logs/add_YYYYMMDD_HHMMSS.log (자동 생성)
"""

import json
import re
import uuid
import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
import os

load_dotenv()

# ============================================================
# 로거 설정 — 파일 + 콘솔 동시 출력
# ============================================================
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)
log_filename = LOG_DIR / f"add_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"

logger = logging.getLogger("add")
logger.setLevel(logging.DEBUG)

_fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

_fh = logging.FileHandler(log_filename, encoding="utf-8")
_fh.setLevel(logging.DEBUG)
_fh.setFormatter(_fmt)

_ch = logging.StreamHandler(sys.stdout)
_ch.setLevel(logging.INFO)
_ch.setFormatter(_fmt)

logger.addHandler(_fh)
logger.addHandler(_ch)

# ============================================================
# UUID 생성 — normalizer와 완전히 동일한 로직
# ============================================================
EVENOVEN_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")

_STRIP_DIGIT_NAMES = ["성심당"]

_CITY_ABBREV = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구",
    "인천광역시": "인천", "광주광역시": "광주", "대전광역시": "대전",
    "울산광역시": "울산", "세종특별자치시": "세종",
    "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원",
    "충청북도": "충북", "충청남도": "충남",
    "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남",
    "경상북도": "경북", "경상남도": "경남",
    "제주특별자치도": "제주",
}


def strip_unit_from_address(address: str) -> str:
    if not address:
        return address
    result = address.strip()
    parts = result.split()
    if parts and parts[0] in _CITY_ABBREV:
        parts[0] = _CITY_ABBREV[parts[0]]
        result = " ".join(parts)
    prev = None
    while prev != result:
        prev = result
        result = re.sub(r'\s*\([^)]*\)', '', result)
    result = result.strip(')')
    floor_patterns = [
        r"\s+지하[\d~지상]*\d+층.*$",
        r"\s+[A-Za-z]?[\d,~]+층.*$",
        r"\s+[A-Za-z]*\d+동\s+\d+호.*$",
        r"\s+[A-Za-z동]\d+호.*$",
        r"\s+\d+호.*$",
        r"\s+[A-Za-z]+동\s*\d*$",
    ]
    for pat in floor_patterns:
        result = re.sub(pat, "", result, flags=re.IGNORECASE)
    result = re.sub(r'(\s+\d+(?:-\d+)?)\s+(?:[가-힣A-Za-z]|\d+[가-힣A-Za-z]).*$', r'\1', result)
    result = re.sub(r'[,\.]\s*.*$', '', result)
    return result.strip()


def clean_bakery_name(name: str) -> str:
    name = re.sub(r'\(주\)', '', name, flags=re.IGNORECASE)
    name = re.sub(r'㈜', '', name)
    name = re.sub(r'^주식회사\s*', '', name)
    return name.strip()


def generate_bakery_id(name: str, road_address: str) -> str:
    name_norm = re.sub(r"\s+", "", clean_bakery_name(name).lower())
    name_norm = re.sub(r'\([^)]*\)', '', name_norm)
    if any(kw in name_norm for kw in _STRIP_DIGIT_NAMES):
        name_norm = re.sub(r'\d{1,2}$', '', name_norm)
    addr_for_key = strip_unit_from_address(road_address)
    addr_norm = re.sub(r"\s+", "", addr_for_key.strip().lower())
    return str(uuid.uuid5(EVENOVEN_NAMESPACE, f"{name_norm}|{addr_norm}"))


# ============================================================
# 프랜차이즈 블랙리스트
# ============================================================

def load_blacklist(path: str) -> set:
    """텍스트 파일에서 프랜차이즈 목록 로드. 없으면 빈 set 반환."""
    p = Path(path)
    if not p.exists():
        logger.warning(f"블랙리스트 파일 없음 (필터링 미적용): {p}")
        return set()
    with open(p, encoding="utf-8") as f:
        names = {
            line.strip()
            for line in f
            if line.strip() and not line.startswith("#")
        }
    logger.info(f"블랙리스트 로드: {len(names)}건 ({p})")
    return names


def is_franchise(name: str, blacklist: set) -> bool:
    """블랙리스트 브랜드명으로 시작하는지 확인 (지점명 포함 대응)."""
    if not blacklist:
        return False
    norm = re.sub(r'\([^)]*\)', '', name.strip()).strip()  # 괄호 제거
    return any(norm == brand or norm.startswith(brand) for brand in blacklist)


# ============================================================
# 전처리 유틸
# ============================================================
WEEKDAY_MAP = {
    "monday": "월요일", "tuesday": "화요일", "wednesday": "수요일",
    "thursday": "목요일", "friday": "금요일", "saturday": "토요일", "sunday": "일요일",
}


def extract_place_id(url: str) -> Optional[str]:
    m = re.search(r'/place/(\d+)', url or "")
    return m.group(1) if m else None


def extract_district(road_address: str) -> str:
    if not road_address:
        return ""
    parts = road_address.strip().split()
    return f"{parts[0]} {parts[1]}" if len(parts) >= 2 else (parts[0] if parts else "")


def clean_keyword(kw: str) -> str:
    return kw.strip().strip('"').strip("'")


def normalize_lat_lng(val) -> Optional[float]:
    try:
        f = float(val)
        if f == 0 or (10 <= f <= 15):
            return None
        return f
    except (TypeError, ValueError):
        return None


def preprocess(record: dict) -> Optional[tuple]:
    url = record.get("url", "")
    source_place_id = extract_place_id(url)
    if not source_place_id:
        logger.warning(f"place_id 추출 실패 스킵: {record.get('name')} / {url}")
        return None

    road_address  = record.get("road_address", "") or ""
    jibun_address = record.get("jibun_address", "") or ""

    district = record.get("district", "")
    if not re.search(r'(시|구|군)$', district or ""):
        district = extract_district(road_address)

    hours = {kor: record[eng] for eng, kor in WEEKDAY_MAP.items() if record.get(eng)}

    raw_keywords = record.get("review", {}).get("review_keywords", []) or []
    review_keywords = [
        {"keyword": clean_keyword(k["keyword"]), "count": k.get("count", 0)}
        for k in raw_keywords if k.get("keyword")
    ]

    reviews = record.get("review", {}).get("reviews", []) or []

    # UUID 미리 생성 (2단계 조회에 사용)
    bakery_id = generate_bakery_id(record.get("name", ""), road_address)

    raw = {
        "naver_rate":      None,
        "review_keywords": review_keywords,
        "source_ids":      {"naver_place": source_place_id},
    }

    place_record = {
        "name":               record.get("name", "").strip(),
        "category":           record.get("category", ""),
        "district":           district,
        "road_address":       road_address,
        "jibun_address":      jibun_address,
        "phone":              record.get("phone") if record.get("phone") != "N/A" else None,
        "business_hours_raw": record.get("business_hours_raw"),
        "lat":                normalize_lat_lng(record.get("latitude")),
        "lng":                normalize_lat_lng(record.get("longitude")),
        "kakao_rate":         None,
        "naver_rate":         None,
        "url":                url,
        "slug":               record.get("slug"),
        "source":             "naver_place",
        "source_place_id":    source_place_id,
        "collected_at":       datetime.now(timezone.utc).isoformat(),
        "raw":                raw,
        **hours,
    }

    return place_record, reviews, bakery_id


# ============================================================
# BQ 조회 — 1번 쿼리로 source_place_id + bakery_id 상태 한 번에 조회
# ============================================================

def load_bakery_status(
    client,
    project_id: str,
    source_place_ids: list[str],
    bakery_ids: list[str],
) -> dict:
    """
    source_place_id 또는 bakery_id(UUID)로 기존 가게 상태 조회

    반환: {
        "by_spid": {source_place_id: {"bakery_id": str, "has_review": bool}},
        "by_uuid": {bakery_id:       {"has_review": bool}},
    }
    """
    spid_list = "', '".join(source_place_ids)
    uuid_list = "', '".join(bakery_ids)

    query = f"""
    WITH snap AS (
        SELECT
            id AS bakery_id,
            JSON_EXTRACT_SCALAR(raw_data, '$.source_ids.naver_place') AS naver_place_id
        FROM `{project_id}.evenoven_dataset.bakery_snapshot`
        WHERE batch_id = (
            SELECT batch_id FROM `{project_id}.evenoven_dataset.bakery_snapshot`
            WHERE batch_id LIKE 'pg_sync_%'
            ORDER BY snapped_at DESC LIMIT 1
        )
        AND (
            JSON_EXTRACT_SCALAR(raw_data, '$.source_ids.naver_place') IN ('{spid_list}')
            OR id IN ('{uuid_list}')
        )
    ),
    review_count AS (
        SELECT bakery_id, COUNT(*) AS cnt
        FROM `{project_id}.evenoven_dataset.bakery_review`
        WHERE content IS NOT NULL
        GROUP BY bakery_id
    )
    SELECT
        s.bakery_id,
        s.naver_place_id,
        COALESCE(r.cnt, 0) > 0 AS has_review
    FROM snap s
    LEFT JOIN review_count r ON s.bakery_id = r.bakery_id
    """

    df = client.query(query).to_dataframe()

    by_spid, by_uuid = {}, {}
    for _, row in df.iterrows():
        bid        = str(row["bakery_id"])
        spid       = str(row["naver_place_id"]) if row["naver_place_id"] else None
        has_review = bool(row["has_review"])

        if spid:
            by_spid[spid] = {"bakery_id": bid, "has_review": has_review}
        by_uuid[bid] = {"has_review": has_review}

    logger.info(
        f"BQ 조회 완료 — "
        f"source_place_id 매칭: {len(by_spid)}건 / "
        f"UUID 매칭: {len(by_uuid)}건"
    )
    return {"by_spid": by_spid, "by_uuid": by_uuid}


# ============================================================
# GCS 업로드
# ============================================================

def upload_to_gcs(client, bucket_name: str, blob_path: str, lines: list):
    bucket = client.bucket(bucket_name)
    blob   = bucket.blob(blob_path)
    blob.upload_from_string("\n".join(lines) + "\n", content_type="application/jsonl")
    logger.info(f"GCS 업로드 완료: gs://{bucket_name}/{blob_path} ({len(lines)}건)")


# ============================================================
# main
# ============================================================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input",           required=True)
    parser.add_argument("--project_id", default=os.getenv("BQ_PROJECT"))
    parser.add_argument("--credential_path", default=os.getenv("GCS_CREDENTIALS_PATH"))
    parser.add_argument("--bucket", default=os.getenv("GCS_BUCKET"))
    parser.add_argument("--dt",              default=datetime.now().strftime("%Y%m%d"))
    parser.add_argument("--part", type=int,  default=6,
                        help="GCS part 번호. 기존 크롤러 0~5 사용 중 → 6 이상 권장")
    parser.add_argument("--dry_run", action="store_true")
    parser.add_argument(
        "--blacklist",
        default=str(Path(__file__).resolve().parent / "franchise_blacklist.txt"),
        help="프랜차이즈 블랙리스트 파일 경로 (기본: 스크립트와 같은 디렉터리)",
    )
    args = parser.parse_args()

    logger.info(f"=== 시작 | input={args.input} | dt={args.dt} | part={args.part} | dry_run={args.dry_run} ===")
    logger.info(f"로그 파일: {log_filename}")

    blacklist = load_blacklist(args.blacklist)

    from google.oauth2 import service_account
    from google.cloud import bigquery, storage

    root_dir    = Path(__file__).resolve().parent
    cred_path   = (root_dir / args.credential_path).resolve()
    credentials = service_account.Credentials.from_service_account_file(str(cred_path))
    bq_client   = bigquery.Client(project=args.project_id, credentials=credentials)
    gcs_client  = storage.Client(project=args.project_id, credentials=credentials)

    # 1. JSON 로드
    with open(args.input, encoding="utf-8") as f:
        raw_data = json.load(f)
    logger.info(f"JSON 로드: {len(raw_data)}건")

    # 2. 전처리 + UUID 생성
    processed = [r for r in (preprocess(d) for d in raw_data) if r]
    logger.info(f"전처리: {len(processed)}건 (스킵: {len(raw_data)-len(processed)}건)")

    # 3. BQ 조회 (쿼리 1번)
    all_spids    = [p["source_place_id"] for p, _, _ in processed]
    all_uuids    = [bid for _, _, bid in processed]
    status       = load_bakery_status(bq_client, args.project_id, all_spids, all_uuids)
    by_spid      = status["by_spid"]
    by_uuid      = status["by_uuid"]

    # 4. 케이스 분류
    collected_at = datetime.now(timezone.utc).isoformat()
    place_lines, review_lines = [], []

    cnt = {"new": 0, "spid_has_review": 0, "spid_no_review": 0,
           "uuid_has_review": 0, "uuid_no_review": 0, "franchise": 0}

    for place_record, reviews, bakery_id in processed:
        name = place_record["name"]
        if is_franchise(name, blacklist):
            logger.info(f"[FRANCHISE] 제외: {name}")
            cnt["franchise"] += 1
            continue
        spid = place_record["source_place_id"]

        # ── 1단계: source_place_id 매칭 ──────────────────────
        if spid in by_spid:
            info       = by_spid[spid]
            has_review = info["has_review"]

            if has_review:
                # 케이스 A: source_place_id 있음 + 리뷰 있음 → place만
                logger.debug(f"[A] place만 | {name} | spid={spid}")
                cnt["spid_has_review"] += 1
                place_lines.append(json.dumps(place_record, ensure_ascii=False))
            else:
                # 케이스 B: source_place_id 있음 + 리뷰 없음 → place + review
                logger.debug(f"[B] place+review | {name} | spid={spid}")
                cnt["spid_no_review"] += 1
                place_lines.append(json.dumps(place_record, ensure_ascii=False))
                for rv in reviews:
                    review_lines.append(json.dumps({
                        "source_place_id": spid,
                        "source":          "naver_place",
                        "review_content":  rv.get("review_content"),
                        "score_original":  rv.get("score_original"),
                        "visit_details":   rv.get("visit_details"),
                        "collected_at":    collected_at,
                    }, ensure_ascii=False))

        # ── 2단계: UUID 매칭 (source_place_id 없을 때) ────────
        elif bakery_id in by_uuid:
            info       = by_uuid[bakery_id]
            has_review = info["has_review"]

            if has_review:
                # 케이스 C: UUID 있음 + 리뷰 있음 → place만
                logger.info(f"[C] UUID매칭 place만 | {name} | uuid={bakery_id} | spid={spid}")
                cnt["uuid_has_review"] += 1
                place_lines.append(json.dumps(place_record, ensure_ascii=False))
            else:
                # 케이스 D: UUID 있음 + 리뷰 없음 → place + review
                logger.info(f"[D] UUID매칭 place+review | {name} | uuid={bakery_id} | spid={spid}")
                cnt["uuid_no_review"] += 1
                place_lines.append(json.dumps(place_record, ensure_ascii=False))
                for rv in reviews:
                    review_lines.append(json.dumps({
                        "source_place_id": spid,
                        "source":          "naver_place",
                        "review_content":  rv.get("review_content"),
                        "score_original":  rv.get("score_original"),
                        "visit_details":   rv.get("visit_details"),
                        "collected_at":    collected_at,
                    }, ensure_ascii=False))

        # ── 3단계: 진짜 신규 ──────────────────────────────────
        else:
            logger.info(f"[E] 신규 | {name} | spid={spid} | uuid={bakery_id}")
            cnt["new"] += 1
            place_lines.append(json.dumps(place_record, ensure_ascii=False))
            for rv in reviews:
                review_lines.append(json.dumps({
                    "source_place_id": spid,
                    "source":          "naver_place",
                    "review_content":  rv.get("review_content"),
                    "score_original":  rv.get("score_original"),
                    "visit_details":   rv.get("visit_details"),
                    "collected_at":    collected_at,
                }, ensure_ascii=False))

    logger.info(
        f"\n===== 분류 결과 =====\n"
        f"  [SKIP] 프랜차이즈 제외:                            {cnt['franchise']}건\n"
        f"  [A] source_place_id 매칭 + 리뷰 있음 (place만):   {cnt['spid_has_review']}건\n"
        f"  [B] source_place_id 매칭 + 리뷰 없음 (place+rv):  {cnt['spid_no_review']}건\n"
        f"  [C] UUID 매칭 + 리뷰 있음 (place만):              {cnt['uuid_has_review']}건\n"
        f"  [D] UUID 매칭 + 리뷰 없음 (place+rv):             {cnt['uuid_no_review']}건\n"
        f"  [E] 신규 가게 (place+review):                      {cnt['new']}건\n"
        f"  place: {len(place_lines)}건 / review: {len(review_lines)}건"
    )

    if not place_lines:
        logger.info("업로드할 데이터 없음 — 종료")
        return

    # 5. GCS 업로드
    base        = f"raw_data/raw/naver_place/part={args.part}/dt={args.dt}"
    place_path  = f"{base}/place.jsonl"
    review_path = f"{base}/review.jsonl"

    if args.dry_run:
        logger.info(f"[DRY RUN] place  → gs://{args.bucket}/{place_path}")
        if review_lines:
            logger.info(f"[DRY RUN] review → gs://{args.bucket}/{review_path}")
        print("\n=== place 샘플 ===")
        p = json.loads(place_lines[0])
        for k in ["name", "district", "source_place_id", "lat", "lng", "월요일", "raw"]:
            print(f"  {k}: {p.get(k)}")
        if review_lines:
            print("\n=== review 샘플 ===")
            print(review_lines[0])
    else:
        upload_to_gcs(gcs_client, args.bucket, place_path, place_lines)
        if review_lines:
            upload_to_gcs(gcs_client, args.bucket, review_path, review_lines)
        else:
            logger.info("review 없음 — review.jsonl 업로드 스킵")
        logger.info(
            f"완료! 파이프라인 실행:\n"
            f"  python main.py --dt {args.dt} --part {args.part} --source naver_place"
        )

    logger.info(f"=== 종료 | 로그: {log_filename} ===")


if __name__ == "__main__":
    main()
