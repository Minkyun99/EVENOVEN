import json
import os
from datetime import date, datetime, time
from typing import Any, Dict, List, Tuple, Optional

import chromadb

from schemas import DateTimeConstraint, LocationFilter, TransportMode

from location_module import (
    annotate_admin_areas,
    extract_location_from_query,
    filter_bakeries_by_location,
    detect_transport_mode,
    find_nearest_subway_station,
    build_kakao_place_url,
    build_kakao_route_url,
)

from time_module import (
    build_business_hours_index,
    is_available_in_period,
    is_open_at,
    parse_date_time_from_query,
    KOREAN_WEEKDAY_MAP,
    DateTimeParser,
)
from ranking_module import (
    build_review_stats_cache,
    compute_popularity_score,
    detect_flagship_tour_intent,
    extract_menu_keywords,
    generate_search_queries,
    rank_bakeries,
)
from ranking_utils import (
    haversine_distance_km,
    estimate_walk_time_minutes,
    estimate_transit_time_minutes,
    _safe_rating,
)

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None

try:
    import requests
except ImportError:
    requests = None


# ==================================================
#  대전 1호선 역 순서
# ==================================================

SUBWAY_LINE1_SEQUENCE = [
    "판암",
    "신흥",
    "대동",
    "대전",
    "중앙로",
    "중구청",
    "서대전네거리",
    "오룡",
    "용문",
    "탄방",
    "시청",
    "정부청사",
    "갈마",
    "월평",
    "갑천",
    "유성온천",
    "구암",
    "현충원",
    "월드컵경기장",
    "노은",
    "지족",
    "반석",
]

SUBWAY_LINE1_INDEX = {name: idx for idx, name in enumerate(SUBWAY_LINE1_SEQUENCE)}


def _normalize_station_name_for_line(name: str) -> str:
    if not name:
        return ""
    return name.split("(")[0].strip()


def get_subway_station_order_index(station_name: str) -> int:
    base = _normalize_station_name_for_line(station_name)
    return SUBWAY_LINE1_INDEX.get(base, -1)


class GMSEmbeddingClient:
    """
    GMS OpenAI 호환 Embeddings API 래퍼
    """

    def __init__(self, api_key: Optional[str] = None):
        if OpenAI is None:
            raise RuntimeError("openai 패키지가 필요합니다. pip install openai 후 사용해 주세요.")

        key = (api_key or os.getenv("GMS_KEY", "")).strip()
        if not key:
            raise RuntimeError("GMS_KEY 가 설정되어 있지 않습니다. 환경변수에 GMS_KEY를 설정해 주세요.")

        self.client = OpenAI(
            api_key=key,
            base_url="https://gms.ssafy.io/gmsapi/api.openai.com/v1",
        )

        self.embedding_model = os.getenv("GMS_EMBEDDING_MODEL", "text-embedding-3-small")

        dimensions_raw = os.getenv("GMS_EMBEDDING_DIMENSIONS", "").strip()
        self.embedding_dimensions: Optional[int] = None
        if dimensions_raw:
            try:
                self.embedding_dimensions = int(dimensions_raw)
            except ValueError:
                self.embedding_dimensions = None

    def embed_query(self, text: str) -> List[float]:
        if not text or not text.strip():
            text = " "

        kwargs = {"model": self.embedding_model, "input": text}
        if self.embedding_dimensions is not None:
            kwargs["dimensions"] = self.embedding_dimensions

        resp = self.client.embeddings.create(**kwargs)
        return resp.data[0].embedding

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        cleaned_texts = []
        for t in texts:
            if t is None:
                cleaned_texts.append(" ")
            else:
                stripped = str(t).strip()
                cleaned_texts.append(stripped if stripped else " ")

        kwargs = {"model": self.embedding_model, "input": cleaned_texts}
        if self.embedding_dimensions is not None:
            kwargs["dimensions"] = self.embedding_dimensions

        resp = self.client.embeddings.create(**kwargs)
        return [d.embedding for d in resp.data]


