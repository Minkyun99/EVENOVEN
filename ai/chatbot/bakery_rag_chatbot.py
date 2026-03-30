import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from pgvector_config import PGVectorConfig
from pgvector_store import PGVectorStore

from subway_route_planner import optimize_transit_bakery_route, RouteStep

from request_parser import resolve_request_context, ResolvedRequestContext

from schemas import DateTimeConstraint, LocationFilter, TransportMode
from time_module import build_business_hours_index, is_available_in_period, get_trip_days
from canonical_bakery_schema import normalize_vector_upload_item

from location_module import (
    annotate_admin_areas,
    extract_location_from_query,
    filter_bakeries_by_location,
    filter_bakeries_by_location_with_auto_expand,
    detect_transport_mode,
    haversine,
    find_nearest_subway_station,
    build_kakao_place_url,
    build_kakao_route_url,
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

from route_planner_module import (
    DEFAULT_ROUTE_POLICY,
    plan_bakery_route,
    resolve_subway_json_path,
)
from visit_scheduler_module import schedule_bakery_visits

logger = logging.getLogger("evenoven.ai.bakery_rag_chatbot")

# base_keywords.json / alias_keywords.json 은 이 파일과 같은 디렉터리에 있다.
_THIS_DIR = Path(__file__).resolve().parent
DEFAULT_BASE_KEYWORDS_PATH = str(_THIS_DIR / "base_keywords.json")
DEFAULT_ALIAS_KEYWORDS_PATH = str(_THIS_DIR / "alias_keywords.json")

# =========================================================
# 인라인 fallback 키워드
# base_keywords.json을 찾지 못할 때 사용한다.
# base_keywords.json + alias_keywords.json 내용 기반.
# =========================================================
_FALLBACK_ALL_KEYWORDS: List[str] = [
    # menu
    "개성주악","까눌레","꽈배기","도넛","롤케이크","마들렌","마카롱","맘모스빵","머핀","몽블랑",
    "바게트","버터떡","베이글","브라우니","뺑오쇼콜라","산도","상하이 버터떡","샌드베이글",
    "샌드위치","서울버터떡","소금빵","수플레","슈","스콘","식빵","앙버터","에그타르트",
    "쫀득빵","쫀득쿠키","초코바게트","치아바타","케이크","쿠키","크로와상","크루키","크룽지",
    "타르트","파운드","파이","페스츄리","푸딩","프레첼","프렌치토스트","휘낭시에","두쫀쿠",
    # taste
    "건강한","고소꼬소","고소한","꿀조합","단짠","달달한","달콤한","담백한","매콤한","상큼한",
    "새콤달콤한","새콤한","씁쓸한","은은한","진득한","진한","진한 초콜릿","짭짤한","향긋한",
    # texture
    "겉바속쫀","겉바속촉","결이 살아있는","구운","꾸덕","꾸덕한","눅진","말랑","바삭","바삭한",
    "부드러운","부들부들","쫀득","쫀득한","쫄깃","쫄깃한","촉촉한","파사삭","폭신한","흐물한",
    # topping
    "감자","고구마","귤","그릭 요거트","단호박","딸기","땅콩","레몬","마늘","마시멜로우",
    "말차","말차초코","말차크림","망고","메밀","메이플","모찌","무화과","바나나","바닐라",
    "바질","밤","블루베리","사과","샤인머스캣","소시지","쏠티카라멜","앙버터","얼그레이",
    "오렌지","올리브","우유 크림","우유크림","자몽","체리","초코","초코크림","초콜릿","치즈",
    "카다이프","커스터드","코코아 번","크림","크림치즈","티코","팥","포도","피스타치오",
    "피스타치오 크림","피스타치오 페이스트","피칸","헤이즐넛",
    # store
    "SNS 감성","SNS 화제","가성비 좋아요","감성","넓은 좌석 공간","분위기 좋아요","사진 예뻐요",
    "애견동반","웨이팅","인기","인스타그래머블","재방문 의사","주차 가능","쾌적한 공간",
    "트렌드","핫플레이스",
]

_FALLBACK_ALIAS_MAP: Dict[str, str] = {
    # menu aliases
    "상하이버터떡": "상하이 버터떡", "버터 떡": "상하이 버터떡",
    "두바이 쫀득 쿠키": "두쫀쿠",
    "크루아상": "크로와상", "크로아상": "크로와상", "크롸상": "크로와상",
    "패스츄리": "페스츄리", "패스추리": "페스츄리",
    # taste aliases
    "달달한": "달콤한", "새콤한": "상큼한", "새콤달콤": "새콤달콤한", "고소": "고소한",
    # texture aliases
    "쫄깃": "쫄깃한", "쫄깃쫄깃": "쫄깃한",
    "쫀득": "쫀득한", "쫀득쫀득": "쫀득한",
    "바삭": "바삭한", "파사삭": "바삭한", "파삭한": "바삭한",
    "꾸덕": "꾸덕한", "촉촉": "촉촉한", "폭신": "폭신한",
    "부드러움": "부드러운", "부드럽": "부드러운",
    # topping aliases
    "우유크림": "우유 크림", "그릭요거트": "그릭 요거트",
    "마시멜로": "마시멜로우", "마쉬멜로": "마시멜로우", "마쉬멜로우": "마시멜로우",
    "말차크림": "말차", "초콜릿": "초코", "코누 초코": "초코", "초코 가루": "초코",
    "크림 치즈": "크림치즈", "피스타치오 페이스트": "피스타치오",
    # store aliases
    "사진잘나옴": "사진 예뻐요", "사진 잘 나옴": "사진 예뻐요",
    "주차가능": "주차 가능", "주차가능함": "주차 가능",
    "친절함": "친절해요", "쾌적함": "쾌적한 공간", "애견 동반": "애견동반",
}


def _load_alias_reverse_map(alias_path: str) -> Dict[str, str]:
    """
    alias_keywords.json → {alias: canonical} 역방향 매핑 반환.
    파일 로드 실패 시 인라인 fallback 사용.
    """
    if alias_path and os.path.exists(alias_path):
        try:
            with open(alias_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            result: Dict[str, str] = {}
            if isinstance(data, dict):
                for _cat, mapping in data.items():
                    if not isinstance(mapping, dict):
                        continue
                    for canonical, aliases in mapping.items():
                        canonical = str(canonical).strip()
                        if not canonical or not isinstance(aliases, list):
                            continue
                        for alias in aliases:
                            alias = str(alias).strip()
                            if alias:
                                result[alias] = canonical
            logger.info("alias_keywords 로드 완료: %d개 alias", len(result))
            return result
        except Exception as e:
            logger.warning("alias_keywords 로드 실패 — fallback 사용: %s", e)

    logger.info("alias_keywords fallback 사용: %d개", len(_FALLBACK_ALIAS_MAP))
    return dict(_FALLBACK_ALIAS_MAP)

GENERIC_NON_MENU_TOKENS = {
    "추천", "추천해줘", "추천해주세요", "추천해 주세요",
    "알려줘", "알려주세요", "찾아줘", "찾아주세요",
    "맛집", "빵집", "베이커리", "카페", "디저트",
    "루트", "코스", "일정", "오픈런",
}

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None


class BakeryExpertRAG:
    def __init__(
        self,
        base_keywords_path: Optional[str] = None,
        vectordb_path: str = "./bakery_vectordb_tuned",
        collection_name: str = "bakery_collection",
    ):
        self.base_keywords_path = (
            base_keywords_path
            or os.getenv("BASE_KEYWORDS_PATH")
            or DEFAULT_BASE_KEYWORDS_PATH
        )
        self.alias_keywords_path = (
            os.getenv("ALIAS_KEYWORDS_PATH")
            or DEFAULT_ALIAS_KEYWORDS_PATH
        )

        self.vectordb_path = vectordb_path
        self.collection_name = collection_name

        self.pgvector_config = PGVectorConfig.from_env()
        self.embedding_model = os.getenv("EMBEDDING_MODEL", "").strip()
        self.embedding_dim = self.pgvector_config.embedding_dim

        self.avg_purchase_minutes = 18

        self.llm_client = self._build_optional_llm_client()
        self.llm_answer_model = os.getenv("LLM_ANSWER_MODEL", "").strip() or None
        self.llm_memory_model = (
            os.getenv("LLM_MEMORY_MODEL", "").strip() or self.llm_answer_model
        )
        self.llm_knowledge_model = (
            os.getenv("LLM_KNOWLEDGE_MODEL", "").strip() or self.llm_answer_model
        )
        self.memory_max_chars = int(os.getenv("MEMORY_MAX_CHARS", "300"))
        self.memory_use_llm = os.getenv("MEMORY_USE_LLM", "true").strip().lower() in {
            "1", "true", "y", "yes", "on"
        }

        self.base_keywords: Dict[str, List[str]] = self._load_base_keywords_from_file()
        # alias_keywords → {alias: canonical} 역방향 매핑 (파일 없으면 인라인 fallback)
        self.alias_reverse_map: Dict[str, str] = _load_alias_reverse_map(self.alias_keywords_path)
        # menu_keywords_set: all_keywords 전체 + alias 원문 + 인라인 fallback 보장
        _base_kws: Set[str] = set(
            self.base_keywords.get("all_keywords", [])
            or [kw for cat in ["menu","taste","texture","topping","store"]
                for kw in self.base_keywords.get(cat, [])]
        )
        # base_keywords가 비어 있으면 인라인 fallback 사용
        if not _base_kws:
            _base_kws = set(_FALLBACK_ALL_KEYWORDS)
            logger.info("base_keywords fallback 사용: %d개", len(_base_kws))
        _alias_kws: Set[str] = set(self.alias_reverse_map.keys())
        self.menu_keywords_set: Set[str] = _base_kws | _alias_kws
        logger.info(
            "키워드 로드 완료: base=%d, alias=%d, total=%d",
            len(_base_kws), len(_alias_kws), len(self.menu_keywords_set),
        )

        self.vector_store = PGVectorStore(self.pgvector_config)
        self._embedding_client = self._build_optional_embedding_client()

        self.lazy_load_bakeries_on_startup = os.getenv(
            "LAZY_LOAD_BAKERIES_ON_STARTUP", "true"
        ).strip().lower() in {"1", "true", "y", "yes", "on"}
        self.bakeries: List[Dict[str, Any]] = []
        self.business_hours_index: Dict[str, Any] = {}
        self.review_stats_cache: Dict[str, Any] = {}
        self._runtime_indexes_loaded = False
        self._runtime_indexes_loading = False

        self.vector_store.ensure_extension()
        
        self.known_flagship_names: List[str] = []
        if self.lazy_load_bakeries_on_startup:
            logger.info(
                "BakeryExpertRAG initialized in lazy mode | bakeries=deferred | menu_keywords=%s | pg_table=%s",
                len(self.menu_keywords_set),
                self.pgvector_config.table,
            )
        else:
            loaded_count = self.reload_bakeries_from_source(force=True)
            logger.info(
                "BakeryExpertRAG initialized | bakeries=%s | menu_keywords=%s | pg_table=%s",
                loaded_count,
                len(self.menu_keywords_set),
                self.pgvector_config.table,
            )

    # =========================================================
    # Request parsing bridge
    # =========================================================

    def _resolve_request_context(
        self,
        message: str,
        keyword: Optional[Any] = None,
    ) -> ResolvedRequestContext:
        ctx = resolve_request_context(
            message=message,
            keyword=keyword,
            menu_keywords_set=self.menu_keywords_set,
            alias_reverse_map=self.alias_reverse_map,
        )

        logger.info(
            "[RequestContext]\n%s",
            "\n".join(ctx.logs),
        )
        logger.info(
            "[RequestContext] effective_query=%s | loc_filter=%s | search_queries=%s",
            ctx.effective_query,
            ctx.loc_filter,
            ctx.search_queries,
        )

        return ctx

    def _extract_keyword_dict(self, keyword: Optional[Any]) -> Dict[str, Any]:
        if keyword is None:
            return {}
        if isinstance(keyword, dict):
            return keyword
        try:
            if hasattr(keyword, "dict"):
                data = keyword.dict()
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        try:
            if hasattr(keyword, "model_dump"):
                data = keyword.model_dump()
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {}

    def _normalize_menu_keyword_text(self, value: Any) -> str:
        text = str(value or "").strip()
        return re.sub(r"\s+", " ", text)

    def _sanitize_menu_keywords(self, raw_keywords: Optional[List[Any]]) -> List[str]:
        if not raw_keywords:
            return []
        generic_compacts = {x.replace(" ", "") for x in GENERIC_NON_MENU_TOKENS}
        cleaned: List[str] = []
        seen = set()
        for raw in raw_keywords:
            kw = self._normalize_menu_keyword_text(raw)
            if not kw:
                continue
            compact = kw.replace(" ", "")
            if compact in generic_compacts:
                continue
            # alias → canonical 정규화 (예: "바삭" → "바삭한", "크루아상" → "크로와상")
            kw = self.alias_reverse_map.get(kw, kw)
            if kw not in self.menu_keywords_set:
                continue
            if kw in seen:
                continue
            seen.add(kw)
            cleaned.append(kw)
        return cleaned

    def _resolve_effective_menu_keywords(self, ctx: ResolvedRequestContext, keyword: Optional[Any]) -> List[str]:
        from_ctx = self._sanitize_menu_keywords(list(getattr(ctx, "menu_keywords", []) or []))
        if from_ctx:
            return from_ctx
        keyword_dict = self._extract_keyword_dict(keyword)
        return self._sanitize_menu_keywords(keyword_dict.get("keywords") or [])

    def _compact_query_text(self, text: str) -> str:
        value = str(text or "").strip()
        if not value:
            return ""
        value = re.sub(r"\btransit_mixed\b", "대중교통", value, flags=re.IGNORECASE)
        value = re.sub(r"\bsubway\b", "지하철", value, flags=re.IGNORECASE)
        value = re.sub(r"\bbus\b", "버스", value, flags=re.IGNORECASE)
        value = re.sub(r"\bwalk\b", "도보", value, flags=re.IGNORECASE)
        value = re.sub(r"\bcar\b", "자차", value, flags=re.IGNORECASE)
        value = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", value)
        value = re.sub(r"\s+", " ", value).strip()
        return value

    def _build_location_hint_phrases(self, loc_filter: Optional[LocationFilter]) -> List[str]:
        if loc_filter is None:
            return []

        city = str(getattr(loc_filter, "city", "") or "").strip()
        district = str(getattr(loc_filter, "district", "") or "").strip()
        name = str(getattr(loc_filter, "name", "") or "").strip()
        kind = str(getattr(loc_filter, "kind", "") or "").strip().lower()

        phrases: List[str] = []

        if city and district:
            phrases.append(f"{city} {district}")
        elif city:
            phrases.append(city)
        elif district:
            phrases.append(district)

        if kind == "point" and name:
            phrases.insert(0, name)

        out: List[str] = []
        seen = set()
        for p in phrases:
            p = self._compact_query_text(p)
            if p and p not in seen:
                seen.add(p)
                out.append(p)
        return out

    def _resolve_effective_search_queries(self, user_query: str, loc_filter: Optional[LocationFilter], menu_keywords: List[str]) -> List[str]:
        location_hints = self._build_location_hint_phrases(loc_filter)
        menu_text = " ".join([str(x).strip() for x in menu_keywords if str(x).strip()])
        queries: List[str] = []
        if location_hints and menu_text:
            loc = location_hints[0]
            queries.append(f"{loc} {menu_text} 빵집")
            queries.append(f"{loc} {menu_text} 베이커리")
        elif location_hints:
            queries.append(f"{location_hints[0]} 빵집")
        elif menu_text:
            queries.append(f"{menu_text} 빵집")
        if not queries:
            compact = self._compact_query_text(user_query)
            if compact:
                queries.append(compact)
        deduped: List[str] = []
        seen = set()
        for q in queries:
            q = self._compact_query_text(q)
            if not q or q in seen:
                continue
            seen.add(q)
            deduped.append(q)
        return deduped[:3]

    def _determine_vector_limit(self, loc_filter: Optional[LocationFilter], menu_keywords: List[str]) -> int:
        """
        벡터 검색 top-k 결정.
        위치 필터 + 영업시간 필터를 거치면 후보가 크게 줄므로 넉넉하게 가져간다.
        """
        kind = str(getattr(loc_filter, "kind", "") or "").lower()
        if kind in ("point",):
            # 좌표 반경 필터는 가장 공격적이므로 최대값 사용
            return 100
        if kind == "district":
            return 80
        if kind == "city":
            return 80
        if kind == "dong":
            return 80
        if menu_keywords:
            return 60
        return 40

    def _extract_candidate_menu_signal(self, bakery: Dict[str, Any], menu_keywords: List[str]) -> Tuple[float, int, float, int]:
        if not menu_keywords:
            return 0.0, 0, 0.0, 0
        keyword_details = bakery.get("keyword_details") or {}
        keyword_stats = keyword_details.get("keyword_stats") or {}
        final_keywords: List[str] = []
        for source in [bakery.get("final_keywords"), bakery.get("keywords"), keyword_details.get("final_keywords")]:
            if isinstance(source, list):
                for item in source:
                    token = str(item).strip().strip('"')
                    if token and token not in final_keywords:
                        final_keywords.append(token)
        review_kw_counts: Dict[str, int] = {}
        for rk in bakery.get("review_keywords") or []:
            kw = str((rk or {}).get("keyword") or "").strip().strip('"')
            if not kw:
                continue
            review_kw_counts[kw] = review_kw_counts.get(kw, 0) + int((rk or {}).get("count") or 0)
        score = 0.0
        total_pos_count = 0
        max_ratio = 0.0
        matched_count = 0
        for mk in menu_keywords:
            stat = keyword_stats.get(mk) or {}
            pos_count = int((stat or {}).get("pos_count") or 0)
            ratio = float((stat or {}).get("ratio") or 0.0)
            if pos_count <= 0:
                pos_count = int(review_kw_counts.get(mk) or 0)
            if mk in final_keywords:
                matched_count += 1
                score += 4.0
            if pos_count > 0:
                total_pos_count += pos_count
                score += min(pos_count, 30) * 0.35
            if ratio > 0:
                max_ratio = max(max_ratio, ratio)
                score += min(ratio, 1.0) * 8.0
        return score, total_pos_count, max_ratio, matched_count

    def _prefilter_candidates_by_menu_keywords(
        self,
        candidates: List[Dict[str, Any]],
        menu_keywords: List[str],
        logs: Optional[List[str]] = None,
        *,
        strict: bool = True,
    ) -> List[Dict[str, Any]]:
        if not candidates or not menu_keywords:
            return candidates

        scored = []
        for bakery in candidates:
            score, total_pos_count, max_ratio, matched_count = self._extract_candidate_menu_signal(
                bakery, menu_keywords
            )
            scored.append((score, total_pos_count, max_ratio, matched_count, bakery))

        strong = [row for row in scored if row[0] > 0 or row[1] > 0 or row[2] > 0 or row[3] > 0]
        weak = [row for row in scored if row[0] <= 0 and row[1] <= 0 and row[2] <= 0 and row[3] <= 0]

        strong.sort(key=lambda x: (x[0], x[1], x[2], x[3]), reverse=True)

        if strict:
            if strong:
                result = [row[4] for row in strong]
                if logs is not None:
                    logs.append(
                        f"🍞 메뉴 하드 필터 적용: 총 {len(candidates)}개 → {len(result)}개 유지 "
                        f"(weak={len(weak)} 제거)"
                    )
                return result

            if logs is not None:
                logs.append(
                    f"⚠️ 메뉴 키워드 일치 후보가 없어 전체 후보를 fallback으로 유지합니다. "
                    f"(총 {len(candidates)}개)"
                )
            return candidates

        result = [row[4] for row in strong] + [row[4] for row in weak]
        if logs is not None:
            logs.append(
                f"🍞 keyword_stats 기반 정렬: 총 {len(candidates)}개 "
                f"(strong={len(strong)}, weak={len(weak)})"
            )
        return result

    def _should_expand_location_filter(
        self,
        *,
        loc_filter: Optional[LocationFilter],
        transport_mode: Any,
        original_query: str,
        current_count: int,
        needed_count: int,
    ) -> bool:
        if loc_filter is None:
            return False

        kind = str(getattr(loc_filter, "kind", "") or "").lower()
        query_text = str(original_query or "")
        transport_text = str(getattr(transport_mode, "value", transport_mode) or "").lower()

        near_tokens = ("근처", "주변", "인근", "부근", "역", "출구")
        has_near_constraint = any(token in query_text for token in near_tokens)
        is_walk = transport_text in {"walk", "도보"}

        if current_count >= needed_count:
            return False
        if kind == "district":
            if current_count > 0:
                return False
            if is_walk or has_near_constraint:
                return False
        if kind == "point":
            if has_near_constraint or is_walk:
                return current_count <= 0
        if kind == "dong":
            if current_count > 0 and (is_walk or has_near_constraint):
                return False
        return True

    def _build_schedule_fallback_from_candidates(
        self,
        candidates: List[Dict[str, Any]],
        dt_constraint: DateTimeConstraint,
        *,
        per_day: int,
        trip_days: int,
        base_travel_minutes: int = 18,
    ) -> List[Dict[str, Any]]:
        if not candidates:
            return []

        trip_dates: List[str] = []
        try:
            from visit_scheduler_module import infer_trip_dates
            trip_dates = [d.isoformat() for d in infer_trip_dates(dt_constraint)]
        except Exception:
            trip_dates = []

        total_limit = min(len(candidates), max(1, per_day * max(1, trip_days)))
        result: List[Dict[str, Any]] = []

        current_day = 1
        current_time_min = 10 * 60
        count_in_day = 0

        for idx, bakery in enumerate(candidates[:total_limit], start=1):
            if count_in_day >= per_day:
                current_day += 1
                if current_day > trip_days:
                    break
                current_time_min = 10 * 60
                count_in_day = 0

            travel_min = self._safe_int(round(self._safe_float(bakery.get("_route_travel_min"), 0.0)), base_travel_minutes)
            if travel_min <= 0:
                travel_min = base_travel_minutes

            arrival_min = current_time_min + travel_min
            stay_min = self.avg_purchase_minutes
            depart_min = arrival_min + stay_min

            item = dict(bakery)
            item["_trip_day_index"] = current_day
            if current_day - 1 < len(trip_dates):
                item["_visit_date"] = trip_dates[current_day - 1]
            item["_arrival_time_min"] = arrival_min
            item["_stay_min"] = stay_min
            item["_depart_time_min"] = depart_min
            item["_expected_wait_min"] = self._safe_int(item.get("_expected_wait_min"), 0)
            item["_wait_open_min"] = 0
            item["_schedule_fallback"] = True
            item["_schedule_fallback_reason"] = "route_or_rank_fallback"
            if item.get("_route_order") is None:
                item["_route_order"] = idx
            result.append(item)

            current_time_min = depart_min + 10
            count_in_day += 1

        return result

    # =========================================================
    # Clients / Connections
    # =========================================================

    def _build_optional_llm_client(self):
        if OpenAI is None:
            return None

        api_key = (
            os.getenv("OPENAI_API_KEY")
            or os.getenv("UPSTAGE_API_KEY")
            or os.getenv("GMS_KEY")
        )
        if not api_key:
            return None

        base_url = (
            os.getenv("OPENAI_BASE_URL")
            or os.getenv("UPSTAGE_BASE_URL")
            or None
        )
        try:
            if base_url:
                return OpenAI(api_key=api_key, base_url=base_url)
            return OpenAI(api_key=api_key)
        except Exception:
            logger.warning("LLM client init failed", exc_info=True)
            return None

    def _build_optional_embedding_client(self):
        if OpenAI is None:
            return None

        api_key = (
            os.getenv("OPENAI_API_KEY")
            or os.getenv("UPSTAGE_API_KEY")
            or os.getenv("GMS_KEY")
        )
        if not api_key:
            return None

        base_url = (
            os.getenv("OPENAI_BASE_URL")
            or os.getenv("UPSTAGE_BASE_URL")
            or None
        )
        try:
            if base_url:
                return OpenAI(api_key=api_key, base_url=base_url)
            return OpenAI(api_key=api_key)
        except Exception:
            logger.warning("Embedding client init failed", exc_info=True)
            return None

    # =========================================================
    # Loaders
    # =========================================================

    def _load_base_keywords_from_file(self) -> Dict[str, List[str]]:
        default = {"menu": [], "taste": [], "texture": [], "topping": [], "store": [], "all_keywords": []}

        path = self.base_keywords_path
        if not path or not os.path.exists(path):
            logger.warning("base_keywords file not found: %s", path)
            return default

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            if not isinstance(data, dict):
                return default

            result: Dict[str, List[str]] = {}
            for key in ["menu", "taste", "texture", "topping", "store", "all_keywords"]:
                value = data.get(key) or []
                result[key] = [str(x).strip() for x in value if str(x).strip()] if isinstance(value, list) else []

            # all_keywords가 없으면 각 카테고리를 합쳐서 생성
            if not result.get("all_keywords"):
                merged, seen = [], set()
                for cat in ["menu", "taste", "texture", "topping", "store"]:
                    for kw in result.get(cat, []):
                        if kw not in seen:
                            merged.append(kw)
                            seen.add(kw)
                result["all_keywords"] = merged

            logger.info("base_keywords 로드 완료: all_keywords=%d개", len(result.get("all_keywords", [])))
            return result
        except Exception:
            logger.exception("failed to load base keywords")
            return default

    def reload_base_keywords_from_source(self) -> int:
        self.base_keywords = self._load_base_keywords_from_file()
        self.alias_reverse_map = _load_alias_reverse_map(self.alias_keywords_path)
        _base_kws: Set[str] = set(
            self.base_keywords.get("all_keywords", [])
            or [kw for cat in ["menu","taste","texture","topping","store"]
                for kw in self.base_keywords.get(cat, [])]
        )
        if not _base_kws:
            _base_kws = set(_FALLBACK_ALL_KEYWORDS)
        _alias_kws: Set[str] = set(self.alias_reverse_map.keys())
        self.menu_keywords_set = _base_kws | _alias_kws
        logger.info("키워드 재로드: base=%d, alias=%d, total=%d", len(_base_kws), len(_alias_kws), len(self.menu_keywords_set))
        return len(self.menu_keywords_set)

    def _build_runtime_indexes(self, bakeries: List[Dict[str, Any]]) -> None:
        annotate_admin_areas(bakeries, debug=False)
        self.business_hours_index = build_business_hours_index(bakeries)
        self.review_stats_cache = build_review_stats_cache(bakeries)

    def ensure_runtime_indexes_loaded(self, force: bool = False) -> int:
        if self._runtime_indexes_loaded and not force:
            return len(self.bakeries)

        if self._runtime_indexes_loading and not force:
            logger.info("runtime bakery indexes are already loading; using current cache")
            return len(self.bakeries)

        self._runtime_indexes_loading = True
        try:
            started_at = datetime.now()
            bakeries = self.vector_store.load_bakeries()
            self._build_runtime_indexes(bakeries)
            self.bakeries = bakeries
            self._runtime_indexes_loaded = True
            elapsed = (datetime.now() - started_at).total_seconds()
            logger.info(
                "runtime bakery indexes loaded | bakeries=%s | elapsed=%.2fs",
                len(self.bakeries),
                elapsed,
            )
            return len(self.bakeries)
        finally:
            self._runtime_indexes_loading = False

    def reload_bakeries_from_source(self, force: bool = True) -> int:
        return self.ensure_runtime_indexes_loaded(force=force)

    # =========================================================
    # Embedding / VectorDB
    # =========================================================

    def _embed_documents(
        self,
        texts: List[str],
        batch_size: int = 64,
    ) -> List[List[float]]:
        if not texts:
            return []

        if self._embedding_client is None or not self.embedding_model:
            raise RuntimeError("임베딩 클라이언트 또는 EMBEDDING_MODEL 설정이 없습니다.")

        vectors: List[List[float]] = []
        total = len(texts)

        for i in range(0, total, batch_size):
            batch = texts[i:i + batch_size]

            resp = self._embedding_client.embeddings.create(
                model=self.embedding_model,
                input=batch,
            )

            batch_vectors = [item.embedding for item in resp.data]

            for vec in batch_vectors:
                if len(vec) != self.embedding_dim:
                    raise ValueError(
                        f"임베딩 차원 불일치: expected={self.embedding_dim}, actual={len(vec)}"
                    )

            vectors.extend(batch_vectors)

            logger.info(
                "embedding progress: %s/%s",
                min(i + batch_size, total),
                total,
            )

        return vectors

    def upsert_documents(self, items: List[Dict[str, Any]]) -> int:
        if not items:
            return 0

        normalized_items = [normalize_vector_upload_item(item) for item in items]

        documents: List[str] = []
        for item in normalized_items:
            document = str(item.get("document") or "").strip()

            if not document:
                meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
                item = normalize_vector_upload_item(meta)
                document = str(item.get("document") or "").strip()

            if not document:
                name = str(item.get("name") or "")
                address = str(item.get("address") or "")
                region = str(item.get("region") or "")
                district = str(item.get("district") or "")
                keywords = ", ".join(((item.get("metadata") or {}).get("keywords") or []))
                document = "\n".join(
                    [
                        f"빵집 이름: {name}" if name else "",
                        f"주소: {address}" if address else "",
                        f"지역: {' '.join([x for x in [region, district] if x]).strip()}" if (region or district) else "",
                        f"키워드: {keywords}" if keywords else "",
                    ]
                ).strip()

                item["document"] = document

            documents.append(document)

        logger.info(
            "upsert_documents normalized | rows=%s | sample=%s",
            len(normalized_items),
            [
                {
                    "id": x.get("id"),
                    "name": x.get("name"),
                    "region": x.get("region"),
                    "district": x.get("district"),
                    "document_len": len(str(x.get("document") or "")),
                    "keywords_count": len(((x.get("metadata") or {}).get("keywords") or [])),
                    "review_keywords_count": len(((x.get("metadata") or {}).get("review_keywords") or [])),
                }
                for x in normalized_items[:5]
            ],
        )

        embeddings = self._embed_documents(documents)
        uploaded_count = self.vector_store.upsert_documents(normalized_items, embeddings)
        self.reload_bakeries_from_source()
        return uploaded_count
    # =========================================================
    # Query helpers
    # =========================================================

    def _infer_query_type(self, query: str) -> str:
        compact = (query or "").replace(" ", "").lower()

        # ── 빵/베이커리 관련 키워드 (있으면 off_topic 제외) ──────────────────
        bakery_tokens = [
            "빵", "베이커리", "케이크", "디저트", "소금빵", "크로와상",
            "에그타르트", "마카롱", "타르트", "도넛", "쿠키", "스콘",
            "바게트", "브리오슈", "뱅쇼", "까눌레", "휘낭시에", "마들렌",
            "추천", "방문", "코스", "루트", "일정", "맛집",
        ]

        # ── 명백한 off_topic 키워드 (빵 무관 일상/개인 질문) ──────────────────
        off_topic_tokens = [
            "넌누구", "너는누구", "누구야", "누구니", "이름이뭐야", "이름이뭐",
            "뭘할수있어", "뭘할수있니", "어떤ai", "어떤모델", "gpt", "claude",
            "챗gpt", "chatgpt", "openai", "anthropic", "ai야", "로봇이야",
            "날씨", "주식", "환율", "뉴스", "스포츠", "정치", "연예",
            "게임추천", "영화추천", "노래추천", "책추천",
            "오늘뭐해", "심심해", "안녕", "하이", "헬로", "ㅎㅇ",
            "테스트", "test", "hello", "hi",
        ]

        # 빵 관련 토큰이 있으면 무조건 recommendation/knowledge 처리
        if any(token in compact for token in bakery_tokens):
            pass  # fall through to knowledge/recommendation check
        else:
            # 빵 관련 토큰이 없고 off_topic 토큰이 있으면 off_topic
            if any(token in compact for token in off_topic_tokens):
                return "off_topic"
            # 빵 관련 토큰도 없고, 아주 짧은 질문 (5자 이하)이면서 추천 의도 없으면 off_topic
            if len(compact) <= 5 and not any(kw in compact for kw in ["추천", "맛집", "어디", "빵집", "위치"]):
                return "off_topic"

        knowledge_tokens = [
            "무슨뜻", "뜻", "설명", "차이", "비교", "유래",
            "역사", "정의", "종류", "어떻게만들", "제법",
            "레시피", "왜", "무엇",
        ]
        if any(token in compact for token in knowledge_tokens):
            return "knowledge"
        return "recommendation"

    def _answer_knowledge_query_with_llm(self, query: str) -> str:
        if self.llm_client is None or not self.llm_knowledge_model:
            return (
                "현재 지식 답변용 LLM이 설정되어 있지 않습니다.\n\n"
                f"질문: {query}\n"
                "LLM 설정 후 다시 시도해 주세요."
            )

        system_prompt = (
            "당신은 30년 경력의 제과·제빵 전문가입니다. "
            "사용자의 질문에 대해 한국어로 정확하고 이해하기 쉽게 설명하세요."
        )
        user_prompt = (
            f"사용자 질문: {query}\n\n"
            "다음 형식으로 답하세요.\n"
            "1) 한 줄 요약\n"
            "2) 핵심 설명\n"
            "3) 실무 팁\n"
            "4) 관련 키워드"
        )

        try:
            resp = self.llm_client.chat.completions.create(
                model=self.llm_knowledge_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.3,
                max_tokens=1200,
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception:
            logger.exception("knowledge llm failed")
            return "지식 답변 생성 중 오류가 발생했습니다."

    def _expand_loc_filter(
        self,
        loc_filter: Optional[LocationFilter],
        step: int = 0,
    ) -> Optional[LocationFilter]:
        """
        후보 부족 시 검색 반경을 단계적으로 확장한다.
        단, 원본 city가 있으면 절대 다른 시로 확장하지 않는다.
        - district -> 같은 city 전체
        - dong -> 같은 district / 같은 city
        - point -> 같은 city 내부 반경 확장
        """
        if loc_filter is None:
            return None

        kind = str(getattr(loc_filter, "kind", "none") or "none").lower()
        city = getattr(loc_filter, "city", None)
        district = getattr(loc_filter, "district", None)

        if step == 0:
            return loc_filter

        if step == 1:
            if kind == "district":
                return LocationFilter(
                    kind="city",
                    city=city,
                    district=None,
                    name=city,
                )

            if kind == "dong":
                return LocationFilter(
                    kind="district",
                    city=city,
                    district=district,
                    name=district,
                )

            if kind == "point":
                radius = float(getattr(loc_filter, "radius_km", None) or 1.5)
                return LocationFilter(
                    kind="point",
                    city=city,
                    district=district,
                    name=getattr(loc_filter, "name", None),
                    lat=getattr(loc_filter, "lat", None),
                    lon=getattr(loc_filter, "lon", None),
                    radius_km=radius * 2.0,
                )

        if step >= 2:
            if city:
                return LocationFilter(
                    kind="city",
                    city=city,
                    district=None,
                    name=city,
                )
            return loc_filter

        return loc_filter

    def _hard_filter_to_original_city(
        self,
        candidates: List[Dict[str, Any]],
        original_loc_filter: Optional[LocationFilter],
    ) -> List[Dict[str, Any]]:
        """
        원본 요청에 city가 명시되어 있으면, 어떤 확장/후처리 이후에도
        최종 후보는 반드시 같은 city 안에만 남긴다.
        """
        if not candidates or original_loc_filter is None:
            return candidates

        original_city = str(getattr(original_loc_filter, "city", "") or "").strip()
        if not original_city:
            return candidates

        filtered: List[Dict[str, Any]] = []
        for bakery in candidates:
            bakery_city = str(
                bakery.get("city")
                or bakery.get("region")
                or bakery.get("_city")
                or ""
            ).strip()

            address_blob = " ".join(
                [
                    str(bakery.get("address") or "").strip(),
                    str(bakery.get("road_address") or "").strip(),
                    str(bakery.get("jibun_address") or "").strip(),
                    str(bakery.get("roadAddress") or "").strip(),
                    str(bakery.get("jibunAddress") or "").strip(),
                ]
            ).strip()

            city_ok = False
            if bakery_city:
                city_ok = bakery_city == original_city
            elif original_city and original_city in address_blob:
                city_ok = True

            if city_ok:
                filtered.append(bakery)

        return filtered

    def _dedup_candidates(
        self,
        candidates: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """bakery_id + name 기준 중복 제거."""
        seen_ids: set = set()
        seen_names: set = set()
        result: List[Dict[str, Any]] = []
        for b in candidates:
            uid = str(
                b.get("bakery_id") or b.get("id") or b.get("_doc_id") or ""
            ).strip()
            name = str(b.get("name") or b.get("bakery_name") or "").strip()

            if uid:
                if uid in seen_ids:
                    continue
                seen_ids.add(uid)
            elif name:
                if name in seen_names:
                    continue
            if name:
                seen_names.add(name)
            result.append(b)
        return result

    def _build_daily_schedules(
        self,
        recommended_bakeries: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """flat recommendedBakeries → 일자별 그룹 배열로 변환."""
        if not recommended_bakeries:
            return []
        groups: Dict[int, Dict[str, Any]] = {}
        for bakery in recommended_bakeries:
            day = bakery.get("tripDayIndex")
            if not isinstance(day, int) or day < 1:
                day = 1
            if day not in groups:
                groups[day] = {"day": day, "date": bakery.get("visitDate"), "bakeries": []}
            groups[day]["bakeries"].append(bakery)
        result: List[Dict[str, Any]] = []
        for day in sorted(groups.keys()):
            group = groups[day]
            bakeries = group["bakeries"]
            bakeries.sort(key=lambda b: (b.get("routeOrder") or 999))
            date_str = group.get("date") or ""
            label = f"{day}일차"
            if date_str:
                try:
                    from datetime import date as _date
                    d = _date.fromisoformat(date_str)
                    label = f"{day}일차 ({d.month}/{d.day})"
                except Exception:
                    label = f"{day}일차 ({date_str})"
            total_travel = sum(
                int((b.get("schedule") or {}).get("travelMinutes")
                    or b.get("travelMinutesFromPrev") or b.get("_route_travel_min") or 0)
                for b in bakeries
            )
            total_wait = sum(
                int((b.get("schedule") or {}).get("waitingMinutes")
                    or b.get("waitMinutes") or b.get("_expected_wait_min") or 0)
                for b in bakeries
            )
            total_stay = sum(
                int((b.get("schedule") or {}).get("stayMinutes")
                    or b.get("stayMinutes") or b.get("_stay_min") or 0)
                for b in bakeries
            )
            start_time = next(
                ((b.get("schedule") or {}).get("arrivalTime") or b.get("arrivalTime")
                 for b in bakeries
                 if (b.get("schedule") or {}).get("arrivalTime") or b.get("arrivalTime")),
                None,
            )
            end_time = next(
                ((b.get("schedule") or {}).get("departureTime") or b.get("nextDepartureTime")
                 for b in reversed(bakeries)
                 if (b.get("schedule") or {}).get("departureTime") or b.get("nextDepartureTime")),
                None,
            )
            result.append({
                "day": day, "date": date_str or None, "label": label,
                "bakeries": bakeries,
                "summary": {
                    "totalBakeries": len(bakeries),
                    "totalTravelMinutes": total_travel,
                    "totalWaitMinutes": total_wait,
                    "totalStayMinutes": total_stay,
                    "estimatedStartTime": start_time,
                    "estimatedEndTime": end_time,
                },
            })
        return result

    def _build_bakery_lookup(self) -> Dict[str, Dict[str, Any]]:
        """
        self.bakeries를 여러 키로 인덱싱하여 빠른 조회 테이블 생성.
        구버전 chromadb → bakery_by_slug[slug] 패턴을 pgvector 환경에서 재현.
        """
        lookup: Dict[str, Dict[str, Any]] = {}
        for b in self.bakeries:
            for field in ("bakery_id", "id", "_doc_id", "slug", "slug_en", "slug_ko", "name", "bakery_name"):
                val = str(b.get(field) or "").strip()
                if val and val not in lookup:
                    lookup[val] = b
        return lookup

    def _enrich_from_local_cache(
        self,
        pgvector_results: List[Dict[str, Any]],
        local_lookup: Dict[str, Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        pgvector 검색 결과(주소·좌표 없음)를 in-memory 마스터 데이터로 병합.
        구버전: chroma doc_id → bakery_by_slug[slug] 에서 전체 데이터 조회와 동일한 역할.
        주소·좌표·영업시간 등 위치 필터·스케줄에 필요한 필드를 복원한다.
        """
        enriched = []
        for pv in pgvector_results:
            matched = None
            for field in ("bakery_id", "id", "_doc_id", "slug", "slug_en", "slug_ko", "name", "bakery_name"):
                val = str(pv.get(field) or "").strip()
                if val and val in local_lookup:
                    matched = local_lookup[val]
                    break

            if matched:
                # 마스터 데이터를 base로 하고 pgvector 점수 필드만 덮어쓰기
                merged = dict(matched)
                for score_field in ("final_score", "_score", "score", "_similarity", "_doc_id"):
                    if pv.get(score_field) is not None:
                        merged[score_field] = pv[score_field]
            else:
                # 마스터에서 못 찾으면 pgvector 결과 그대로 사용
                merged = dict(pv)

            enriched.append(merged)
        return enriched

    def _search_candidates_vectordb(
        self,
        queries: List[str],
        limit_per_query: int = 12,
    ) -> List[Dict[str, Any]]:
        if not queries:
            self.ensure_runtime_indexes_loaded()
            return list(self.bakeries)

        # 마스터 데이터 확보 (주소·좌표·영업시간 포함) 및 lookup 테이블 구성
        self.ensure_runtime_indexes_loaded()
        local_lookup = self._build_bakery_lookup()

        by_key: Dict[str, Dict[str, Any]] = {}

        for q in queries:
            try:
                query_embedding = self._embed_documents([q])[0]
                results = self.vector_store.search(query_embedding, limit=limit_per_query)
            except Exception:
                logger.warning(
                    "pgvector query failed. fallback to local bakeries. query=%s",
                    q,
                    exc_info=True,
                )
                return list(self.bakeries)

            # pgvector 결과를 마스터 데이터로 enrich — 주소·좌표 복원
            enriched = self._enrich_from_local_cache(results, local_lookup)

            for bakery in enriched:
                key = str(
                    bakery.get("_doc_id")
                    or bakery.get("bakery_id")
                    or bakery.get("id")
                    or bakery.get("name")
                )
                if key not in by_key:
                    by_key[key] = bakery

        if by_key:
            return list(by_key.values())

        return list(self.bakeries)

    def _safe_float(self, value: Any, default: float = 0.0) -> float:
        try:
            if value in (None, "", "None"):
                return default
            return float(value)
        except Exception:
            return default

    def _safe_int(self, value: Any, default: int = 0) -> int:
        try:
            if value in (None, "", "None"):
                return default
            return int(value)
        except Exception:
            return default

    def _extract_bakery_lat_lon(self, bakery: Dict[str, Any]) -> Tuple[float, float]:
        lat = self._safe_float(
            bakery.get("latitude", bakery.get("lat", bakery.get("y"))),
            0.0,
        )
        lon = self._safe_float(
            bakery.get("longitude", bakery.get("lng", bakery.get("lon", bakery.get("x")))),
            0.0,
        )
        return lat, lon

    def _infer_center_point_from_bakeries(
        self,
        bakeries: List[Dict[str, Any]],
    ) -> Tuple[Optional[float], Optional[float]]:
        coords: List[Tuple[float, float]] = []
        for bakery in bakeries[:12]:
            lat, lon = self._extract_bakery_lat_lon(bakery)
            if lat > 0.0 and lon > 0.0:
                coords.append((lat, lon))

        if not coords:
            return None, None

        avg_lat = sum(x[0] for x in coords) / len(coords)
        avg_lon = sum(x[1] for x in coords) / len(coords)
        return avg_lat, avg_lon

    def _resolve_route_start_point_enhanced(
        self,
        loc_filter: Optional[LocationFilter],
        candidates: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[Optional[float], Optional[float]]:
        lat, lon = self._resolve_route_start_point(loc_filter)
        if lat is not None and lon is not None:
            return lat, lon

        if candidates:
            return self._infer_center_point_from_bakeries(candidates)

        return None, None
    
    def _resolve_route_start_point(
        self,
        loc_filter: Optional[LocationFilter],
    ) -> Tuple[Optional[float], Optional[float]]:
        if loc_filter is None:
            return None, None

        if getattr(loc_filter, "kind", None) == "point":
            lat = self._safe_float(getattr(loc_filter, "lat", None), 0.0)
            lon = self._safe_float(getattr(loc_filter, "lon", None), 0.0)
            if lat > 0.0 and lon > 0.0:
                return lat, lon

        return None, None


    def _apply_subway_route_steps(
        self,
        ordered_bakeries: List[Dict[str, Any]],
        route_steps: List[RouteStep],
    ) -> List[Dict[str, Any]]:
        """
        subway_route_planner 결과(RouteStep)를 bakery dict에 다시 주입한다.
        render_answer(), _build_recommended_bakeries()에서 사용할 수 있도록
        _route_* 메타데이터를 append한다.
        """
        if not ordered_bakeries:
            return []

        result = [dict(b) for b in ordered_bakeries]
        if not route_steps:
            return result

        step_map: Dict[str, RouteStep] = {}

        for step in route_steps:
            bakery = step.bakery or {}
            key = str(
                bakery.get("_doc_id")
                or bakery.get("bakery_id")
                or bakery.get("id")
                or bakery.get("name")
            )
            step_map[key] = step

        prev_lat: Optional[float] = None
        prev_lon: Optional[float] = None
        prev_name: str = "출발지"

        for idx, bakery in enumerate(result, start=1):
            key = str(
                bakery.get("_doc_id")
                or bakery.get("bakery_id")
                or bakery.get("id")
                or bakery.get("name")
            )
            step = step_map.get(key)
            if not step:
                continue

            bakery["_route_order"] = idx
            bakery["_arrival_time_min"] = round(step.arrival_time_min, 1)
            bakery["_route_arrival_time_min"] = round(step.arrival_time_min, 1)
            bakery["_route_travel_min"] = round(step.travel_from_prev_min, 1)
            bakery["_route_walk_min"] = round(step.walk_to_bakery_min, 1)
            bakery["_route_transfer_count"] = int(step.transfer_count)
            bakery["_route_subway_path"] = list(step.subway_path or [])
            bakery["_subway_path"] = list(step.subway_path or [])
            bakery["_route_source"] = "subway_graph"
            bakery["_route_mode"] = TransportMode.SUBWAY.value
            bakery["_route_transport_mode"] = TransportMode.SUBWAY.value
            if step.subway_path:
                bakery["_nearest_station_name"] = step.subway_path[-1]

            lat, lon = self._extract_bakery_lat_lon(bakery)
            bakery["_route_distance_m"] = int(round(haversine_distance_km(prev_lat, prev_lon, lat, lon) * 1000.0)) if prev_lat and prev_lon and lat and lon else 0
            if prev_lat is not None and prev_lon is not None:
                bakery["_route_from_lat"] = round(prev_lat, 6)
                bakery["_route_from_lon"] = round(prev_lon, 6)
                bakery["_route_from_name"] = prev_name

            if lat > 0.0 and lon > 0.0:
                prev_lat, prev_lon = lat, lon
                prev_name = str(
                    bakery.get("name")
                    or bakery.get("bakery_name")
                    or bakery.get("slug_en")
                    or f"빵집 {idx}"
                ).strip()

        return result


    def _plan_route_with_subway_support(
        self,
        bakeries: List[Dict[str, Any]],
        transport_mode: TransportMode,
        loc_filter: Optional[LocationFilter],
        logs: Optional[List[str]] = None,
        trip_days: int = 1,
    ) -> List[Dict[str, Any]]:
        """
        - SUBWAY 모드: subway_route_planner 기반 전국 지하철 그래프 최적화
        - 그 외: route_planner_module의 카카오 API/좌표 기반 경로 계획 사용
        """
        if not bakeries:
            return []

        if transport_mode != TransportMode.SUBWAY:
            planned = self._plan_route(
                bakeries=bakeries,
                transport_mode=transport_mode,
                loc_filter=loc_filter,
            )
            if logs is not None and planned:
                kakao_count = sum(1 for b in planned if str(b.get("_route_source") or "") == "kakao")
                logs.append(
                    f"🛣️ 일반 경로 계산 완료: {len(planned)}개 / Kakao 실경로 반영 {kakao_count}구간"
                )
            return planned

        subway_json = resolve_subway_json_path()
        start_lat, start_lng = self._resolve_route_start_point_enhanced(loc_filter, bakeries)

        try:
            # trip_days에 맞게 max_results 계산:
            # 당일=8, 1박2일=10, 2박3일=15, 3박4일+=20
            per_day_route = 5 if trip_days > 1 else 8
            needed = trip_days * per_day_route
            route_max = min(len(bakeries), max(needed, 8))

            ordered_bakeries, route_steps = optimize_transit_bakery_route(
                ranked_bakeries=bakeries,
                subway_json_path=subway_json,
                start_lat=start_lat,
                start_lng=start_lng,
                score_key="final_score",
                max_walk_min=15.0,
                max_leg_min=20.0,
                max_results=route_max,
            )

            enriched = self._apply_subway_route_steps(ordered_bakeries, route_steps)

            if logs is not None:
                logs.append(
                    f"🚇 전국 지하철 그래프 기반 경로 계산: {len(route_steps)}개 스텝 / 시작좌표={'있음' if start_lat and start_lng else '없음'}"
                )

            logger.info(
                "[SubwayRoute] ordered=%d steps=%d start=(%s,%s)",
                len(ordered_bakeries),
                len(route_steps),
                start_lat,
                start_lng,
            )
            return enriched

        except Exception:
            logger.exception("subway route optimization failed")
            if logs is not None:
                logs.append("⚠️ 지하철 경로 최적화 실패 → 기존 일반 경로 계획으로 fallback")
            return self._plan_route(
                bakeries=bakeries,
                transport_mode=transport_mode,
                loc_filter=loc_filter,
            )

    def _plan_route(
        self,
        bakeries: List[Dict[str, Any]],
        transport_mode: TransportMode,
        loc_filter: Optional[LocationFilter],
    ) -> List[Dict[str, Any]]:
        subway_json = resolve_subway_json_path()

        return plan_bakery_route(
            bakeries=bakeries,
            transport_mode=transport_mode,
            loc_filter=loc_filter,
            subway_json_path=subway_json,
            policy=DEFAULT_ROUTE_POLICY,
        )

    def _rerank_with_llm(
        self,
        user_query: str,
        ranked_list: List[Tuple[Dict[str, Any], float]],
        max_items: int = 5,
    ) -> List[Tuple[Dict[str, Any], float]]:
        return ranked_list

    # =========================================================
    # Time / summary helpers
    # =========================================================

    def _infer_start_minutes(
        self,
        dt_constraint: DateTimeConstraint,
    ) -> Tuple[int, str]:
        if dt_constraint.start_time is not None:
            return (
                dt_constraint.start_time.hour * 60 + dt_constraint.start_time.minute,
                dt_constraint.start_time.strftime("%H:%M"),
            )

        now = datetime.now()

        is_today_request = bool(getattr(dt_constraint, "is_today_request", False))
        is_immediate_request = bool(getattr(dt_constraint, "is_immediate_request", False))

        if is_immediate_request:
            return now.hour * 60 + now.minute, now.strftime("%H:%M")

        if is_today_request:
            return now.hour * 60 + now.minute, now.strftime("%H:%M")

        if getattr(dt_constraint, "use_now_if_missing", False):
            return now.hour * 60 + now.minute, now.strftime("%H:%M")

        return 10 * 60, "10:00"

    def _format_minutes_to_hhmm(self, total_minutes: int) -> str:
        total_minutes = max(0, int(total_minutes))
        hour = (total_minutes // 60) % 24
        minute = total_minutes % 60
        return f"{hour:02d}:{minute:02d}"

    def _build_answer_summary(
        self,
        ranked_bakeries: List[Dict[str, Any]],
        loc_filter: Optional[LocationFilter],
        dt_constraint: DateTimeConstraint,
        transport_mode: TransportMode,
        menu_keywords: List[str],
        final_query: str,
    ) -> str:
        if not ranked_bakeries:
            return (
                f"사용자는 '{final_query}' 조건으로 빵집 추천을 요청했으나 "
                "적합한 매장을 찾지 못했다."
            )

        names = [
            str(b.get("name") or b.get("slug_en") or "이름 없는 빵집")
            for b in ranked_bakeries[:3]
        ]

        loc_desc = ""
        if loc_filter is not None:
            if getattr(loc_filter, "district", None):
                loc_desc = f"{loc_filter.city or ''} {loc_filter.district}".strip()
            elif getattr(loc_filter, "city", None):
                loc_desc = str(loc_filter.city)

        menu_desc = ", ".join(menu_keywords[:3]) if menu_keywords else "일반 추천"
        trip_days = get_trip_days(dt_constraint)

        return (
            f"사용자는 '{final_query}' 조건으로 빵집 추천을 요청했다. "
            f"지역은 '{loc_desc or '전체'}', 이동수단은 '{transport_mode.value}', "
            f"메뉴 포커스는 '{menu_desc}', 일정은 '{trip_days}일'이며 "
            f"추천 매장은 {', '.join(names)}이다."
        )

    # =========================================================
    # Main query
    # =========================================================

    def _build_recommended_bakeries(
        self,
        ranked_bakeries: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []

        for idx, bakery in enumerate(ranked_bakeries, start=1):
            bakery_id = (
                bakery.get("bakery_id")
                or bakery.get("id")
                or bakery.get("_doc_id")
            )

            slug = (
                bakery.get("slug")
                or bakery.get("slug_en")
                or bakery.get("slug_ko")
            )

            name = (
                bakery.get("name")
                or bakery.get("bakery_name")
                or bakery.get("slug_en")
                or bakery.get("slug_ko")
                or f"빵집 {idx}"
            )

            road_address = bakery.get("road_address") or bakery.get("roadAddress")
            jibun_address = bakery.get("jibun_address") or bakery.get("jibunAddress")
            address = (
                bakery.get("address")
                or road_address
                or jibun_address
                or ""
            )

            latitude = self._safe_float(
                bakery.get("latitude", bakery.get("lat", bakery.get("y"))),
                0.0,
            )
            longitude = self._safe_float(
                bakery.get("longitude", bakery.get("lng", bakery.get("lon", bakery.get("x")))),
                0.0,
            )

            rating = self._safe_float(
                bakery.get("rating", self._safe_get_rating(bakery)),
                0.0,
            )
            review_count = self._safe_int(bakery.get("review_count"), 0)
            popularity = self._safe_float(
                compute_popularity_score(bakery, self.review_stats_cache),
                0.0,
            )

            arrival_time_min = bakery.get("_arrival_time_min")
            depart_time_min = bakery.get("_depart_time_min")
            wait_min = self._safe_int(bakery.get("_expected_wait_min"), 0)
            stay_min = self._safe_int(bakery.get("_stay_min"), 0)
            open_wait_min = self._safe_int(bakery.get("_wait_open_min"), 0)
            purchase_min = max(0, stay_min - wait_min)

            travel_min = self._safe_int(round(self._safe_float(bakery.get("_route_travel_min"), 0.0)))
            walk_min = self._safe_int(round(self._safe_float(bakery.get("_route_walk_min"), 0.0)))
            transfer_count = self._safe_int(bakery.get("_route_transfer_count"), 0)
            distance_m = self._safe_int(bakery.get("_route_distance_m"), 0)

            nearest_station = (
                bakery.get("_nearest_station_name")
                or bakery.get("nearest_subway_station_name")
                or ""
            )

            final_keywords = bakery.get("final_keywords") or bakery.get("keywords") or []
            if not isinstance(final_keywords, list):
                final_keywords = []

            route_from_name = bakery.get("_route_from_name") or "출발지"
            route_from_lat = self._safe_float(bakery.get("_route_from_lat"), 0.0)
            route_from_lon = self._safe_float(bakery.get("_route_from_lon"), 0.0)
            route_mode = str(
                bakery.get("_route_mode")
                or bakery.get("_route_transport_mode")
                or ""
            ).strip() or None
            travel_source = str(bakery.get("_route_source") or "fallback").strip()

            kakao_route_url = None
            if route_mode and route_from_lat > 0.0 and route_from_lon > 0.0 and latitude > 0.0 and longitude > 0.0:
                kakao_mode = "traffic"
                if route_mode == TransportMode.WALK.value:
                    kakao_mode = "walk"
                elif route_mode == TransportMode.CAR.value:
                    kakao_mode = "car"
                kakao_route_url = build_kakao_route_url(
                    mode=kakao_mode,
                    start_name=str(route_from_name),
                    start_lat=route_from_lat,
                    start_lon=route_from_lon,
                    end_name=str(name).strip(),
                    end_lat=latitude,
                    end_lon=longitude,
                )

            item = {
                "id": str(bakery_id) if bakery_id is not None else None,
                "bakeryId": str(bakery_id) if bakery_id is not None else None,
                "bakery_id": str(bakery_id) if bakery_id is not None else None,

                "name": str(name).strip(),
                "slug": str(slug).strip() if slug else None,

                "city": bakery.get("city"),
                "district": bakery.get("district"),
                "dong": bakery.get("dong"),

                "address": address,
                "roadAddress": road_address,
                "jibunAddress": jibun_address,

                "latitude": latitude,
                "longitude": longitude,
                "lat": latitude,
                "lon": longitude,
                "lng": longitude,
                "lot": longitude,

                "rating": round(rating, 2),
                "reviewCount": review_count,
                "popularityScore": round(popularity, 2),

                "routeOrder": self._safe_int(bakery.get("_route_order"), idx),
                "tripDayIndex": bakery.get("_trip_day_index"),
                "visitDate": bakery.get("_visit_date"),
                "arrivalTime": (
                    self._format_minutes_to_hhmm(int(arrival_time_min))
                    if arrival_time_min is not None
                    else None
                ),
                "nextDepartureTime": (
                    self._format_minutes_to_hhmm(int(depart_time_min))
                    if depart_time_min is not None
                    else None
                ),

                "waitingPrediction": wait_min,
                "waitMinutes": wait_min,
                "openWaitMinutes": open_wait_min,
                "purchaseMinutes": purchase_min,
                "stayMinutes": stay_min,

                "travelMinutesFromPrev": travel_min,
                "walkMinutesFromPrev": walk_min,
                "distanceMetersFromPrev": distance_m,
                "transferCount": transfer_count,

                "stationName": nearest_station or None,
                "stationWalkMinutes": walk_min if walk_min > 0 else None,

                "transportMode": bakery.get("_route_transport_mode"),
                "travelMode": route_mode,
                "travelSource": travel_source,
                "routeFromName": route_from_name if route_from_name else None,
                "kakaoMapUrl": (
                    build_kakao_place_url(str(name).strip(), latitude, longitude)
                    if latitude and longitude
                    else None
                ),
                "kakaoRouteUrl": kakao_route_url,

                "keywords": [str(x) for x in final_keywords[:6]],
            }

            items.append(item)

        return items

    def _build_resolved_normalized_keyword(
        self,
        ctx: ResolvedRequestContext,
        loc_filter: Optional[LocationFilter],
        dt_constraint: DateTimeConstraint,
        transport_mode: TransportMode,
        menu_keywords: List[str],
    ) -> Dict[str, Any]:
        keyword_dict = ctx.keyword_dict or {}

        start_date = getattr(dt_constraint, "start_date", None)
        end_date = getattr(dt_constraint, "end_date", None)

        region = keyword_dict.get("region")
        city = keyword_dict.get("city")
        district = keyword_dict.get("district")

        if loc_filter is not None and getattr(loc_filter, "kind", None) != "none":
            city = getattr(loc_filter, "city", None) or city
            district = getattr(loc_filter, "district", None) or district

            # loc_filter가 message 파싱 결과로 더 신뢰할 수 있으므로
            # stale keyword_dict(region=대전 등)를 방지하기 위해 region도 city 기준으로 갱신
            if city:
                region = city

        return {
            "region": region,
            "city": city,
            "district": district,
            "startDate": start_date.isoformat() if start_date else None,
            "endDate": end_date.isoformat() if end_date else None,
            "keywords": list(menu_keywords or []),
            "transport": str(getattr(transport_mode, "value", transport_mode)),
            "raw_text": keyword_dict.get("raw_text"),
        }
    # =========================================================
    # Memory helpers
    # =========================================================

    def _truncate_text(self, text: Optional[str], limit: int) -> str:
        if not text:
            return ""
        text = str(text).strip()
        if len(text) <= limit:
            return text
        return text[: max(0, limit - 3)].rstrip() + "..."

    def _normalize_text_for_memory(self, text: Optional[str]) -> str:
        if not text:
            return ""
        return " ".join(str(text).replace("\n", " ").split())

    def _build_memory_seed(
        self,
        message: str,
        final_query: str,
        normalized_keyword: Dict[str, Any],
        answer_summary: str,
        recommended_bakeries: List[Dict[str, Any]],
    ) -> str:
        keyword_parts: List[str] = []

        region = normalized_keyword.get("region")
        city = normalized_keyword.get("city")
        district = normalized_keyword.get("district")
        start_date = normalized_keyword.get("startDate")
        end_date = normalized_keyword.get("endDate")
        keywords = normalized_keyword.get("keywords") or []
        transport = normalized_keyword.get("transport")

        if region:
            keyword_parts.append(f"region={region}")
        if city:
            keyword_parts.append(f"city={city}")
        if district:
            keyword_parts.append(f"district={district}")
        if start_date:
            keyword_parts.append(f"startDate={start_date}")
        if end_date:
            keyword_parts.append(f"endDate={end_date}")
        if keywords:
            keyword_parts.append(f"keywords={','.join([str(x) for x in keywords[:5]])}")
        if transport:
            keyword_parts.append(f"transport={transport}")

        bakery_names = [
            str(x.get("name")).strip()
            for x in recommended_bakeries[:3]
            if x.get("name")
        ]

        seed_lines = [
            f"사용자 발화: {self._normalize_text_for_memory(message)}",
            f"최종 질의: {self._normalize_text_for_memory(final_query)}",
            f"정규화 조건: {' | '.join(keyword_parts) if keyword_parts else '없음'}",
            f"추천 결과: {', '.join(bakery_names) if bakery_names else '추천 결과 없음'}",
            f"응답 요약: {self._normalize_text_for_memory(answer_summary)}",
        ]
        return "\n".join(seed_lines)

    def _compress_memory_with_llm(
        self,
        prev_short_memory: Optional[str],
        memory_seed: str,
    ) -> Optional[str]:
        if self.llm_client is None or not self.llm_memory_model:
            return None

        system_prompt = (
            "당신은 대화 장기기억 요약기입니다. "
            "사용자의 취향, 지역, 날짜, 이동수단, 핵심 목적, 추천 결과만 짧게 유지하세요. "
            "중복은 제거하고 한국어 한 문단으로 작성하세요. "
            f"반드시 {self.memory_max_chars}자 이내로 작성하세요."
        )

        user_prompt = (
            f"[이전 메모리]\n{prev_short_memory or '없음'}\n\n"
            f"[이번 대화 정보]\n{memory_seed}\n\n"
            "출력 규칙:\n"
            "1. 한 문단 한국어\n"
            "2. 불필요한 수식어 제거\n"
            "3. 다음 턴 추천에 필요한 정보만 유지\n"
            "4. 글자 수 제한 엄수"
        )

        try:
            resp = self.llm_client.chat.completions.create(
                model=self.llm_memory_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=220,
            )
            content = (resp.choices[0].message.content or "").strip()
            return self._truncate_text(self._normalize_text_for_memory(content), self.memory_max_chars)
        except Exception:
            logger.warning("memory compression llm failed", exc_info=True)
            return None

    def _compress_memory_rule_based(
        self,
        prev_short_memory: Optional[str],
        memory_seed: str,
    ) -> str:
        prev_clean = self._normalize_text_for_memory(prev_short_memory)
        seed_clean = self._normalize_text_for_memory(memory_seed)

        if prev_clean and seed_clean:
            merged = f"{prev_clean} / {seed_clean}"
        else:
            merged = prev_clean or seed_clean

        merged = merged.replace("사용자 발화:", "발화:")
        merged = merged.replace("최종 질의:", "질의:")
        merged = merged.replace("정규화 조건:", "조건:")
        merged = merged.replace("추천 결과:", "결과:")
        merged = merged.replace("응답 요약:", "요약:")

        return self._truncate_text(merged, self.memory_max_chars)

    def _build_short_memory(
        self,
        message: str,
        final_query: str,
        normalized_keyword: Dict[str, Any],
        answer_summary: str,
        recommended_bakeries: List[Dict[str, Any]],
        prev_short_memory: Optional[str] = None,
    ) -> str:
        memory_seed = self._build_memory_seed(
            message=message,
            final_query=final_query,
            normalized_keyword=normalized_keyword,
            answer_summary=answer_summary,
            recommended_bakeries=recommended_bakeries,
        )

        if self.memory_use_llm:
            llm_memory = self._compress_memory_with_llm(
                prev_short_memory=prev_short_memory,
                memory_seed=memory_seed,
            )
            if llm_memory:
                return llm_memory

        return self._compress_memory_rule_based(
            prev_short_memory=prev_short_memory,
            memory_seed=memory_seed,
        )

    def answer_query(
        self,
        message: str,
        keyword: Optional[Any] = None,
        short_memory: Optional[str] = None,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        ctx = self._resolve_request_context(message=message, keyword=keyword)

        logs: List[str] = list(ctx.logs)

        effective_query = ctx.effective_query
        loc_filter = ctx.loc_filter
        dt_constraint = ctx.dt_constraint
        transport_mode = ctx.transport_mode
        menu_keywords = self._resolve_effective_menu_keywords(ctx, keyword)
        search_queries = self._resolve_effective_search_queries(
            user_query=effective_query,
            loc_filter=loc_filter,
            menu_keywords=menu_keywords,
        )
        query_type = ctx.query_type
        intent_flags = dict(ctx.intent_flags or {})

        if not intent_flags:
            intent_flags = {
                "is_flagship_tour": False,
                "has_menu_focus": len(menu_keywords) > 0,
            }
        else:
            intent_flags["has_menu_focus"] = len(menu_keywords) > 0

        if not search_queries:
            search_queries = [self._compact_query_text(effective_query) or effective_query]

        logs.append(f"🧭 질의 타입: {query_type}")
        logs.append(f"🧾 최종 해석 질의: {effective_query}")
        logs.append(f"🍞 정제된 메뉴 키워드: {menu_keywords}")
        logs.append(f"🧭 의도 플래그: {intent_flags}")
        logs.append(f"🧠 이전 short_memory 존재 여부: {bool(short_memory)}")
        logs.append("🔍 벡터 검색용 생성 쿼리:")
        for query in search_queries:
            logs.append(f"   - {query}")

        logger.info(
            "\n%s",
            "\n".join(
                [
                    "=" * 60,
                    f"🔍 '{effective_query}'",
                    "=" * 60,
                    *logs,
                ]
            ),
        )

        if query_type == "off_topic":
            off_topic_answer = (
                "저는 빵집 추천 전문 챗봇이에요! 🥖\n\n"
                "빵집 추천, 방문 코스, 메뉴 정보 등 베이커리와 관련된 질문을 해주시면 "
                "최선을 다해 도와드릴게요.\n\n"
                "예시) '대전 중구에서 소금빵 맛집 추천해줘', '이번 주말 빵집 투어 코스 짜줘'"
            )
            resolved_normalized_keyword = self._build_resolved_normalized_keyword(
                ctx=ctx,
                loc_filter=loc_filter,
                dt_constraint=dt_constraint,
                transport_mode=transport_mode,
                menu_keywords=menu_keywords,
            )
            new_short_memory = self._build_short_memory(
                message=message,
                final_query=effective_query,
                normalized_keyword=resolved_normalized_keyword,
                answer_summary="사용자가 빵집 무관 질문을 했다. 안내 메시지를 전달했다.",
                recommended_bakeries=[],
                prev_short_memory=short_memory,
            )
            return {
                "answer": off_topic_answer,
                "normalized_keyword": resolved_normalized_keyword,
                "final_query": effective_query,
                "answer_summary": "빵집 무관 질문 → 안내",
                "short_memory": new_short_memory,
                "search_queries": search_queries,
                "recommendedBakeries": [],
                "dailySchedules": [],
                "tripDays": 1,
            }

        if query_type == "knowledge":
            answer_text = self._answer_knowledge_query_with_llm(effective_query)
            answer_summary = (
                "사용자는 빵/디저트 지식 설명을 요청했다. "
                f"질문은 '{effective_query}'이며, 이번 답변에서는 해당 주제를 설명했다."
            )
            resolved_normalized_keyword = self._build_resolved_normalized_keyword(
                ctx=ctx,
                loc_filter=loc_filter,
                dt_constraint=dt_constraint,
                transport_mode=transport_mode,
                menu_keywords=menu_keywords,
            )
            recommended_bakeries: List[Dict[str, Any]] = []

            new_short_memory = self._build_short_memory(
                message=message,
                final_query=effective_query,
                normalized_keyword=resolved_normalized_keyword,
                answer_summary=answer_summary,
                recommended_bakeries=recommended_bakeries,
                prev_short_memory=short_memory,
            )

            return {
                "answer": answer_text,
                "normalized_keyword": resolved_normalized_keyword,
                "final_query": effective_query,
                "answer_summary": answer_summary,
                "short_memory": new_short_memory,
                "search_queries": search_queries,
                "recommendedBakeries": recommended_bakeries,
                "dailySchedules": [],
                "tripDays": 1,
            }

        self.ensure_runtime_indexes_loaded()

        trip_days_needed = get_trip_days(dt_constraint)
        per_day = 5 if trip_days_needed > 1 else 8
        min_needed = trip_days_needed * per_day

        vector_top_k = self._determine_vector_limit(loc_filter, menu_keywords)
        retrieved_candidates = self._search_candidates_vectordb(
            search_queries,
            limit_per_query=vector_top_k,
        )
        logs.append(f"📦 1차 후보 수집: {len(retrieved_candidates)}개 (top_k={vector_top_k})")

        prefiltered_candidates = self._prefilter_candidates_by_menu_keywords(
            retrieved_candidates,
            menu_keywords,
            logs,
            strict=bool(menu_keywords),
        )
        logs.append(f"🍞 메뉴 사전 필터 후 후보 수: {len(prefiltered_candidates)}개")

        available_candidates: List[Dict[str, Any]] = []
        availability_error_count = 0
        used_loc_filter = loc_filter

        for expand_step in range(3):
            expanded_filter = self._expand_loc_filter(loc_filter, step=expand_step)
            effective_loc_filter = expanded_filter or LocationFilter(kind="none")
            used_loc_filter = effective_loc_filter

            if getattr(effective_loc_filter, "kind", None) == "point":
                filtered_candidates, auto_expanded_filter, expand_logs = (
                    filter_bakeries_by_location_with_auto_expand(
                        bakeries=prefiltered_candidates,
                        loc_filter=effective_loc_filter,
                        min_results=2,
                        max_radius_km=2.4,
                        debug=True,
                    )
                )

                for line in expand_logs:
                    logs.append(line)

                if getattr(auto_expanded_filter, "radius_km", None) != getattr(effective_loc_filter, "radius_km", None):
                    logs.append(
                        f"📍 point 반경 자동 확장: "
                        f"{getattr(effective_loc_filter, 'radius_km', None)}km -> "
                        f"{getattr(auto_expanded_filter, 'radius_km', None)}km"
                    )

                effective_loc_filter = auto_expanded_filter
                used_loc_filter = auto_expanded_filter
            else:
                filtered_candidates = filter_bakeries_by_location(
                    bakeries=prefiltered_candidates,
                    loc_filter=effective_loc_filter,
                )

            filtered_candidates = self._hard_filter_to_original_city(
                filtered_candidates,
                loc_filter,
            )

            logs.append(
                f"📍 위치 필터 적용 후: {len(filtered_candidates)}개 "
                f"(kind={getattr(effective_loc_filter, 'kind', None)}, "
                f"radius_km={getattr(effective_loc_filter, 'radius_km', None)})"
            )

            if expand_step == 0:
                logs.append(f"📍 위치 필터 적용 후: {len(filtered_candidates)}개")
            else:
                label = ["", "반경 확장/구→시", "시 전체"][expand_step]
                logs.append(f"📍 위치 확장({label}) 후: {len(filtered_candidates)}개")
                logger.info("[LocationExpand] step=%d count=%d", expand_step, len(filtered_candidates))

            step_available: List[Dict[str, Any]] = []
            step_error = 0

            for bakery in filtered_candidates:
                try:
                    if is_available_in_period(
                        bakery=bakery,
                        business_hours_index=self.business_hours_index,
                        constraint=dt_constraint,
                    ):
                        step_available.append(bakery)
                except Exception:
                    step_error += 1
                    step_available.append(bakery)

            step_available = self._hard_filter_to_original_city(
                step_available,
                loc_filter,
            )

            availability_error_count += step_error

            existing_ids = {
                str(b.get("bakery_id") or b.get("id") or b.get("name") or id(b)).strip()
                for b in available_candidates
            }
            existing_names = {str(b.get("name") or "").strip() for b in available_candidates}

            for b in step_available:
                uid = str(b.get("bakery_id") or b.get("id") or b.get("name") or id(b)).strip()
                nm = str(b.get("name") or "").strip()
                if uid not in existing_ids and (not nm or nm not in existing_names):
                    existing_ids.add(uid)
                    if nm:
                        existing_names.add(nm)
                    available_candidates.append(b)

            if len(available_candidates) >= min_needed:
                if expand_step > 0:
                    logs.append(f"✅ 위치 확장으로 후보 확보: {len(available_candidates)}개")
                break

            if expand_step < 2:
                should_expand = self._should_expand_location_filter(
                    loc_filter=effective_loc_filter,
                    transport_mode=transport_mode,
                    original_query=message,
                    current_count=len(available_candidates),
                    needed_count=min_needed,
                )
                if should_expand:
                    logs.append(f"⚠️ 후보 {len(available_candidates)}개 < 필요 {min_needed}개 → 반경 확장")
                else:
                    logs.append(
                        f"🛑 위치 범위 유지: 후보 {len(available_candidates)}개 / 필요 {min_needed}개 "
                        f"(근처·도보·행정구역 요청은 city 확장 생략)"
                    )
                    break

        loc_filter = used_loc_filter

        # 영업시간 필터 후 후보가 없으면: 위치 필터 통과한 전체 후보를 fallback으로 사용
        # (예: 요청 날짜가 월요일인데 해당 지역 매장이 모두 월요일 휴무인 경우)
        if not available_candidates:
            all_location_filtered: List[Dict[str, Any]] = []
            for expand_step in range(3):
                expanded_filter = self._expand_loc_filter(loc_filter if loc_filter else used_loc_filter, step=expand_step)
                effective_fb_filter = expanded_filter or LocationFilter(kind="none")
                if getattr(effective_fb_filter, "kind", "none") == "point":
                    fb_candidates, _, _ = filter_bakeries_by_location_with_auto_expand(
                        bakeries=prefiltered_candidates,
                        loc_filter=effective_fb_filter,
                        min_results=2,
                        max_radius_km=2.4,
                        debug=False,
                    )
                else:
                    fb_candidates = filter_bakeries_by_location(
                        bakeries=prefiltered_candidates,
                        loc_filter=effective_fb_filter,
                    )
                all_location_filtered.extend(fb_candidates)
                if len(all_location_filtered) >= min_needed:
                    break
            if all_location_filtered:
                available_candidates = all_location_filtered
                logs.append(
                    f"⚠️ 영업 가능 매장 없음 — 영업시간 필터 해제 후 위치 기준 {len(available_candidates)}개 사용"
                )

        logs.append(f"🕒 영업 가능 매장: {len(available_candidates)}개")
        logger.info(
            "[AfterAvailabilityFilter] count=%d | availability_error_count=%d",
            len(available_candidates),
            availability_error_count,
        )

        user_lat, user_lon = self._resolve_route_start_point(loc_filter)
        rank_top_k = min(50, max(20, trip_days_needed * per_day + 10))

        rank_result = rank_bakeries(
            user_query=effective_query,
            candidates=available_candidates,
            menu_keywords=menu_keywords,
            loc_filter=loc_filter or LocationFilter(kind="none"),
            user_lat=user_lat,
            user_lon=user_lon,
            transport_mode=transport_mode,
            intent_flags=intent_flags,
            top_k=rank_top_k,
        )

        if isinstance(rank_result, tuple) and len(rank_result) == 2:
            ranked_list, rank_logs = rank_result
            if isinstance(rank_logs, list):
                logs.extend([str(x) for x in rank_logs])
        else:
            ranked_list = rank_result

        if not ranked_list and len(available_candidates) == 1:
            ranked_list = [(available_candidates[0], 0.0)]
            logs.append("⚠️ 랭킹 결과가 0건이라 단일 후보를 fallback으로 유지합니다.")

        if self.llm_client is not None and ranked_list:
            rerank_max = max(trip_days_needed * per_day, per_day + 4)
            ranked_list = self._rerank_with_llm(
                effective_query,
                ranked_list,
                max_items=min(rerank_max, len(ranked_list)),
            )

        if ranked_list and isinstance(ranked_list[0], tuple):
            ranked_bakeries_only = [bakery for bakery, _score in ranked_list]
        else:
            ranked_bakeries_only = [b for b in ranked_list if isinstance(b, dict)]

        ranked_bakeries_only = self._dedup_candidates(ranked_bakeries_only)
        logs.append(f"🏅 랭킹 후 후보 수 (중복제거): {len(ranked_bakeries_only)}개")
        logger.info("[AfterRank] count=%d", len(ranked_bakeries_only))

        route_planned_bakeries: List[Dict[str, Any]] = list(ranked_bakeries_only)

        if route_planned_bakeries:
            route_planned_bakeries = self._plan_route_with_subway_support(
                bakeries=route_planned_bakeries,
                transport_mode=transport_mode,
                loc_filter=loc_filter,
                logs=logs,
                trip_days=trip_days_needed,
            )
            route_planned_bakeries = self._hard_filter_to_original_city(
                route_planned_bakeries,
                loc_filter,
            )

        logs.append(f"🛣️ 경로 최적화 후 후보 수: {len(route_planned_bakeries)}개")
        logger.info("[AfterRoutePlan] count=%d", len(route_planned_bakeries))

        scheduled_bakeries = schedule_bakery_visits(
            ranked_bakeries=route_planned_bakeries,
            business_hours_index=self.business_hours_index,
            review_stats_cache=self.review_stats_cache,
            dt_constraint=dt_constraint,
            avg_purchase_minutes=self.avg_purchase_minutes,
            popularity_func=compute_popularity_score,
            now_dt=datetime.now(),
        )

        scheduled_bakeries = self._hard_filter_to_original_city(
            scheduled_bakeries,
            loc_filter,
        )

        fallback_scheduled: List[Dict[str, Any]] = []

        logs.append(f"🗓️ 방문 스케줄링 후 후보 수: {len(scheduled_bakeries)}개")
        logger.info("[AfterVisitSchedule] count=%d", len(scheduled_bakeries))

        if route_planned_bakeries and len(scheduled_bakeries) < min(len(route_planned_bakeries), min_needed):
            fallback_seed = self._dedup_candidates(list(route_planned_bakeries) + list(ranked_bakeries_only))
            fallback_scheduled = self._build_schedule_fallback_from_candidates(
                fallback_seed,
                dt_constraint,
                per_day=per_day,
                trip_days=trip_days_needed,
            )
            fallback_scheduled = self._hard_filter_to_original_city(
                fallback_scheduled,
                loc_filter,
            )

            if len(fallback_scheduled) > len(scheduled_bakeries):
                if scheduled_bakeries:
                    logs.append(
                        f"⚠️ 스케줄러 결과가 부족하여 fallback 일정으로 보강합니다: "
                        f"{len(scheduled_bakeries)}개 → {len(fallback_scheduled)}개"
                    )
                else:
                    logs.append("⚠️ 스케줄링 결과가 0건이라 route/rank 기반 fallback 일정으로 대체합니다.")
                logger.warning(
                    "[ScheduleFallback] route_count=%d schedule_count=%d fallback_count=%d query=%s",
                    len(route_planned_bakeries),
                    len(scheduled_bakeries),
                    len(fallback_scheduled),
                    effective_query,
                )
                scheduled_bakeries = fallback_scheduled

        if scheduled_bakeries:
            ranked_bakeries_only = scheduled_bakeries
        elif route_planned_bakeries:
            ranked_bakeries_only = route_planned_bakeries
        else:
            ranked_bakeries_only = scheduled_bakeries

        ranked_bakeries_only = self._hard_filter_to_original_city(
            ranked_bakeries_only,
            loc_filter,
        )

        answer_body = self.render_answer(
            user_query=effective_query,
            ranked_bakeries=ranked_bakeries_only,
            loc_filter=loc_filter or LocationFilter(kind="none"),
            dt_constraint=dt_constraint,
            transport_mode=transport_mode,
            intent_flags=intent_flags,
            menu_keywords=menu_keywords,
            debug_logs=logs,
        )

        answer_summary = self._build_answer_summary(
            ranked_bakeries=ranked_bakeries_only,
            loc_filter=loc_filter,
            dt_constraint=dt_constraint,
            transport_mode=transport_mode,
            menu_keywords=menu_keywords,
            final_query=effective_query,
        )

        resolved_normalized_keyword = self._build_resolved_normalized_keyword(
            ctx=ctx,
            loc_filter=loc_filter,
            dt_constraint=dt_constraint,
            transport_mode=transport_mode,
            menu_keywords=menu_keywords,
        )

        recommended_bakeries = self._build_recommended_bakeries(ranked_bakeries_only)
        daily_schedules = self._build_daily_schedules(recommended_bakeries)

        new_short_memory = self._build_short_memory(
            message=message,
            final_query=effective_query,
            normalized_keyword=resolved_normalized_keyword,
            answer_summary=answer_summary,
            recommended_bakeries=recommended_bakeries,
            prev_short_memory=short_memory,
        )

        return {
            "answer": answer_body,
            "normalized_keyword": resolved_normalized_keyword,
            "final_query": effective_query,
            "answer_summary": answer_summary,
            "short_memory": new_short_memory,
            "search_queries": search_queries,
            "recommendedBakeries": recommended_bakeries,
            "dailySchedules": daily_schedules,
            "tripDays": len(daily_schedules) if daily_schedules else 1,
        }
    
    def _format_route_header(self, transport_mode: TransportMode) -> str:
        if transport_mode == TransportMode.SUBWAY:
            return "지하철 기준으로 동선을 한 방향에 가깝게 정리했습니다."
        if transport_mode == TransportMode.BUS:
            return "버스 기준 이동을 우선 고려해 동선을 정리했습니다."
        if transport_mode == TransportMode.TRANSIT_MIXED:
            return "대중교통 기준으로 환승과 이동 시간을 고려해 동선을 정리했습니다."
        if transport_mode == TransportMode.WALK:
            return "도보 기준으로 가까운 순서대로 동선을 정리했습니다."
        if transport_mode == TransportMode.CAR:
            return "자차 기준으로 이동 효율이 좋은 순서로 동선을 정리했습니다."
        return "이동 효율을 기준으로 동선을 정리했습니다."

    def _format_subway_path_text(self, subway_path: List[str]) -> str:
        if not subway_path:
            return ""

        cleaned = [str(x).strip() for x in subway_path if str(x).strip()]
        if not cleaned:
            return ""

        if len(cleaned) == 1:
            return f"{cleaned[0]} 역 인근"

        return " → ".join(cleaned)

    def _format_single_route_line(
        self,
        bakery: Dict[str, Any],
        idx: int,
        transport_mode: TransportMode,
    ) -> str:
        name = (
            bakery.get("name")
            or bakery.get("bakery_name")
            or bakery.get("slug_en")
            or f"빵집 {idx}"
        )

        travel_min = round(self._safe_float(bakery.get("_route_travel_min"), 0.0), 1)
        walk_min = round(self._safe_float(bakery.get("_route_walk_min"), 0.0), 1)
        transfer_count = self._safe_int(bakery.get("_route_transfer_count"), 0)
        subway_path = bakery.get("_route_subway_path") or []

        score = self._safe_float(bakery.get("final_score"), 0.0)
        rating = self._safe_float(
            bakery.get("rating", bakery.get("avg_rating", bakery.get("score"))),
            0.0,
        )
        review_count = self._safe_int(bakery.get("review_count"), 0)

        line = f"{idx}. {name}"

        detail_parts: List[str] = []

        if idx == 1:
            if travel_min > 0:
                detail_parts.append(f"출발지에서 약 {travel_min:.0f}분")
        else:
            if travel_min > 0:
                detail_parts.append(f"이전 매장에서 약 {travel_min:.0f}분")

        if transport_mode in {TransportMode.SUBWAY, TransportMode.TRANSIT_MIXED, TransportMode.BUS}:
            path_text = self._format_subway_path_text(subway_path)
            if path_text:
                detail_parts.append(f"경로: {path_text}")
            if transfer_count > 0:
                detail_parts.append(f"환승 {transfer_count}회")
            if walk_min > 0:
                detail_parts.append(f"하차 후 도보 {walk_min:.0f}분")
        else:
            if walk_min > 0:
                detail_parts.append(f"도착 후 도보 {walk_min:.0f}분")

        quality_parts: List[str] = []
        if rating > 0:
            quality_parts.append(f"평점 {rating:.1f}")
        if review_count > 0:
            quality_parts.append(f"리뷰 {review_count}개")
        if score > 0:
            quality_parts.append(f"추천점수 {score:.2f}")

        if detail_parts:
            line += " — " + ", ".join(detail_parts)

        if quality_parts:
            line += f" ({', '.join(quality_parts)})"

        return line

    def _summarize_total_route(
        self,
        ranked_bakeries: List[Dict[str, Any]],
        transport_mode: TransportMode,
    ) -> str:
        total_travel = 0.0
        total_walk = 0.0
        total_transfer = 0

        for bakery in ranked_bakeries:
            total_travel += self._safe_float(bakery.get("_route_travel_min"), 0.0)
            total_walk += self._safe_float(bakery.get("_route_walk_min"), 0.0)
            total_transfer += self._safe_int(bakery.get("_route_transfer_count"), 0)

        parts = [f"총 {len(ranked_bakeries)}곳 기준"]

        if total_travel > 0:
            parts.append(f"예상 이동 {round(total_travel):.0f}분")

        if transport_mode in {TransportMode.SUBWAY, TransportMode.TRANSIT_MIXED, TransportMode.BUS}:
            if total_transfer > 0:
                parts.append(f"총 환승 {total_transfer}회")
            if total_walk > 0:
                parts.append(f"역/정류장 하차 후 도보 {round(total_walk):.0f}분")
        elif transport_mode == TransportMode.WALK:
            if total_travel > 0:
                parts.append("도보 이동 중심")
        elif transport_mode == TransportMode.CAR:
            if total_travel > 0:
                parts.append("차량 이동 중심")

        return " / ".join(parts)

    # =========================================================
    # Rendering
    # =========================================================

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
            lines.append("- 이동 수단이나 방문 지역, 시간 조건을 조금 완화해서 다시 문의해 주세요.")
            return "\n".join(lines)

        _start_minutes, start_label = self._infer_start_minutes(dt_constraint)
        trip_days = get_trip_days(dt_constraint)

        total_travel_min = 0.0
        total_wait_min = 0.0

        for bakery in ranked_bakeries:
            total_travel_min += self._safe_float(bakery.get("_route_travel_min"), 0.0)
            total_wait_min += self._safe_float(bakery.get("_expected_wait_min"), 0.0)

        lines.append("⏱️ 예상 소요 시간 요약 (이동 + 줄 서기)")
        lines.append(f"- 매장 간 이동 시간 합계(대략): 약 {int(round(total_travel_min))}분")
        lines.append(f"- 줄 서는 시간(오픈 대기 포함, 대략): 약 {int(round(total_wait_min))}분")
        lines.append("- 실제 소요 시간은 요일, 시간대, 실시간 대기 상황과 교통 상황에 따라 달라질 수 있습니다.")

        lines.append("추천 빵집 방문 루트를 정리해드릴게요.")
        lines.append(self._format_route_header(transport_mode))

        context_parts: List[str] = []

        if getattr(loc_filter, "city", None):
            if getattr(loc_filter, "district", None):
                context_parts.append(f"{loc_filter.city} {loc_filter.district} 기준")
            else:
                context_parts.append(f"{loc_filter.city} 기준")
        elif getattr(loc_filter, "district", None):
            context_parts.append(f"{loc_filter.district} 기준")

        if start_label:
            context_parts.append(f"출발 시각 {start_label}")

        if menu_keywords:
            context_parts.append(f"선호 키워드: {', '.join(menu_keywords[:4])}")

        if trip_days == 1:
            context_parts.append("당일 일정")
        elif trip_days == 2:
            context_parts.append("1박 2일 일정")
        elif trip_days >= 3:
            context_parts.append("2박 3일 일정")

        if context_parts:
            lines.append(" / ".join(context_parts))

        route_summary = self._summarize_total_route(ranked_bakeries, transport_mode)
        if route_summary:
            lines.append(route_summary)

        lines.append("")
        lines.append("[방문 순서 추천]")

        current_day_index = None

        for idx, bakery in enumerate(ranked_bakeries, start=1):
            bakery_day_index = bakery.get("_trip_day_index")
            visit_date = bakery.get("_visit_date")

            if bakery_day_index != current_day_index:
                current_day_index = bakery_day_index
                if bakery_day_index is not None and trip_days > 1:
                    lines.append("")
                    lines.append(f"[{bakery_day_index}일차 추천 루트]")
                    if visit_date:
                        lines.append(f"- 방문 날짜: {visit_date}")

                    # ── 일차별 코스 요약 설명 ─────────────────────────────
                    day_bakeries = [
                        b for b in ranked_bakeries
                        if (b.get("_trip_day_index") or 1) == bakery_day_index
                    ]
                    day_count = len(day_bakeries)
                    day_travel = sum(
                        self._safe_float(b.get("_route_travel_min"), 0.0)
                        for b in day_bakeries
                    )
                    day_stay = sum(
                        self._safe_float(b.get("_stay_min"), 18.0)
                        for b in day_bakeries
                    )
                    day_districts = list(dict.fromkeys(
                        b.get("_district") or b.get("district") or ""
                        for b in day_bakeries
                        if b.get("_district") or b.get("district")
                    ))[:2]

                    # 상위 키워드 수집 (일차 내 빵집들의 키워드 합산)
                    kw_counter: Dict[str, int] = {}
                    for b in day_bakeries:
                        for kw in (b.get("final_keywords") or b.get("keywords") or [])[:3]:
                            kw = str(kw).strip()
                            if kw:
                                kw_counter[kw] = kw_counter.get(kw, 0) + 1
                    top_kws = sorted(kw_counter, key=lambda k: -kw_counter[k])[:3]

                    summary_parts = [f"총 {day_count}곳"]
                    if day_travel > 0:
                        summary_parts.append(f"예상 이동 {int(round(day_travel))}분")
                    if day_stay > 0:
                        summary_parts.append(f"체류 {int(round(day_stay))}분")
                    if day_districts:
                        summary_parts.append(" · ".join(day_districts) + " 중심")

                    lines.append(f"📍 {' / '.join(summary_parts)}")
                    if top_kws:
                        lines.append(f"🏷 주요 키워드: {', '.join(top_kws)}")

            name = (
                bakery.get("name")
                or bakery.get("bakery_name")
                or bakery.get("slug_en")
                or f"빵집 {idx}"
            )
            bakery_id = (
                bakery.get("bakery_id")
                or bakery.get("id")
                or bakery.get("_doc_id")
            )
            lines.append(self._format_single_route_line(bakery, idx, transport_mode))
            lines.append("==================================================")
            lines.append(f"🥖 추천 {idx}: {name}")

            rating = self._safe_float(bakery.get("rating"), 0.0)
            review_count = self._safe_int(bakery.get("review_count"), 0)
            popularity = compute_popularity_score(bakery, self.review_stats_cache)

            if bakery_id is not None:
                lines.append(f"🆔 bakery_id: {bakery_id}")
            lines.append(f"⭐ 통합 평점: {rating:.2f} / 5.00")
            lines.append(f"🧾 리뷰 규모: {review_count}개")
            lines.append(f"🔥 인기도 점수: {popularity:.2f} / 10.00")

            address = bakery.get("road_address") or bakery.get("address") or ""
            if address:
                lines.append(f"📡 도로명 주소: {address}")

            lat, lon = self._extract_bakery_lat_lon(bakery)
            if lat and lon:
                lines.append(f"📍 좌표: lat={lat}, lon={lon}")
                place_url = build_kakao_place_url(name, lat, lon)
                lines.append(f"🔗 카카오맵 링크: {place_url}")

            travel_min = self._safe_float(bakery.get("_route_travel_min"), 0.0)
            if idx > 1 and travel_min > 0:
                lines.append(f"➡ 이전 매장에서 이동: 약 {int(round(travel_min))}분")

            base_wait = self._safe_float(bakery.get("_expected_wait_min"), 0.0)
            if base_wait > 0:
                lines.append(f"⏱ 평균 예상 대기시간: 약 {int(round(base_wait))}분")

            arrival = bakery.get("_arrival_time_min")
            depart = bakery.get("_depart_time_min")
            wait_open = bakery.get("_wait_open_min", 0)
            stay = bakery.get("_stay_min", 0)

            lines.append("")
            lines.append("⏰ 방문 시간 계획(예상):")

            if arrival is not None:
                lines.append(f"   - 예상 도착 시각: {self._format_minutes_to_hhmm(int(arrival))}")

            if wait_open > 0:
                lines.append(f"   - 오픈까지 대기: 약 {int(wait_open)}분")

            if base_wait > 0:
                lines.append(f"   - 줄 서는 시간: 약 {int(base_wait)}분")

            lines.append(f"   - 매장 체류 시간: 약 {int(stay)}분")

            if depart is not None:
                lines.append(f"   → 다음 이동 시작 시각: {self._format_minutes_to_hhmm(int(depart))}")

            lines.append("")

            address = (
                bakery.get("address")
                or bakery.get("road_address")
                or bakery.get("jibun_address")
                or ""
            )
            if address:
                lines.append(f"   - 주소: {address}")

            nearest_station = (
                bakery.get("_nearest_station_name")
                or bakery.get("nearest_subway_station_name")
                or ""
            )
            if transport_mode in {TransportMode.SUBWAY, TransportMode.TRANSIT_MIXED, TransportMode.BUS} and nearest_station:
                lines.append(f"   - 인근 역: {nearest_station}")

            opening = bakery.get("business_hours_text") or bakery.get("opening_hours") or ""
            if opening:
                lines.append(f"   - 영업 정보: {opening}")

            top_keywords = bakery.get("final_keywords") or bakery.get("keywords") or []
            if isinstance(top_keywords, list) and top_keywords:
                lines.append(f"   - 키워드: {', '.join(map(str, top_keywords[:4]))}")

        if transport_mode in {TransportMode.SUBWAY, TransportMode.TRANSIT_MIXED, TransportMode.BUS}:
            lines.append("")
            lines.append("[이동 해설]")

            first_with_path = None
            for bakery in ranked_bakeries:
                if bakery.get("_route_subway_path"):
                    first_with_path = bakery
                    break

            if first_with_path:
                first_path = self._format_subway_path_text(first_with_path.get("_route_subway_path") or [])
                first_transfer = self._safe_int(first_with_path.get("_route_transfer_count"), 0)
                first_walk = round(self._safe_float(first_with_path.get("_route_walk_min"), 0.0), 1)

                explain_parts: List[str] = []
                if first_path:
                    explain_parts.append(f"초반 구간은 {first_path} 축으로 이동")
                if first_transfer > 0:
                    explain_parts.append(f"환승은 약 {first_transfer}회")
                if first_walk > 0:
                    explain_parts.append(f"역 하차 후 도보는 약 {first_walk:.0f}분 수준")

                if explain_parts:
                    lines.append("- " + ", ".join(explain_parts) + "입니다.")

            lines.append("- 왕복 동선보다 한 방향 흐름에 가깝게 정렬해 불필요한 되돌아감을 줄였습니다.")

        # ── 일정 부족 안내 ─────────────────────────────────────────────────────
        actual_days = len({
            b.get("_trip_day_index") or 1
            for b in ranked_bakeries
        })
        if trip_days > 1 and actual_days < trip_days:
            lines.append("")
            missing_days = trip_days - actual_days
            # 없는 일차 번호 목록 (예: 3일 요청 중 1·2일차만 있으면 → "3일차")
            missing_day_nums = list(range(actual_days + 1, trip_days + 1))
            missing_label = ", ".join(f"{d}일차" for d in missing_day_nums)

            if actual_days == 0:
                lines.append(
                    "😢 아쉽게도 현재 조건에 맞는 빵집을 충분히 찾지 못했습니다. "
                    "지역이나 키워드 조건을 조금 완화해 주시면 더 많은 코스를 구성할 수 있습니다."
                )
            else:
                lines.append(
                    f"😊 {actual_days}일치 코스를 구성했습니다. "
                    f"아쉽게도 해당 지역의 빵집이 부족해 {missing_label} 일정은 포함되지 않았습니다."
                )
                lines.append(
                    "   → 인근 지역까지 범위를 넓히거나 다른 키워드로 검색하시면 "
                    "더 많은 일정을 구성할 수 있습니다. 😊"
                )

        lines.append("")
        lines.append("원하시면 이 루트를 기준으로 오전형, 오후형, 오픈런형 코스로 더 세분화할 수 있습니다.")

        return "\n".join(lines)

    @staticmethod
    def _safe_get_rating(bakery: Dict[str, Any]) -> float:
        try:
            return float(_safe_rating(bakery))
        except Exception:
            return 0.0
        
    def _expand_loc_filter(
        self,
        loc_filter: Optional[LocationFilter],
        step: int = 0,
    ) -> Optional[LocationFilter]:
        """
        후보 부족 시 검색 반경을 단계적으로 확장한다.
        단, 원본 city가 있으면 절대 다른 시로 확장하지 않는다.
        - district -> 같은 city 전체
        - dong -> 같은 district / 같은 city
        - point -> 같은 city 내부 반경 확장
        """
        if loc_filter is None:
            return None

        kind = str(getattr(loc_filter, "kind", "none") or "none").lower()
        city = getattr(loc_filter, "city", None)
        district = getattr(loc_filter, "district", None)

        if step == 0:
            return loc_filter

        if step == 1:
            if kind == "district":
                return LocationFilter(
                    kind="city",
                    city=city,
                    district=None,
                    name=city,
                )

            if kind == "dong":
                return LocationFilter(
                    kind="district",
                    city=city,
                    district=district,
                    name=district,
                )

            if kind == "point":
                radius = float(getattr(loc_filter, "radius_km", None) or 1.5)
                return LocationFilter(
                    kind="point",
                    city=city,
                    district=district,
                    name=getattr(loc_filter, "name", None),
                    lat=getattr(loc_filter, "lat", None),
                    lon=getattr(loc_filter, "lon", None),
                    radius_km=radius * 2.0,
                )

        if step >= 2:
            # city가 있으면 같은 city 내부 유지
            if city:
                return LocationFilter(
                    kind="city",
                    city=city,
                    district=None,
                    name=city,
                )
            return loc_filter

        return loc_filter


    def _hard_filter_to_original_city(
        self,
        candidates: List[Dict[str, Any]],
        original_loc_filter: Optional[LocationFilter],
    ) -> List[Dict[str, Any]]:
        """
        원본 요청에 city가 명시되어 있으면, 어떤 확장/후처리 이후에도
        최종 후보는 반드시 같은 city 안에만 남긴다.
        """
        if not candidates or original_loc_filter is None:
            return candidates

        original_city = str(getattr(original_loc_filter, "city", "") or "").strip()
        if not original_city:
            return candidates

        filtered: List[Dict[str, Any]] = []
        for bakery in candidates:
            bakery_city = str(
                bakery.get("city")
                or bakery.get("region")
                or bakery.get("_city")
                or ""
            ).strip()

            address_blob = " ".join(
                [
                    str(bakery.get("address") or "").strip(),
                    str(bakery.get("road_address") or "").strip(),
                    str(bakery.get("jibun_address") or "").strip(),
                    str(bakery.get("roadAddress") or "").strip(),
                    str(bakery.get("jibunAddress") or "").strip(),
                ]
            ).strip()

            city_ok = False
            if bakery_city:
                city_ok = bakery_city == original_city
            elif original_city and original_city in address_blob:
                city_ok = True

            if city_ok:
                filtered.append(bakery)

        return filtered


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    rag = BakeryExpertRAG()
    result = rag.answer_query(
        message="오늘 한밭대 근처 소금빵 추천해줘",
        keyword={
            "region": "대전",
            "district": "유성구",
            "startDate": "2026-03-26",
            "endDate": "2026-03-26",
            "keywords": ["소금빵"],
            "transport": "대중교통",
        },
    )
    print(result["answer"])