class BakeryExpertRAG:
    def __init__(
        self,
        dessert_path: str = "dessert_en.json",
        base_keywords_path: str = "base_keywords.json",
        vectordb_path: str = "./bakery_vectordb_tuned",
    ):
        print("============================================================")
        print("🍞 빵집 추천 전문가 RAG 시스템")
        print("============================================================\n")

        self.dessert_path = dessert_path
        self.base_keywords_path = base_keywords_path
        self.vectordb_path = vectordb_path

        self.kakao_mobility_api_key = (
            os.getenv("KAKAO_MOBILITY_API_KEY", "")
            or os.getenv("KAKAO_REST_API_KEY", "")
        ).strip()

        if self.kakao_mobility_api_key and requests is not None:
            print("🚗 Kakao Mobility Navi API 키 감지")
        else:
            print("⚠️ Kakao Mobility Navi API 미사용")

        with open(self.dessert_path, "r", encoding="utf-8") as f:
            self.bakeries: List[Dict[str, Any]] = json.load(f)
        print(f"📂 빵집 마스터 데이터 로드: {len(self.bakeries)}개 매장")

        with open(self.base_keywords_path, "r", encoding="utf-8") as f:
            self.base_keywords = json.load(f)

        self.menu_keywords_set = set(self.base_keywords.get("menu", []))
        print(
            f"📚 base_keywords.json 로드 완료: "
            f"메뉴 {len(self.base_keywords.get('menu', []))}개 / "
            f"맛 {len(self.base_keywords.get('taste', []))}개 / "
            f"식감 {len(self.base_keywords.get('texture', []))}개 / "
            f"토핑 {len(self.base_keywords.get('topping', []))}개 / "
            f"매장 {len(self.base_keywords.get('store', []))}개"
        )

        annotate_admin_areas(self.bakeries)
        print("📍 행정구역 메타데이터 구축 완료")

        self.business_hours_index = build_business_hours_index(self.bakeries)
        print(f"🕒 영업시간 인덱스 구축 완료: {len(self.business_hours_index)}개")

        self.review_stats_cache = build_review_stats_cache(self.bakeries)
        print(f"📊 리뷰 키워드 통계 캐시 완료: {len(self.review_stats_cache)}개")

        self.bakery_by_slug: Dict[str, Dict[str, Any]] = {}
        self.bakery_by_name: Dict[str, Dict[str, Any]] = {}
        for b in self.bakeries:
            slug = b.get("slug_en") or b.get("name")
            if slug:
                self.bakery_by_slug[slug] = b
            name = b.get("name")
            if name:
                self.bakery_by_name[name] = b

        self.embedding_client: Optional[GMSEmbeddingClient] = None
        if OpenAI is not None:
            try:
                self.embedding_client = GMSEmbeddingClient()
                print("🧮 GMS Embedding 클라이언트 초기화 완료")
            except Exception as e:
                print(f"⚠️ GMS Embedding 초기화 실패: {e}")
        else:
            print("⚠️ openai 패키지 미설치 - GMS Embedding 사용 불가")

        print("📦 Chroma 벡터 DB 연결")
        print(f"💾 벡터 DB 경로: {os.path.abspath(self.vectordb_path)}")
        self.chroma_client = chromadb.PersistentClient(path=self.vectordb_path)
        self.bakery_collection = self.chroma_client.get_or_create_collection(
            name="bakery_collection",
            metadata={"hnsw:space": "cosine"},
        )
        print("✅ bakery_collection 연결 완료")

        try:
            self.review_collection = self.chroma_client.get_collection(name="review_collection")
            print("✅ review_collection 연결 완료")
        except Exception:
            self.review_collection = None
            print("⚠️ review_collection 조회 실패")

        self.llm_client = None
        gms_key = os.getenv("GMS_KEY", "").strip()
        if gms_key and OpenAI is not None:
            try:
                self.llm_client = OpenAI(
                    api_key=gms_key,
                    base_url="https://gms.ssafy.io/gmsapi/api.openai.com/v1",
                )
                self.llm_rerank_model = "gpt-4.1-mini"
                self.llm_knowledge_model = "gpt-4.1-mini"
                self.llm_memory_model = "gpt-4.1-mini"
                print("🧠 GMS OpenAI 클라이언트 초기화 완료")
            except Exception as e:
                print(f"⚠️ GMS OpenAI 클라이언트 초기화 실패: {e}")
        else:
            print("⚠️ GMS_KEY 미설정 또는 openai 패키지 미설치로 LLM 기능 비활성화")

        self.time_parser = DateTimeParser()
        self.avg_purchase_minutes: float = 15.0
        self.MAX_WALK_MINUTES: float = 20.0

        print("✅ 시스템 초기화 완료!\n")

    # ==============================
    #  keyword 병합
    # ==============================

    def _coerce_keyword_dict(self, keyword: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        if not isinstance(keyword, dict):
            return {
                "region": None,
                "district": None,
                "startDate": None,
                "endDate": None,
                "keywords": [],
                "transport": None,
                "raw_text": None,
            }

        return {
            "region": keyword.get("region"),
            "district": keyword.get("district"),
            "startDate": keyword.get("startDate"),
            "endDate": keyword.get("endDate"),
            "keywords": keyword.get("keywords") or [],
            "transport": keyword.get("transport"),
            "raw_text": keyword.get("raw_text"),
        }

    def _normalize_transport_from_keyword(
        self,
        value: Optional[str],
    ) -> Optional[TransportMode]:
        if not value:
            return None

        raw = str(value).strip()
        if not raw:
            return None

        lowered = raw.lower()

        mapping = {
            "도보": TransportMode.WALK,
            "걸어서": TransportMode.WALK,
            "걷기": TransportMode.WALK,
            "walk": TransportMode.WALK,

            "지하철": TransportMode.SUBWAY,
            "전철": TransportMode.SUBWAY,
            "subway": TransportMode.SUBWAY,
            "metro": TransportMode.SUBWAY,

            "버스": TransportMode.BUS,
            "bus": TransportMode.BUS,

            "대중교통": TransportMode.TRANSIT_MIXED,
            "public": TransportMode.TRANSIT_MIXED,
            "publictransport": TransportMode.TRANSIT_MIXED,
            "transit": TransportMode.TRANSIT_MIXED,
            "transit_mixed": TransportMode.TRANSIT_MIXED,

            "자차": TransportMode.CAR,
            "자동차": TransportMode.CAR,
            "차": TransportMode.CAR,
            "운전": TransportMode.CAR,
            "car": TransportMode.CAR,
            "drive": TransportMode.CAR,
        }

        return mapping.get(lowered) or mapping.get(raw)

    def _has_explicit_transport_in_query(self, query: str) -> bool:
        compact = (query or "").replace(" ", "")
        tokens = [
            "도보", "걸어서", "걷기",
            "지하철", "전철",
            "버스", "대중교통",
            "자차", "자동차", "운전", "차로",
        ]
        return any(token in compact for token in tokens)

    def _has_explicit_location_in_query(self, query: str) -> bool:
        if not query or not query.strip():
            return False

        try:
            loc_filter, _ = extract_location_from_query(query)
        except Exception:
            return False

        if loc_filter is None:
            return False

        kind = getattr(loc_filter, "kind", None)

        if kind == "point":
            return True
        if kind == "district" and getattr(loc_filter, "district", None):
            return True
        if kind == "city":
            city = getattr(loc_filter, "city", None)
            if city and city != "대전":
                return True

        return False

    def _build_datetime_constraint_from_keyword(
        self,
        keyword: Dict[str, Any],
    ) -> Optional[DateTimeConstraint]:
        start_raw = keyword.get("startDate")
        end_raw = keyword.get("endDate")

        if not start_raw and not end_raw:
            return None

        def _parse_ymd(value: Optional[str]) -> Optional[date]:
            if not value:
                return None
            try:
                return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
            except Exception:
                return None

        start_date = _parse_ymd(start_raw)
        end_date = _parse_ymd(end_raw) or start_date

        if start_date is None and end_date is None:
            return None

        if start_date is None:
            start_date = end_date
        if end_date is None:
            end_date = start_date

        return DateTimeConstraint(
            has_date_range=True,
            start_date=start_date,
            end_date=end_date,
            start_time=None,
            end_time=None,
            use_now_if_missing=False,
        )

    def _merge_query_and_keyword(
        self,
        query: str,
        keyword: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        kw = self._coerce_keyword_dict(keyword)
        effective_query = (query or "").strip()
        if not effective_query:
            effective_query = "빵집 추천해줘"

        loc_filter, loc_logs = extract_location_from_query(effective_query)
        transport_mode, transport_logs = detect_transport_mode(effective_query)
        dt_constraint = parse_date_time_from_query(effective_query)
        menu_keywords = extract_menu_keywords(effective_query, self.menu_keywords_set)

        if (
            not dt_constraint.has_date_range
            and dt_constraint.start_time is None
            and dt_constraint.end_time is None
        ):
            kw_dt = self._build_datetime_constraint_from_keyword(kw)
            if kw_dt is not None:
                dt_constraint = kw_dt

        has_message_location = self._has_explicit_location_in_query(effective_query)
        if not has_message_location:
            region = kw.get("region")
            district = kw.get("district")

            if district:
                loc_filter = LocationFilter(
                    kind="district",
                    city=(region or "대전"),
                    district=str(district).strip(),
                )
                loc_logs.append(
                    f"📍 message에 위치가 없어 keyword 위치 사용: {(region or '대전')} {str(district).strip()}"
                )
            elif region:
                loc_filter = LocationFilter(
                    kind="city",
                    city=str(region).strip(),
                )
                loc_logs.append(
                    f"📍 message에 위치가 없어 keyword 지역 사용: {str(region).strip()}"
                )

        has_message_transport = self._has_explicit_transport_in_query(effective_query)
        if not has_message_transport:
            kw_transport = self._normalize_transport_from_keyword(kw.get("transport"))
            if kw_transport is not None:
                transport_mode = kw_transport
                transport_logs.append(
                    f"🚌 message에 이동수단이 없어 keyword 이동수단 사용: {kw.get('transport')}"
                )

        if not menu_keywords:
            selected_keywords = [
                str(x).strip()
                for x in (kw.get("keywords") or [])
                if str(x).strip()
            ]
            if selected_keywords:
                menu_keywords = selected_keywords

        return {
            "effective_query": effective_query,
            "loc_filter": loc_filter,
            "loc_logs": loc_logs,
            "transport_mode": transport_mode,
            "transport_logs": transport_logs,
            "dt_constraint": dt_constraint,
            "menu_keywords": menu_keywords,
            "normalized_keyword": kw,
        }

    # ==============================
    #  벡터 검색
    # ==============================

    def _vector_search_bakeries(
        self,
        queries: List[str],
        top_k: int = 60,
    ) -> List[Dict[str, Any]]:
        if self.bakery_collection is None:
            return list(self.bakeries)

        if self.embedding_client is None:
            print("⚠️ GMS Embedding 클라이언트 없음 → 전체 데이터 fallback")
            return list(self.bakeries)

        slug_scores: Dict[str, float] = {}

        for q in queries:
            try:
                q_vec = self.embedding_client.embed_query(q)
                res = self.bakery_collection.query(
                    query_embeddings=[q_vec],
                    n_results=top_k,
                )
            except Exception as e:
                print(f"⚠️ 벡터 검색 오류('{q}') → 전체 데이터 fallback: {e}")
                return list(self.bakeries)

            ids_list = res.get("ids", [[]])[0]
            dists = res.get("distances", [[]])[0] if "distances" in res else [0.0] * len(ids_list)

            for doc_id, dist in zip(ids_list, dists):
                slug = doc_id
                if isinstance(slug, list):
                    slug = slug[0]
                if not isinstance(slug, str):
                    continue
                score = -float(dist) if dist is not None else 0.0
                if slug in slug_scores:
                    slug_scores[slug] = max(slug_scores[slug], score)
                else:
                    slug_scores[slug] = score

        candidates: List[Dict[str, Any]] = []
        for slug in slug_scores.keys():
            b = self.bakery_by_slug.get(slug)
            if b is not None:
                candidates.append(b)

        if not candidates:
            return list(self.bakeries)

        return candidates

    # ==============================
    #  LLM 재랭킹
    # ==============================

    def _rerank_with_llm(
        self,
        user_query: str,
        ranked: List[Tuple[Dict[str, Any], float]],
        max_items: int = 3,
    ) -> List[Tuple[Dict[str, Any], float]]:
        if self.llm_client is None or not ranked:
            return ranked

        top_slice = ranked[:max_items]

        items_desc = []
        for idx, (bakery, score) in enumerate(top_slice, start=1):
            name = bakery.get("name") or bakery.get("slug_en") or f"bakery-{idx}"
            district = bakery.get("district") or bakery.get("_district") or ""
            rating = _safe_get_rating(bakery)
            kd = bakery.get("keyword_details") or {}
            final_kw = kd.get("final_keywords") or []
            items_desc.append(
                f"{idx}. 이름: {name}, 지역: {district}, 평점: {rating}, 대표 키워드: {', '.join(final_kw[:8])}"
            )

        system_prompt = """
당신은 빵집 추천 재랭킹 전문가입니다.
후보 목록 안에서만 순서를 다시 정합니다.
메뉴 적합도, 취향 적합도, 지역 적합도, 평점, 리뷰 규모를 함께 고려하세요.
응답은 번호만 콤마로 반환하세요. 예: 2,1,3
""".strip()

        user_prompt = (
            f"질문: {user_query}\n\n"
            "후보 빵집 목록:\n" + "\n".join(items_desc)
        )

        try:
            resp = self.llm_client.chat.completions.create(
                model=self.llm_rerank_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=64,
            )
            text = (resp.choices[0].message.content or "").strip()
        except Exception as e:
            print(f"⚠️ LLM 재랭킹 실패: {e}")
            return ranked

        order: List[int] = []
        for token in text.replace(" ", "").split(","):
            if not token:
                continue
            try:
                n = int(token)
                if 1 <= n <= len(top_slice):
                    order.append(n)
            except ValueError:
                continue

        if not order:
            return ranked

        idx_to_item = {i + 1: item for i, item in enumerate(top_slice)}
        new_top: List[Tuple[Dict[str, Any], float]] = []
        added = set()

        for n in order:
            if n in idx_to_item and n not in added:
                new_top.append(idx_to_item[n])
                added.add(n)

        for i in range(1, len(top_slice) + 1):
            if i not in added:
                new_top.append(idx_to_item[i])

        tail = ranked[len(top_slice):]
        return new_top + tail

    # ==============================
    #  이동 / 영업시간
    # ==============================

    def _infer_query_type(self, query: str) -> str:
        q = query.strip()

        recommend_keywords = [
            "추천해줘", "추천해 주세요", "추천해주세요",
            "맛집", "빵집 추천", "코스", "빵지순례",
            "어디 갈까", "어디가 좋을까", "어디가 좋나요",
            "가고 싶은", "갈 만한", "가면 좋은",
        ]
        for kw in recommend_keywords:
            if kw in q:
                return "recommend"

        knowledge_keywords = [
            "어떤 종류", "종류가 있나요", "종류는?", "종류 알려줘",
            "차이점", "차이가 뭐야", "차이가 뭔가요",
            "유래", "역사", "기원", "특징", "설명해줘",
            "어떻게 만드는", "레시피", "만드는 법",
        ]
        for kw in knowledge_keywords:
            if kw in q:
                return "knowledge"

        if "?" in q and "맛집" not in q and "추천" not in q and "코스" not in q:
            return "knowledge"

        return "recommend"

    def _max_leg_distance_km(self, travel_mode: str) -> float:
        if travel_mode == "walk":
            speed_kmh = 3.0
            max_min = self.MAX_WALK_MINUTES
        elif travel_mode == "car":
            speed_kmh = 30.0
            max_min = 30
        else:
            speed_kmh = 20.0
            max_min = 30
        return speed_kmh * max_min / 60.0

    def _filter_bakeries_by_datetime_constraint(
        self,
        bakeries: List[Dict[str, Any]],
        constraint: DateTimeConstraint,
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        logs: List[str] = []

        if not bakeries:
            return bakeries, logs

        filtered: List[Dict[str, Any]] = []

        if (
            not constraint.has_date_range
            and constraint.start_time is None
            and constraint.end_time is None
            and constraint.use_now_if_missing
        ):
            now_dt = datetime.now()
            for bakery in bakeries:
                try:
                    if is_open_at(bakery, now_dt, self.business_hours_index):
                        filtered.append(bakery)
                except Exception:
                    continue

            logs.append(
                f"🕒 현재 시각 기준 영업 중 매장 필터: "
                f"{len(bakeries)} → {len(filtered)}개 "
                f"(기준 시각: {now_dt.strftime('%Y-%m-%d %H:%M')})"
            )
            return filtered, logs

        for bakery in bakeries:
            try:
                ok, _ = is_available_in_period(
                    bakery,
                    constraint,
                    self.business_hours_index,
                )
                if ok:
                    filtered.append(bakery)
            except Exception:
                continue

        logs.append(f"🕒 날짜/시간 조건 필터: {len(bakeries)} → {len(filtered)}개")
        return filtered, logs

    def _call_kakao_mobility_route(
        self,
        start_lat: float,
        start_lon: float,
        end_lat: float,
        end_lon: float,
    ) -> Optional[Tuple[float, float]]:
        if not self.kakao_mobility_api_key or requests is None:
            return None
        try:
            url = "https://apis-navi.kakaomobility.com/v1/directions"
            headers = {
                "Authorization": f"KakaoAK {self.kakao_mobility_api_key}",
                "Content-Type": "application/json",
            }
            params = {
                "origin": f"{start_lon},{start_lat}",
                "destination": f"{end_lon},{end_lat}",
                "priority": "RECOMMEND",
            }
            resp = requests.get(url, headers=headers, params=params, timeout=3)
            if resp.status_code != 200:
                return None
            data = resp.json()
            routes = data.get("routes")
            if not routes:
                return None
            summary = routes[0].get("summary", {})
            distance_m = float(summary.get("distance", 0.0))
            duration_s = float(summary.get("duration", 0.0))
            if distance_m <= 0:
                return None
            distance_km = distance_m / 1000.0
            duration_min = duration_s / 60.0 if duration_s > 0 else 0.0
            return distance_km, duration_min
        except Exception:
            return None

    def _get_leg_distance_and_durations(
        self,
        start_lat: float,
        start_lon: float,
        end_lat: float,
        end_lon: float,
    ) -> Tuple[float, float, float]:
        kakao_result = self._call_kakao_mobility_route(start_lat, start_lon, end_lat, end_lon)
        if kakao_result is not None:
            distance_km, car_min = kakao_result
            walk_min = distance_km / 3.3 * 60.0 if distance_km > 0 else 0.0
        else:
            distance_km = haversine_distance_km(start_lat, start_lon, end_lat, end_lon)
            walk_min = estimate_walk_time_minutes(distance_km)
            car_min = estimate_transit_time_minutes(distance_km, TransportMode.CAR)

        return distance_km, walk_min, car_min

    def _is_public_holiday(self, date_obj) -> bool:
        fixed_holidays = {
            (1, 1), (3, 1), (5, 5), (6, 6), (8, 15),
            (10, 3), (10, 9), (12, 25),
        }
        return (date_obj.month, date_obj.day) in fixed_holidays

    def _get_expected_wait_minutes(
        self,
        bakery: Dict[str, Any],
        constraint: DateTimeConstraint,
    ) -> float:
        wp = bakery.get("waiting_prediction") or {}
        preds = wp.get("predictions") or {}
        overall = wp.get("overall_stats") or {}

        ref_date: Optional[date] = None
        ref_time: Optional[time] = None

        if constraint.has_date_range and constraint.start_date:
            ref_date = constraint.start_date
            ref_time = constraint.start_time or constraint.end_time
        elif constraint.use_now_if_missing:
            now = datetime.now()
            ref_date = now.date()
            ref_time = now.time()

        weekday_name: Optional[str] = None
        if ref_date is not None:
            wd_idx = ref_date.weekday()
            weekday_name = KOREAN_WEEKDAY_MAP.get(wd_idx)

        time_band: Optional[str] = None
        if ref_time is not None:
            h = ref_time.hour
            if 10 <= h < 15:
                time_band = "lunch"
            elif 17 <= h < 21:
                time_band = "dinner"

        base_wait: float = 0.0

        if weekday_name and weekday_name in preds:
            day_pred = preds[weekday_name] or {}
            by_time = day_pred.get("by_time") or {}
            if time_band and time_band in by_time:
                band = by_time[time_band] or {}
                if "predicted_wait_minutes" in band:
                    try:
                        base_wait = float(band["predicted_wait_minutes"])
                    except Exception:
                        base_wait = 0.0
            if base_wait <= 0 and "predicted_wait_minutes" in day_pred:
                try:
                    base_wait = float(day_pred["predicted_wait_minutes"])
                except Exception:
                    base_wait = 0.0

        if base_wait <= 0 and "average_minutes" in overall:
            try:
                base_wait = float(overall["average_minutes"])
            except Exception:
                base_wait = 0.0

        if base_wait <= 0:
            return 0.0

        factor = 1.0

        if ref_date is not None:
            weekday_idx = ref_date.weekday()
            if weekday_idx >= 5:
                factor *= 1.2
            if self._is_public_holiday(ref_date):
                factor *= 1.3

        name = bakery.get("name") or bakery.get("slug_en") or ""
        total_reviews, _ = self.review_stats_cache.get(name, (0, {}))
        if total_reviews >= 2000:
            factor *= 1.3
        elif total_reviews >= 1000:
            factor *= 1.2
        elif total_reviews >= 500:
            factor *= 1.1

        return base_wait * factor

    def _get_earliest_open_minutes(self, bakery: Dict[str, Any]) -> Optional[int]:
        name = bakery.get("name") or bakery.get("slug_en") or ""
        if not name:
            return None
        weekly = self.business_hours_index.get(name)
        if not weekly:
            return None

        earliest: Optional[int] = None
        for wd in range(7):
            day_info = weekly.get(wd)
            if not day_info:
                continue
            open_t = day_info.get("open")
            if not open_t:
                continue
            minutes = open_t.hour * 60 + open_t.minute
            if earliest is None or minutes < earliest:
                earliest = minutes

        return earliest

    def _infer_start_minutes(
        self,
        constraint: DateTimeConstraint,
    ) -> Tuple[int, str]:
        if constraint.has_date_range and constraint.start_time is not None:
            h = constraint.start_time.hour
            m = constraint.start_time.minute
            return h * 60 + m, constraint.start_time.strftime("%H:%M")

        if constraint.use_now_if_missing:
            now = datetime.now()
            return now.hour * 60 + now.minute, f"현재 시각({now.strftime('%H:%M')})"

        return 11 * 60, "오전 11:00"

    def _format_minutes_to_hhmm(self, minutes: int) -> str:
        minutes = minutes % (24 * 60)
        h = minutes // 60
        m = minutes % 60
        return f"{h:02d}:{m:02d}"

    # ==============================
    #  동선 정렬
    # ==============================

    def _order_bakeries_by_route(
        self,
        ranked: List[Any],
        loc_filter: Optional[LocationFilter],
        travel_mode: str,
        constraint: DateTimeConstraint,
        menu_keywords: List[str],
    ) -> List[Tuple[Dict[str, Any], float]]:
        norm_ranked: List[Tuple[Dict[str, Any], float]] = []

        for item in ranked:
            bakery = None
            score = 0.0

            if isinstance(item, dict):
                if isinstance(item.get("bakery"), dict):
                    bakery = item["bakery"]
                    score = float(item.get("score", 0.0) or 0.0)
                else:
                    bakery = item
                    score = float(item.get("score", 0.0) or 0.0)
            elif isinstance(item, (tuple, list)):
                if len(item) >= 1 and isinstance(item[0], dict):
                    bakery = item[0]
                    if len(item) >= 2:
                        try:
                            score = float(item[1])
                        except Exception:
                            score = 0.0

            if isinstance(bakery, dict):
                norm_ranked.append((bakery, score))

        if len(norm_ranked) <= 1:
            return norm_ranked

        start_minutes, _ = self._infer_start_minutes(constraint)

        items: List[Dict[str, Any]] = []
        for idx, (bakery, score) in enumerate(norm_ranked):
            lat = None
            lon = None
            try:
                lat = float(bakery.get("latitude") or 0)
                lon = float(bakery.get("longitude") or 0)
                if lat == 0 or lon == 0:
                    lat, lon = None, None
            except Exception:
                lat, lon = None, None

            coord = (lat, lon) if (lat is not None and lon is not None) else None

            station_name = None
            station_index = -1
            if coord is not None:
                try:
                    s_name, s_lat, s_lon = find_nearest_subway_station(coord[0], coord[1])
                    station_name = _normalize_station_name_for_line(s_name) if s_name else None
                    if station_name:
                        station_index = get_subway_station_order_index(station_name)
                except Exception:
                    station_name = None
                    station_index = -1

            try:
                wait_min = self._get_expected_wait_minutes(bakery, constraint)
            except Exception:
                wait_min = 0.0

            open_min = self._get_earliest_open_minutes(bakery)
            base_score = float(score or 0.0)
            route_score = base_score

            if wait_min > 0:
                route_score += min(wait_min, 30.0) * 0.2

            if open_min is not None:
                delta = open_min - start_minutes
                if delta > 180:
                    if delta > 300:
                        route_score -= 1.5
                    else:
                        route_score -= 1.0

            items.append(
                {
                    "bakery": bakery,
                    "score": base_score,
                    "route_score": route_score,
                    "coord": coord,
                    "station_name": station_name,
                    "station_index": station_index,
                    "wait_minutes": float(wait_min or 0.0),
                    "open_minutes": open_min,
                    "orig_idx": idx,
                }
            )

        if len(items) <= 1:
            return norm_ranked

        origin_coord: Optional[Tuple[float, float]] = None
        if loc_filter is not None:
            lat = getattr(loc_filter, "lat", None)
            lon = getattr(loc_filter, "lon", None)
            kind = getattr(loc_filter, "kind", None)
            if kind == "point" and lat is not None and lon is not None:
                origin_coord = (lat, lon)

        return self._order_bakeries_by_route_distance(items, origin_coord, travel_mode)

    def _order_bakeries_by_route_distance(
        self,
        items: List[Dict[str, Any]],
        origin_coord: Optional[Tuple[float, float]],
        travel_mode: str,
    ) -> List[Tuple[Dict[str, Any], float]]:
        if not items:
            return []

        max_leg_km = self._max_leg_distance_km(travel_mode)

        if travel_mode == "walk":
            distance_weight = 0.8
        elif travel_mode == "car":
            distance_weight = 0.2
        else:
            distance_weight = 0.3

        if origin_coord is not None:
            best_item = None
            best_score = None
            for it in items:
                coord = it.get("coord")
                if coord is None:
                    continue
                d = haversine_distance_km(
                    origin_coord[0], origin_coord[1],
                    coord[0], coord[1],
                )
                base = it.get("route_score") or it.get("score") or 0.0
                comp = float(base) - distance_weight * d
                if best_score is None or comp > best_score:
                    best_score = comp
                    best_item = it
            if best_item is None:
                start_item = max(items, key=lambda x: (x.get("route_score") or x.get("score") or 0.0))
            else:
                start_item = best_item
        else:
            start_item = max(items, key=lambda x: (x.get("route_score") or x.get("score") or 0.0))

        used = set()
        route: List[Dict[str, Any]] = []
        route.append(start_item)
        used.add(start_item["orig_idx"])

        while len(used) < len(items):
            last = route[-1]
            last_coord = last.get("coord")
            if last_coord is None:
                break

            best_next = None
            best_comp = None

            for it in items:
                if it["orig_idx"] in used:
                    continue
                coord = it.get("coord")
                if coord is None:
                    continue
                d = haversine_distance_km(last_coord[0], last_coord[1], coord[0], coord[1])
                if d > max_leg_km:
                    continue

                base = it.get("route_score") or it.get("score") or 0.0
                comp = float(base) - distance_weight * d
                if best_comp is None or comp > best_comp:
                    best_comp = comp
                    best_next = it

            if best_next is None:
                remaining = [it for it in items if it["orig_idx"] not in used]
                if travel_mode == "walk":
                    break
                remaining_sorted = sorted(
                    remaining,
                    key=lambda x: (x.get("route_score") or x.get("score") or 0.0),
                    reverse=True,
                )
                route.extend(remaining_sorted)
                break

            route.append(best_next)
            used.add(best_next["orig_idx"])

        return [(it["bakery"], it["score"]) for it in route]

    # ==============================
    #  답변 요약
    # ==============================

    def _build_answer_summary(
        self,
        ranked_bakeries: List[Dict[str, Any]],
        loc_filter: LocationFilter,
        dt_constraint: DateTimeConstraint,
        transport_mode: TransportMode,
        menu_keywords: List[str],
        final_query: str,
    ) -> str:
        location_bits: List[str] = []

        loc_kind = getattr(loc_filter, "kind", None)
        loc_city = getattr(loc_filter, "city", None)
        loc_district = getattr(loc_filter, "district", None)

        if loc_kind == "district" and loc_city and loc_district:
            location_bits.append(f"{loc_city} {loc_district}")
        elif loc_kind == "city" and loc_city:
            location_bits.append(str(loc_city))
        elif loc_kind == "point":
            location_bits.append("지정 위치 주변")

        date_text = ""
        if dt_constraint.has_date_range and dt_constraint.start_date:
            if dt_constraint.end_date and dt_constraint.end_date != dt_constraint.start_date:
                date_text = f"{dt_constraint.start_date}~{dt_constraint.end_date}"
            else:
                date_text = f"{dt_constraint.start_date}"
        elif dt_constraint.use_now_if_missing:
            date_text = "현재 시각 기준"

        transport_text = {
            TransportMode.WALK: "도보",
            TransportMode.SUBWAY: "지하철",
            TransportMode.BUS: "버스",
            TransportMode.TRANSIT_MIXED: "대중교통",
            TransportMode.CAR: "자차",
        }.get(transport_mode, "이동수단 미지정")

        bakery_names = []
        for bakery in ranked_bakeries[:3]:
            name = bakery.get("name") or bakery.get("slug_en")
            if name:
                bakery_names.append(str(name))

        menu_text = ", ".join(menu_keywords[:5]) if menu_keywords else ""
        loc_text = " ".join(location_bits).strip()

        parts: List[str] = []
        parts.append("사용자는 빵집 추천을 요청했다.")
        if loc_text:
            parts.append(f"희망 위치는 {loc_text}이다.")
        if date_text:
            parts.append(f"방문 시점은 {date_text}이다.")
        if transport_text:
            parts.append(f"이동수단은 {transport_text} 기준이다.")
        if menu_text:
            parts.append(f"중점 키워드는 {menu_text}이다.")
        if bakery_names:
            parts.append(f"이번 답변에서는 {', '.join(bakery_names)} 등을 추천했다.")
        else:
            parts.append("조건에 맞는 추천 결과를 안내했다.")
        parts.append(f"최종 해석 질의는 '{final_query}'이다.")

        summary = " ".join(parts)
        return summary[:500].strip()

    # ==============================
    #  메인 질의 처리
    # ==============================

    def answer_query(
        self,
        query: str,
        keyword: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        logs: List[str] = []

        merged = self._merge_query_and_keyword(query=query, keyword=keyword)
        effective_query: str = merged["effective_query"]
        loc_filter: LocationFilter = merged["loc_filter"]
        transport_mode: TransportMode = merged["transport_mode"]
        dt_constraint: DateTimeConstraint = merged["dt_constraint"]
        menu_keywords: List[str] = merged["menu_keywords"]

        logs.extend(merged["loc_logs"])
        logs.extend(merged["transport_logs"])

        if (
            not dt_constraint.has_date_range
            and dt_constraint.start_time is None
            and dt_constraint.end_time is None
        ):
            dt_constraint.use_now_if_missing = True

        query_type = self._infer_query_type(effective_query)
        logs.append(f"🧭 질의 타입: {query_type}")
        logs.append(f"🧾 최종 해석 질의: {effective_query}")

        if query_type == "knowledge":
            answer_text = self._answer_knowledge_query_with_llm(effective_query)
            answer_summary = (
                f"사용자는 빵/디저트 지식 설명을 요청했다. "
                f"질문은 '{effective_query}'이며, 이번 답변에서는 해당 주제의 개념과 차이점을 설명했다."
            )
            return {
                "answer": answer_text,
                "final_query": effective_query,
                "answer_summary": answer_summary,
            }

        logs.append(
            "🕒 시간/날짜 파싱 결과: "
            f"has_date_range={dt_constraint.has_date_range}, "
            f"start_date={dt_constraint.start_date}, end_date={dt_constraint.end_date}, "
            f"start_time={dt_constraint.start_time}, end_time={dt_constraint.end_time}, "
            f"use_now_if_missing={dt_constraint.use_now_if_missing}"
        )
        logs.append(f"🍞 메뉴 키워드 인식: {menu_keywords}")

        intent_flags = detect_flagship_tour_intent(effective_query, menu_keywords)
        logs.append(f"🧭 의도 플래그: {intent_flags}")

        search_queries = generate_search_queries(
            user_query=effective_query,
            menu_keywords=menu_keywords,
            loc_filter=loc_filter,
            intent_flags=intent_flags,
        )
        logs.append("🔍 벡터 검색용 생성 쿼리:")
        for sq in search_queries:
            logs.append(f"   - {sq}")

        candidates = self._vector_search_bakeries(search_queries, top_k=80)
        logs.append(f"🔎 벡터 검색 기반 1차 후보: {len(candidates)}개")

        before_loc = len(candidates)
        candidates = filter_bakeries_by_location(candidates, loc_filter)
        logs.append(f"📍 위치/범위 필터 후 후보: {before_loc} → {len(candidates)}개")

        before_time = len(candidates)
        candidates, time_logs = self._filter_bakeries_by_datetime_constraint(
            candidates,
            dt_constraint,
        )
        logs.extend(time_logs)
        logs.append(f"🕒 시간 필터 후 후보: {before_time} → {len(candidates)}개")

        user_lat = getattr(loc_filter, "lat", None) if loc_filter is not None else None
        user_lon = getattr(loc_filter, "lon", None) if loc_filter is not None else None

        ranked_list, ranking_logs = rank_bakeries(
            user_query=effective_query,
            candidates=candidates,
            menu_keywords=menu_keywords,
            loc_filter=loc_filter,
            user_lat=user_lat,
            user_lon=user_lon,
            transport_mode=transport_mode,
            intent_flags=intent_flags,
        )
        logs.extend(ranking_logs)

        if ranked_list:
            if transport_mode == TransportMode.WALK:
                travel_mode_str = "walk"
            elif transport_mode == TransportMode.CAR:
                travel_mode_str = "car"
            else:
                travel_mode_str = "transit"

            ranked_list = self._order_bakeries_by_route(
                ranked=ranked_list,
                loc_filter=loc_filter,
                travel_mode=travel_mode_str,
                constraint=dt_constraint,
                menu_keywords=menu_keywords,
            )

        if self.llm_client is not None and ranked_list:
            ranked_list = self._rerank_with_llm(effective_query, ranked_list, max_items=min(3, len(ranked_list)))

        MAX_RESULTS = 10
        if len(ranked_list) > MAX_RESULTS:
            ranked_list = ranked_list[:MAX_RESULTS]

        explain_lines: List[str] = []
        explain_lines.append("=" * 60)
        explain_lines.append(f"🔍 '{effective_query}'")
        explain_lines.append("=" * 60)

        for log in logs:
            if not log:
                continue
            if log[0].isspace():
                explain_lines.append(log)
            else:
                explain_lines.append(f"   {log}")

        explain_lines.append("")

        if transport_mode in {TransportMode.SUBWAY, TransportMode.BUS, TransportMode.TRANSIT_MIXED}:
            route_desc = "대중교통 이동 기준 동선"
        elif transport_mode == TransportMode.WALK:
            route_desc = "도보 이동 기준 동선"
        elif transport_mode == TransportMode.CAR:
            route_desc = "자차 이동 기준 동선"
        else:
            route_desc = "이동 수단을 고려한 동선"

        if dt_constraint.has_date_range and dt_constraint.start_date:
            if dt_constraint.end_date and dt_constraint.start_date == dt_constraint.end_date:
                date_desc = f"{dt_constraint.start_date} 하루"
            elif dt_constraint.end_date:
                date_desc = f"{dt_constraint.start_date} ~ {dt_constraint.end_date}"
            else:
                date_desc = f"{dt_constraint.start_date} 이후"
        elif dt_constraint.use_now_if_missing:
            now_dt = datetime.now()
            date_desc = f"오늘 현재 시각 기준 ({now_dt.strftime('%Y-%m-%d %H:%M')})"
        else:
            date_desc = "요청하신 날짜/시간"

        explain_lines.append("안녕하세요, 30년간 제빵 현장에서 일해온 빵집 전문가입니다.")
        explain_lines.append("")
        explain_lines.append(
            f"요청하신 방문 기간/시간({date_desc})을 고려해서 "
            f"({route_desc} 포함) 아래와 같이 코스를 구성했습니다.\n"
        )

        ranked_bakeries_only = [b for b, _ in ranked_list]

        answer_body = self.render_answer(
            user_query=effective_query,
            ranked_bakeries=ranked_bakeries_only,
            loc_filter=loc_filter,
            dt_constraint=dt_constraint,
            transport_mode=transport_mode,
            intent_flags=intent_flags,
            menu_keywords=menu_keywords,
            debug_logs=logs,
        )

        full_answer = "\n".join(explain_lines) + "\n" + answer_body
        answer_summary = self._build_answer_summary(
            ranked_bakeries=ranked_bakeries_only,
            loc_filter=loc_filter,
            dt_constraint=dt_constraint,
            transport_mode=transport_mode,
            menu_keywords=menu_keywords,
            final_query=effective_query,
        )

        return {
            "answer": full_answer,
            "final_query": effective_query,
            "answer_summary": answer_summary,
        }

    def render_answer(
        self,
        user_query: str,
        ranked_bakeries: List[Dict[str, Any]],
        loc_filter: LocationFilter,
        dt_constraint: DateTimeConstraint,
        transport_mode: TransportMode,
        intent_flags: Dict[str, Any],
        menu_keywords: List[str],
        debug_logs: List[str],
    ) -> str:
        lines: List[str] = []

        if not ranked_bakeries:
            lines.append("죄송하지만, 주어진 조건에 맞는 빵집을 찾지 못했습니다.")
            lines.append("")
            lines.append("- 이동 수단이나 방문 지역/시간 조건을 조금 완화해서 다시 문의해 주세요.")
            return "\n".join(lines)

        total_travel_min: float = 0.0
        total_wait_min: float = 0.0

        start_minutes, start_label = self._infer_start_minutes(dt_constraint)
        current_time_min: float = float(start_minutes)

        if transport_mode == TransportMode.SUBWAY:
            mode_label = "지하철"
        elif transport_mode == TransportMode.BUS:
            mode_label = "버스"
        elif transport_mode == TransportMode.TRANSIT_MIXED:
            mode_label = "대중교통"
        elif transport_mode == TransportMode.CAR:
            mode_label = "자차"
        else:
            mode_label = "도보"

        lines.append(f"총 {len(ranked_bakeries)}곳의 빵집을 추천드립니다.\n")
        lines.append(
            f"(별도 방문 시작 시간이 명시되지 않아, 방문 시작 시각을 {start_label} 기준으로 가정했습니다.)\n"
        )

        prev_lat: Optional[float] = None
        prev_lon: Optional[float] = None
        prev_name: Optional[str] = None
        MAX_CLUSTER_WALK_MIN = 10

        for idx, bakery in enumerate(ranked_bakeries, start=1):
            name = bakery.get("name") or bakery.get("slug_ko") or bakery.get("slug_en") or f"추천 {idx}번 빵집"
            district = bakery.get("district") or bakery.get("_district") or ""
            road_address = bakery.get("road_address") or bakery.get("jibun_address") or bakery.get("address") or ""

            lat = None
            lon = None
            try:
                lat = float(bakery.get("latitude") or 0)
                lon = float(bakery.get("longitude") or 0)
                if lat == 0 or lon == 0:
                    lat, lon = None, None
            except Exception:
                lat, lon = None, None

            rating = _safe_get_rating(bakery)
            try:
                popularity = compute_popularity_score(bakery, self.review_stats_cache)
            except Exception:
                popularity = 0.0

            total_reviews, kw_counts = self.review_stats_cache.get(
                bakery.get("name") or bakery.get("slug_en") or "",
                (0, {}),
            )
            try:
                total_reviews_int = int(str(total_reviews).replace(",", ""))
            except Exception:
                total_reviews_int = 0

            feature_parts: List[str] = []
            if isinstance(kw_counts, dict) and kw_counts:
                top_items = sorted(kw_counts.items(), key=lambda x: x[1], reverse=True)[:5]
                for kw, cnt in top_items:
                    try:
                        cnt_int = int(str(cnt).replace(",", ""))
                    except Exception:
                        cnt_int = 0
                    feature_parts.append(f"\"{kw}\" {cnt_int}회")

            kd = bakery.get("keyword_details") or {}
            final_kw = kd.get("final_keywords") or []
            rep_keywords = ", ".join(final_kw[:8]) if final_kw else ""

            try:
                expected_wait = self._get_expected_wait_minutes(bakery, dt_constraint)
            except Exception:
                expected_wait = 0.0

            place_url = ""
            if lat is not None and lon is not None:
                place_url = build_kakao_place_url(name, lat, lon)

            station_line = ""
            if (
                lat is not None
                and lon is not None
                and transport_mode in {TransportMode.SUBWAY, TransportMode.TRANSIT_MIXED}
            ):
                try:
                    station_name, s_lat, s_lon = find_nearest_subway_station(lat, lon)
                except Exception:
                    station_name, s_lat, s_lon = "", 0.0, 0.0

                if station_name and s_lat and s_lon:
                    dist_km = haversine_distance_km(s_lat, s_lon, lat, lon)
                    walk_min = int(round(estimate_walk_time_minutes(dist_km)))
                    station_place_url = build_kakao_place_url(station_name, s_lat, s_lon)
                    station_line = (
                        f"🚇 지하철: '{station_name}'에서 하차 후 도보 약 {walk_min}분 내외\n"
                        f"   - 지하철역 위치(카카오맵): {station_place_url}"
                    )

            lines.append("=" * 50)
            lines.append(f"🥖 추천 {idx}: {name}")
            lines.append("=" * 50)

            if rating > 0 or total_reviews_int > 0 or popularity > 0:
                lines.append(
                    f"⭐ 통합 평점(추정): {rating:.2f}점 / 리뷰 규모: "
                    f"{total_reviews_int:,}건 수준 (인기도 점수: {popularity:.2f})"
                )
            elif rating > 0:
                lines.append(f"⭐ 통합 평점(추정): {rating:.2f}점")

            if district:
                lines.append(f"📍 위치: {district}")
            if road_address:
                lines.append(f"📡 도로명 주소: {road_address}")
            if place_url:
                lines.append(f"🔗 빵집 위치(카카오맵): {place_url}")

            if idx == 1:
                if mode_label in ["지하철", "버스", "대중교통"]:
                    lines.append(f"🧭 이동 수단: {mode_label} 기준으로 동선을 구성했습니다.")
                elif mode_label == "자차":
                    lines.append("🧭 이동 수단: 자차 기준으로 동선을 구성했습니다.")
                else:
                    lines.append("🧭 이동 수단: 도보 기준으로 동선을 구성했습니다.")

            if station_line:
                lines.append(station_line)

            leg_travel_min = 0.0
            if (
                idx > 1
                and prev_lat is not None
                and prev_lon is not None
                and lat is not None
                and lon is not None
                and prev_name
            ):
                try:
                    leg_km, walk_between_est, car_between_min = self._get_leg_distance_and_durations(
                        prev_lat, prev_lon, lat, lon
                    )
                    walk_between_min = int(round(walk_between_est))

                    if walk_between_min <= MAX_CLUSTER_WALK_MIN:
                        leg_travel_min = float(walk_between_min)
                        lines.append(f"➡ 이전 추천 매장 → 여기까지: 도보 약 {walk_between_min}분")
                        route_url = build_kakao_route_url(
                            "walk",
                            prev_name, prev_lat, prev_lon,
                            name, lat, lon,
                        )
                        if route_url:
                            lines.append(f"   - 도보 동선(카카오맵): {route_url}")
                    else:
                        if transport_mode in {
                            TransportMode.SUBWAY,
                            TransportMode.BUS,
                            TransportMode.TRANSIT_MIXED,
                        }:
                            if car_between_min <= 0:
                                transit_min = max(walk_between_min * 0.6, 10.0)
                            else:
                                if leg_km <= 3.0:
                                    transit_min = max(car_between_min * 2.0, walk_between_min * 0.6, 10.0)
                                else:
                                    transit_min = max(car_between_min * 1.5, walk_between_min * 0.5, 20.0)

                            leg_travel_min = float(transit_min)
                            lines.append(
                                f"➡ 이전 추천 매장 → 여기까지: 약 {leg_km:.2f}km / "
                                f"예상 {int(round(transit_min))}분 ({mode_label})"
                            )
                            route_url = build_kakao_route_url(
                                "traffic",
                                prev_name, prev_lat, prev_lon,
                                name, lat, lon,
                            )
                            if route_url:
                                lines.append(
                                    f"   - 대중교통 길찾기(카카오맵): {route_url}\n"
                                    "     (실제 버스/지하철 노선과 실시간 소요 시간은 위 링크에서 확인해 주세요.)"
                                )
                        elif transport_mode == TransportMode.CAR:
                            if car_between_min > 0:
                                car_min = car_between_min
                            else:
                                car_min = estimate_transit_time_minutes(leg_km, TransportMode.CAR)
                            leg_travel_min = float(car_min)
                            lines.append(
                                f"➡ 이전 추천 매장 → 여기까지: 약 {leg_km:.2f}km / "
                                f"예상 {int(round(car_min))}분 (자차)"
                            )
                            route_url = build_kakao_route_url(
                                "car",
                                prev_name, prev_lat, prev_lon,
                                name, lat, lon,
                            )
                            if route_url:
                                lines.append(f"   - 자차 길찾기(카카오맵): {route_url}")
                        else:
                            leg_travel_min = float(walk_between_min)
                            lines.append(f"➡ 이전 추천 매장 → 여기까지: 도보 약 {walk_between_min}분")
                            route_url = build_kakao_route_url(
                                "walk",
                                prev_name, prev_lat, prev_lon,
                                name, lat, lon,
                            )
                            if route_url:
                                lines.append(f"   - 도보 동선(카카오맵): {route_url}")
                except Exception:
                    leg_travel_min = 0.0

            total_travel_min += leg_travel_min

            open_minutes = self._get_earliest_open_minutes(bakery)
            arrival_time_min = current_time_min + leg_travel_min

            wait_for_open = 0.0
            if open_minutes is not None and arrival_time_min < open_minutes:
                wait_for_open = float(open_minutes - arrival_time_min)

            base_wait = float(expected_wait or 0.0)
            total_wait_for_shop = max(0.0, wait_for_open + base_wait)

            stay_minutes = float(self.avg_purchase_minutes)
            depart_time_min = arrival_time_min + total_wait_for_shop + stay_minutes
            total_wait_min += total_wait_for_shop

            if base_wait > 0:
                lines.append(
                    f"⏱ 평균 예상 대기시간(주말/공휴일/인기도 반영): 약 {int(round(base_wait))}분 기준"
                )

            lines.append("")
            lines.append("⏰ 방문 시간 계획(예상):")
            lines.append(f"   - 예상 도착 시각: {self._format_minutes_to_hhmm(int(round(arrival_time_min)))}")
            if leg_travel_min > 0:
                lines.append(f"   - 이전 매장에서 이동: 약 {int(round(leg_travel_min))}분")
            if wait_for_open > 0:
                if open_minutes is not None:
                    open_str = self._format_minutes_to_hhmm(int(open_minutes))
                    lines.append(
                        f"   - 오픈까지 대기: 약 {int(round(wait_for_open))}분 "
                        f"(영업 시작 시각 {open_str} 기준)"
                    )
                else:
                    lines.append(f"   - 오픈까지 대기: 약 {int(round(wait_for_open))}분")
            if base_wait > 0:
                lines.append(f"   - 줄 서는 시간(예상): 약 {int(round(base_wait))}분")
            lines.append(f"   - 매장 내 머무는 시간(구매/시식): 약 {int(round(stay_minutes))}분")
            lines.append(
                f"   → 다음 매장 이동 시작 시각: {self._format_minutes_to_hhmm(int(round(depart_time_min)))}"
            )

            current_time_min = depart_time_min

            lines.append("")
            lines.append("✨ 이 집의 특징(리뷰 키워드 상위):")
            if feature_parts:
                lines.append("   - " + ", ".join(feature_parts))
            else:
                lines.append("   - 리뷰 키워드 데이터가 충분하지 않습니다.")

            lines.append("")
            if rep_keywords:
                lines.append(f"   - 대표 메뉴/키워드: {rep_keywords}")
            else:
                lines.append("   - 대표 메뉴/키워드: (데이터 부족)")

            lines.append("")
            lines.append("👨‍🍳 전문가 코멘트:")
            lines.append(
                "   일정 수준 이상의 리뷰 수와 인기도를 가진 매장으로, "
                "빵지순례 코스로 묶어서 방문하기 좋은 집입니다."
            )
            lines.append("")

            prev_lat, prev_lon, prev_name = lat, lon, name

        lines.append("==================================================")
        lines.append("🧾 이 코스를 이렇게 짠 이유")
        lines.append("==================================================")

        menu_focus_line = build_menu_focus_sentence(
            menu_keywords=menu_keywords,
            has_menu_focus=bool(intent_flags.get("has_menu_focus", False)),
        )
        lines.append(menu_focus_line)

        if transport_mode in {TransportMode.SUBWAY, TransportMode.BUS, TransportMode.TRANSIT_MIXED}:
            lines.append(
                "- 대중교통 접근성과 후보 간 이동 효율을 고려해 동선을 정렬했습니다."
            )
        else:
            lines.append(
                "- 현재 위치 또는 첫 방문 매장을 기준으로 주변 빵집을 거리 기반으로 묶어 이동 효율을 높였습니다."
            )

        lines.append(
            "- 단순 거리뿐 아니라 인기도, 리뷰 수, 대기 가능성까지 함께 반영해 코스를 구성했습니다."
        )
        lines.append("")

        lines.append("⏱️ 예상 소요 시간 요약 (이동 + 줄 서기)")
        lines.append(f"- 매장 간 이동 시간 합계(대략): 약 {int(round(total_travel_min))}분")
        lines.append(f"- 줄 서는 시간(오픈 대기 포함, 대략): 약 {int(round(total_wait_min))}분")
        lines.append(
            "- 실제 소요 시간은 요일, 시간대, 실시간 대기 상황과 교통 상황에 따라 달라질 수 있습니다."
        )

        if intent_flags.get("debug", False) and debug_logs:
            lines.append("=" * 50)
            lines.append("[디버그 로그]")
            lines.extend(debug_logs)

        return "\n".join(lines)

    # ==============================
    #  지식 모드
    # ==============================

    def _answer_knowledge_query_with_llm(self, query: str) -> str:
        if self.llm_client is None:
            return "현재 빵 이론 설명용 LLM이 설정되어 있지 않습니다. 환경 설정 후 다시 시도해 주세요."

        system_prompt = (
            "당신은 30년 경력의 제과·제빵 전문가이자 빵/디저트 역사 연구자입니다. "
            "사용자는 빵집 추천이 아니라 빵과 디저트 자체에 대한 지식과 이해를 원합니다. "
            "종류, 특징, 차이점, 유래, 역사, 제법을 한국어로 전문적이지만 이해하기 쉽게 설명하세요."
        )

        user_prompt = (
            f"사용자의 질문:\n{query}\n\n"
            "다음 구조를 따라 답변해 주세요.\n"
            "1) 한 줄 요약\n"
            "2) 핵심 개념 정리\n"
            "3) 제과 실무 관점 팁\n"
            "4) 관련 키워드 2~3개"
        )

        try:
            resp = self.llm_client.chat.completions.create(
                model=self.llm_knowledge_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.35,
                max_tokens=1200,
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception:
            return "제과·제빵 지식 설명용 LLM 호출에 문제가 발생했습니다. 잠시 후 다시 시도해 주세요."

    # ==============================
    #  인터랙티브 모드
    # ==============================

    def interactive(self):
        print("============================================================")
        print("💬 빵집 추천 전문가와 대화하기")
        print("============================================================\n")
        print("안녕하세요! 30년 제빵 경력의 빵집 전문가입니다.")
        print("예)")
        print("  - '대전역 근처 휘낭시에 맛집 추천해줘'")
        print("  - '지금 바로 대전역 근처에서 갈 수 있는 빵집 추천해줘'")
        print("  - '시간 상관 없이 대전 대표 빵집 하루 코스 짜줘'")
        print("(종료: quit / exit / 종료)\n")

        while True:
            q = input("🤔 질문: ").strip()
            if q.lower() in ["quit", "exit"] or q in ["종료"]:
                print("종료합니다.")
                break
            if not q:
                continue

            result = self.answer_query(q)
            answer = result["answer"] if isinstance(result, dict) else str(result)
            summary = result.get("answer_summary") if isinstance(result, dict) else None

            print()
            print(answer)
            if summary:
                print("\n[answer_summary]")
                print(summary)
            print()


def _safe_get_rating(bakery: Dict[str, Any]) -> float:
    try:
        return float(_safe_rating(bakery))
    except Exception:
        return 0.0


def build_menu_focus_sentence(menu_keywords: List[str], has_menu_focus: bool) -> str:
    if has_menu_focus and menu_keywords:
        main_keywords = menu_keywords[:3]
        kw_text = " / ".join(main_keywords)
        return (
            f"- '{kw_text}' 관련 키워드가 많이 언급된 매장을 먼저 추린 뒤, "
            "그중에서 평점과 리뷰 수를 기준으로 1차 랭킹을 했습니다."
        )
    return "- 전체 빵집 중에서 평점과 리뷰 수를 기준으로 1차 랭킹을 했습니다."


if __name__ == "__main__":
    rag = BakeryExpertRAG()
    rag.interactive()