import json
import logging
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from pgvector_config import PGVectorConfig
from pgvector_store import PGVectorStore

from subway_route_planner import optimize_transit_bakery_route, RouteStep

from request_parser import resolve_request_context, ResolvedRequestContext
from location_module import (
    annotate_admin_areas,
    build_kakao_place_url,
    filter_bakeries_by_location,
)
from schemas import DateTimeConstraint, LocationFilter, TransportMode
from time_module import build_business_hours_index, is_available_in_period, get_trip_days
from ranking_module import (
    KNOWN_FLAGSHIP_NAMES,
    build_review_stats_cache,
    compute_popularity_score,
    rank_bakeries,
)
from ranking_utils import _safe_rating
from route_planner_module import (
    DEFAULT_ROUTE_POLICY,
    plan_bakery_route,
    resolve_subway_json_path,
)
from visit_scheduler_module import schedule_bakery_visits

logger = logging.getLogger("evenoven.ai.bakery_rag_chatbot")

DEFAULT_BASE_KEYWORDS_PATH = (
    r"C:\Users\SSAFY\Desktop\특화pjt\evenoven\keyword_model_server\artifacts\keywords\base_keywords.json"
)

GENERIC_NON_MENU_TOKENS = {
    "추천",
    "추천해줘",
    "추천해주세요",
    "추천해 주세요",
    "알려줘",
    "알려주세요",
    "찾아줘",
    "찾아주세요",
    "가고싶어",
    "가고 싶어",
    "맛집",
    "빵집",
    "베이커리",
    "카페",
    "디저트",
    "루트",
    "코스",
    "일정",
    "오픈런",
    "좋은곳",
    "좋은 곳",
    "유명한곳",
    "유명한 곳",
    "방문",
    "추천좀",
    "추천 좀",
    "가볼만한곳",
    "가볼 만한 곳",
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
        self.menu_keywords_set = set(self.base_keywords.get("menu", []))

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

    def _build_location_hint_phrases(
        self,
        loc_filter: Optional[LocationFilter],
    ) -> List[str]:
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

        if kind == "dong" and name:
            if city and district:
                phrases.append(f"{city} {district} {name}")
                phrases.append(f"{district} {name}")
            elif city:
                phrases.append(f"{city} {name}")
            phrases.append(name)

        seen = set()
        result = []
        for item in phrases:
            s = self._compact_query_text(item)
            if s and s not in seen:
                seen.add(s)
                result.append(s)
        return result

    def _resolve_effective_search_queries(
        self,
        ctx: ResolvedRequestContext,
        effective_query: str,
        menu_keywords: List[str],
        keyword: Optional[Any],
    ) -> List[str]:
        keyword_dict = self._extract_keyword_dict(keyword)
        loc_filter = ctx.loc_filter
        location_hints = self._build_location_hint_phrases(loc_filter)

        menu_text = " ".join([str(x).strip() for x in (menu_keywords or []) if str(x).strip()])
        search_queries: List[str] = []

        if location_hints and menu_text:
            for hint in location_hints:
                search_queries.append(f"{hint} {menu_text} 빵집")
                search_queries.append(f"{hint} {menu_text} 베이커리")
                search_queries.append(f"{hint} {menu_text} 맛집")

        if location_hints and not menu_text:
            for hint in location_hints:
                search_queries.append(f"{hint} 빵집")
                search_queries.append(f"{hint} 베이커리")

        raw_queries = list(ctx.search_queries or [])
        for q in raw_queries:
            cq = self._compact_query_text(q)
            if cq:
                search_queries.append(cq)

        # keyword 기반 보강
        region = str(keyword_dict.get("region") or keyword_dict.get("city") or "").strip()
        district = str(keyword_dict.get("district") or "").strip()
        if menu_text and (region or district):
            loc = " ".join([x for x in [region, district] if x]).strip()
            if loc:
                search_queries.append(f"{loc} {menu_text} 빵집")
                search_queries.append(f"{loc} {menu_text} 베이커리")

        cq = self._compact_query_text(effective_query)
        if cq:
            search_queries.append(cq)

        if menu_text:
            search_queries.append(f"{menu_text} 빵집")
            search_queries.append(f"{menu_text} 베이커리")

        seen = set()
        deduped: List[str] = []
        for q in search_queries:
            q = self._compact_query_text(q)
            if not q:
                continue
            if q in seen:
                continue
            seen.add(q)
            deduped.append(q)

        return deduped[:8]

    def _determine_vector_limit(
        self,
        loc_filter: Optional[LocationFilter],
        menu_keywords: List[str],
    ) -> int:
        kind = str(getattr(loc_filter, "kind", "") or "").lower()
        if kind == "dong":
            return 80
        if kind == "district":
            return 60
        if kind == "city":
            return 40
        if menu_keywords:
            return 30
        return 20

    def _coarse_location_match(
        self,
        bakery: Dict[str, Any],
        loc_filter: Optional[LocationFilter],
    ) -> bool:
        if loc_filter is None:
            return True

        kind = str(getattr(loc_filter, "kind", "") or "").lower()
        if not kind or kind == "none":
            return True

        city = str(bakery.get("city") or bakery.get("_city") or "").strip()
        district = str(bakery.get("district") or bakery.get("_district") or "").strip()
        name = str(getattr(loc_filter, "name", "") or "").strip()
        target_city = str(getattr(loc_filter, "city", "") or "").strip()
        target_district = str(getattr(loc_filter, "district", "") or "").strip()

        addr_blob = " ".join(
            str(x or "").strip()
            for x in [
                bakery.get("address"),
                bakery.get("road_address"),
                bakery.get("jibun_address"),
                bakery.get("roadAddress"),
                bakery.get("jibunAddress"),
            ]
            if str(x or "").strip()
        )

        haystack = " ".join([city, district, addr_blob]).strip()

        if kind == "city":
            return bool(target_city and target_city in haystack)

        if kind == "district":
            if target_city and target_city not in haystack:
                return False
            return bool(target_district and target_district in haystack)

        if kind == "dong":
            if target_city and target_city not in haystack:
                return False
            if target_district and target_district not in haystack:
                return False
            return bool(name and name in haystack)

        return True

    def _fallback_filter_candidates_by_location(
        self,
        bakeries: List[Dict[str, Any]],
        loc_filter: Optional[LocationFilter],
    ) -> List[Dict[str, Any]]:
        if not bakeries:
            return []

        relaxed = [b for b in bakeries if self._coarse_location_match(b, loc_filter)]
        if relaxed:
            return relaxed

        # location 일치 후보가 전혀 없으면, 너무 공격적으로 0건 만들지 않도록
        # 원래 검색 결과 상위 일부를 fallback으로 사용
        return list(bakeries[:20])

    def _normalize_rank_result(
        self,
        rank_result: Any,
        logs: List[str],
    ) -> List[Dict[str, Any]]:
        if rank_result is None:
            return []

        if isinstance(rank_result, tuple) and len(rank_result) == 2:
            ranked_bakeries, rank_logs = rank_result
            if isinstance(rank_logs, list):
                logs.extend([str(x) for x in rank_logs])
            if isinstance(ranked_bakeries, list):
                return [b for b in ranked_bakeries if isinstance(b, dict)]
            return []

        if isinstance(rank_result, list):
            if not rank_result:
                return []

            first = rank_result[0]
            if isinstance(first, tuple):
                return [item[0] for item in rank_result if isinstance(item, tuple) and item and isinstance(item[0], dict)]
            if isinstance(first, dict):
                return [item for item in rank_result if isinstance(item, dict)]

        return []

    def _rank_candidates(
        self,
        effective_query: str,
        available_candidates: List[Dict[str, Any]],
        menu_keywords: List[str],
        loc_filter: Optional[LocationFilter],
        transport_mode: TransportMode,
        intent_flags: Dict[str, Any],
        logs: List[str],
    ) -> List[Dict[str, Any]]:
        user_lat, user_lon = self._resolve_route_start_point(loc_filter)

        try:
            rank_result = rank_bakeries(
                user_query=effective_query,
                candidates=available_candidates,
                menu_keywords=menu_keywords,
                loc_filter=loc_filter or LocationFilter(kind="none"),
                user_lat=user_lat,
                user_lon=user_lon,
                transport_mode=transport_mode,
                intent_flags=intent_flags,
                top_k=20,
            )
            ranked = self._normalize_rank_result(rank_result, logs)
            if ranked:
                return ranked
        except TypeError:
            pass
        except Exception:
            logger.exception("rank_bakeries new signature failed")

        try:
            rank_result = rank_bakeries(
                candidates=available_candidates,
                menu_keywords=menu_keywords,
                intent_flags=intent_flags,
                review_stats_cache=self.review_stats_cache,
                known_flagship_names=KNOWN_FLAGSHIP_NAMES,
                top_k=20,
            )
            ranked = self._normalize_rank_result(rank_result, logs)
            if ranked:
                return ranked
        except Exception:
            logger.exception("rank_bakeries legacy signature failed")

        logs.append("⚠️ 랭킹 결과 해석 실패 → 후보 원순서를 fallback으로 사용합니다.")
        return list(available_candidates[:20])

    def _ensure_recommended_bakeries(
        self,
        ranked_bakeries: List[Dict[str, Any]],
        recommended_bakeries: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        if recommended_bakeries:
            return recommended_bakeries
        if not ranked_bakeries:
            return []

        fallback: List[Dict[str, Any]] = []
        for idx, bakery in enumerate(ranked_bakeries, start=1):
            bakery_id = bakery.get("bakery_id") or bakery.get("id") or bakery.get("_doc_id")
            name = bakery.get("name") or bakery.get("bakery_name") or bakery.get("slug_en") or f"빵집 {idx}"
            lat = self._safe_float(bakery.get("latitude", bakery.get("lat", bakery.get("y"))), 0.0)
            lon = self._safe_float(bakery.get("longitude", bakery.get("lng", bakery.get("lon", bakery.get("x")))), 0.0)

            fallback.append({
                "id": str(bakery_id) if bakery_id is not None else None,
                "bakeryId": str(bakery_id) if bakery_id is not None else None,
                "bakery_id": str(bakery_id) if bakery_id is not None else None,
                "name": str(name).strip(),
                "address": bakery.get("address") or bakery.get("road_address") or bakery.get("jibun_address") or "",
                "latitude": lat,
                "longitude": lon,
                "lat": lat,
                "lon": lon,
                "lng": lon,
                "rating": round(self._safe_float(bakery.get("rating", self._safe_get_rating(bakery)), 0.0), 2),
                "reviewCount": self._safe_int(bakery.get("review_count", bakery.get("reviewCount")), 0),
                "keywords": bakery.get("final_keywords") or bakery.get("keywords") or [],
            })
        return fallback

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
        text = re.sub(r"\s+", " ", text)
        return text

    def _sanitize_menu_keywords(
        self,
        raw_keywords: Optional[List[Any]],
    ) -> List[str]:
        if not raw_keywords:
            return []

        cleaned: List[str] = []
        seen = set()

        for raw in raw_keywords:
            kw = self._normalize_menu_keyword_text(raw)
            if not kw:
                continue

            compact = kw.replace(" ", "")
            if not compact:
                continue

            if kw in GENERIC_NON_MENU_TOKENS or compact in {x.replace(" ", "") for x in GENERIC_NON_MENU_TOKENS}:
                continue

            if kw not in self.menu_keywords_set:
                continue

            if kw in seen:
                continue

            seen.add(kw)
            cleaned.append(kw)

        return cleaned

    def _resolve_effective_menu_keywords(
        self,
        ctx: ResolvedRequestContext,
        keyword: Optional[Any],
    ) -> List[str]:
        """
        우선순위
        1) ctx.menu_keywords 를 정제해서 사용
        2) 없으면 keyword.keywords fallback
        3) 여전히 없으면 빈 배열
        """
        from_ctx = self._sanitize_menu_keywords(list(ctx.menu_keywords or []))
        if from_ctx:
            return from_ctx

        keyword_dict = self._extract_keyword_dict(keyword)
        keyword_list = keyword_dict.get("keywords") or []
        if isinstance(keyword_list, list):
            from_keyword = self._sanitize_menu_keywords(keyword_list)
            if from_keyword:
                return from_keyword

        return []

    def _resolve_effective_search_queries(
        self,
        ctx: ResolvedRequestContext,
        effective_query: str,
        menu_keywords: List[str],
        keyword: Optional[Any],
    ) -> List[str]:
        keyword_dict = self._extract_keyword_dict(keyword)
        loc_filter = ctx.loc_filter
        location_hints = self._build_location_hint_phrases(loc_filter)

        menu_text = " ".join([str(x).strip() for x in (menu_keywords or []) if str(x).strip()])
        search_queries: List[str] = []

        if location_hints and menu_text:
            for hint in location_hints:
                search_queries.append(f"{hint} {menu_text} 빵집")
                search_queries.append(f"{hint} {menu_text} 베이커리")
                search_queries.append(f"{hint} {menu_text} 맛집")

        if location_hints and not menu_text:
            for hint in location_hints:
                search_queries.append(f"{hint} 빵집")
                search_queries.append(f"{hint} 베이커리")

        for q in list(ctx.search_queries or []):
            cq = self._compact_query_text(q)
            if cq:
                search_queries.append(cq)

        region = str(keyword_dict.get("region") or keyword_dict.get("city") or "").strip()
        district = str(keyword_dict.get("district") or "").strip()
        if menu_text and (region or district):
            loc = " ".join([x for x in [region, district] if x]).strip()
            if loc:
                search_queries.append(f"{loc} {menu_text} 빵집")
                search_queries.append(f"{loc} {menu_text} 베이커리")

        cq = self._compact_query_text(effective_query)
        if cq:
            search_queries.append(cq)

        if menu_text:
            search_queries.append(f"{menu_text} 빵집")
            search_queries.append(f"{menu_text} 베이커리")

        seen = set()
        deduped: List[str] = []
        for q in search_queries:
            q = self._compact_query_text(q)
            if not q:
                continue
            if q in seen:
                continue
            seen.add(q)
            deduped.append(q)

        return deduped[:8]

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
        default = {
            "menu": [],
            "taste": [],
            "texture": [],
            "topping": [],
            "store": [],
        }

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
            for key in ["menu", "taste", "texture", "topping", "store"]:
                value = data.get(key) or []
                if isinstance(value, list):
                    result[key] = [str(x).strip() for x in value if str(x).strip()]
                else:
                    result[key] = []

            return result
        except Exception:
            logger.exception("failed to load base keywords")
            return default

    def reload_base_keywords_from_source(self) -> int:
        self.base_keywords = self._load_base_keywords_from_file()
        self.menu_keywords_set = set(self.base_keywords.get("menu", []))
        return sum(len(v) for v in self.base_keywords.values())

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

        documents = [str(item.get("document") or "") for item in items]
        embeddings = self._embed_documents(documents)

        uploaded_count = self.vector_store.upsert_documents(items, embeddings)
        self.reload_bakeries_from_source()
        return uploaded_count

    # =========================================================
    # Query helpers
    # =========================================================

    def _infer_query_type(self, query: str) -> str:
        compact = (query or "").replace(" ", "")
        knowledge_tokens = [
            "무슨뜻",
            "뜻",
            "설명",
            "차이",
            "비교",
            "유래",
            "역사",
            "정의",
            "종류",
            "어떻게만들",
            "제법",
            "레시피",
            "왜",
            "무엇",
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

    def _search_candidates_vectordb(
        self,
        queries: List[str],
        limit_per_query: int = 12,
    ) -> List[Dict[str, Any]]:
        if not queries:
            self.ensure_runtime_indexes_loaded()
            return list(self.bakeries)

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
                self.ensure_runtime_indexes_loaded()
                return list(self.bakeries)

            for bakery in results:
                key = str(
                    bakery.get("_doc_id")
                    or bakery.get("bakery_id")
                    or bakery.get("id")
                    or bakery.get("name")
                )
                by_key[key] = bakery

        if by_key:
            return list(by_key.values())

        self.ensure_runtime_indexes_loaded()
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
            bakery["_route_travel_min"] = round(step.travel_from_prev_min, 1)
            bakery["_route_walk_min"] = round(step.walk_to_bakery_min, 1)
            bakery["_route_transfer_count"] = int(step.transfer_count)
            bakery["_route_subway_path"] = list(step.subway_path or [])

            if step.subway_path:
                bakery["_nearest_station_name"] = step.subway_path[-1]

        return result

    def _plan_route_with_subway_support(
        self,
        bakeries: List[Dict[str, Any]],
        transport_mode: TransportMode,
        loc_filter: Optional[LocationFilter],
        logs: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not bakeries:
            return []

        if transport_mode != TransportMode.SUBWAY:
            return self._plan_route(
                bakeries=bakeries,
                transport_mode=transport_mode,
                loc_filter=loc_filter,
            )

        subway_json = resolve_subway_json_path()
        start_lat, start_lng = self._resolve_route_start_point(loc_filter)

        try:
            ordered_bakeries, route_steps = optimize_transit_bakery_route(
                ranked_bakeries=bakeries,
                subway_json_path=subway_json,
                start_lat=start_lat,
                start_lng=start_lng,
                score_key="final_score",
                max_walk_min=15.0,
                max_leg_min=20.0,
                max_results=min(len(bakeries), 10),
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

    def _normalize_rank_result(
        self,
        rank_result: Any,
        logs: List[str],
    ) -> List[Dict[str, Any]]:
        """
        rank_bakeries 반환 호환 처리
        1) 신버전: (ranked_bakeries, rank_logs)
        2) 구버전: [(bakery, score), ...]
        3) 단순 리스트: [bakery, ...]
        """
        if rank_result is None:
            return []

        if isinstance(rank_result, tuple) and len(rank_result) == 2:
            ranked_bakeries, rank_logs = rank_result
            if isinstance(rank_logs, list):
                logs.extend([str(x) for x in rank_logs])
            if isinstance(ranked_bakeries, list):
                return [b for b in ranked_bakeries if isinstance(b, dict)]
            return []

        if isinstance(rank_result, list):
            if not rank_result:
                return []

            first = rank_result[0]

            if isinstance(first, tuple) and len(first) >= 1:
                result: List[Dict[str, Any]] = []
                for item in rank_result:
                    if isinstance(item, tuple) and len(item) >= 1 and isinstance(item[0], dict):
                        result.append(item[0])
                return result

            if isinstance(first, dict):
                return [b for b in rank_result if isinstance(b, dict)]

        return []

    def _rank_candidates(
        self,
        effective_query: str,
        available_candidates: List[Dict[str, Any]],
        menu_keywords: List[str],
        loc_filter: Optional[LocationFilter],
        transport_mode: TransportMode,
        intent_flags: Dict[str, Any],
        logs: List[str],
    ) -> List[Dict[str, Any]]:
        """
        ranking_module의 신/구 함수 시그니처를 모두 허용한다.
        """
        user_lat, user_lon = self._resolve_route_start_point(loc_filter)

        try:
            rank_result = rank_bakeries(
                user_query=effective_query,
                candidates=available_candidates,
                menu_keywords=menu_keywords,
                loc_filter=loc_filter or LocationFilter(kind="none"),
                user_lat=user_lat,
                user_lon=user_lon,
                transport_mode=transport_mode,
                intent_flags=intent_flags,
                top_k=20,
            )
            ranked = self._normalize_rank_result(rank_result, logs)
            if ranked:
                return ranked
        except TypeError:
            logger.info("rank_bakeries new signature mismatch -> trying legacy signature")
        except Exception:
            logger.exception("rank_bakeries new signature failed")

        try:
            rank_result = rank_bakeries(
                candidates=available_candidates,
                menu_keywords=menu_keywords,
                intent_flags=intent_flags,
                review_stats_cache=self.review_stats_cache,
                known_flagship_names=KNOWN_FLAGSHIP_NAMES,
                top_k=20,
            )
            ranked = self._normalize_rank_result(rank_result, logs)
            if ranked:
                return ranked
        except Exception:
            logger.exception("rank_bakeries legacy signature failed")

        logs.append("⚠️ 랭킹 결과 해석 실패 → 영업시간 필터 결과 순서를 fallback으로 사용합니다.")
        return list(available_candidates[:20])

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
    # Main query helpers
    # =========================================================

    def _resolve_review_count(self, bakery: Dict[str, Any]) -> int:
        direct = self._safe_int(
            bakery.get("review_count", bakery.get("reviewCount")),
            0,
        )
        if direct > 0:
            return direct

        name = bakery.get("name") or bakery.get("slug_en") or ""
        total_reviews, _ = self.review_stats_cache.get(name, (0, {}))
        return self._safe_int(total_reviews, 0)

    def _resolve_final_keywords(self, bakery: Dict[str, Any]) -> List[str]:
        candidates = [
            bakery.get("final_keywords"),
            bakery.get("keywords"),
            bakery.get("keyword_details", {}).get("final_keywords") if isinstance(bakery.get("keyword_details"), dict) else None,
        ]

        for value in candidates:
            if isinstance(value, list):
                return [str(x).strip() for x in value if str(x).strip()]

        return []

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
            review_count = self._resolve_review_count(bakery)
            popularity = self._safe_float(
                compute_popularity_score(bakery, self.review_stats_cache),
                0.0,
            )

            arrival_time_min = bakery.get("_arrival_time_min")
            depart_time_min = bakery.get("_depart_time_min")
            wait_min = self._safe_int(
                bakery.get("_expected_wait_min", bakery.get("_waiting_time_minutes")),
                0,
            )
            stay_min = self._safe_int(bakery.get("_stay_min"), 0)
            walk_min = self._safe_int(
                round(self._safe_float(bakery.get("_route_walk_min"), 0.0))
            )
            transfer_count = self._safe_int(bakery.get("_route_transfer_count"), 0)

            nearest_station = (
                bakery.get("_nearest_station_name")
                or bakery.get("nearest_subway_station_name")
                or bakery.get("stationName")
                or ""
            )

            final_keywords = self._resolve_final_keywords(bakery)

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
                    else bakery.get("_recommended_arrival_time")
                ),
                "nextDepartureTime": (
                    self._format_minutes_to_hhmm(int(depart_time_min))
                    if depart_time_min is not None
                    else None
                ),
                "waitingPrediction": wait_min,
                "waitMinutes": wait_min,
                "stayMinutes": stay_min,
                "stationName": nearest_station or None,
                "stationWalkMinutes": walk_min if walk_min > 0 else None,
                "transferCount": transfer_count,
                "transportMode": bakery.get("_route_transport_mode"),
                "kakaoMapUrl": (
                    build_kakao_place_url(str(name).strip(), latitude, longitude)
                    if latitude and longitude
                    else None
                ),
                "keywords": [str(x) for x in final_keywords[:6]],
                "openingTime": bakery.get("_opening_time"),
                "isOpenRunCandidate": bool(bakery.get("_is_openrun_candidate", False)),
            }

            items.append(item)

        return items

    def _ensure_recommended_bakeries(
        self,
        ranked_bakeries: List[Dict[str, Any]],
        recommended_bakeries: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        if recommended_bakeries:
            return recommended_bakeries

        if not ranked_bakeries:
            return []

        logger.warning("recommendedBakeries build returned empty; applying minimal fallback serialization")

        fallback: List[Dict[str, Any]] = []
        for idx, bakery in enumerate(ranked_bakeries, start=1):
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
            lat, lon = self._extract_bakery_lat_lon(bakery)
            fallback.append(
                {
                    "id": str(bakery_id) if bakery_id is not None else None,
                    "bakeryId": str(bakery_id) if bakery_id is not None else None,
                    "bakery_id": str(bakery_id) if bakery_id is not None else None,
                    "name": str(name).strip(),
                    "address": bakery.get("address") or bakery.get("road_address") or bakery.get("jibun_address") or "",
                    "latitude": lat,
                    "longitude": lon,
                    "lat": lat,
                    "lon": lon,
                    "lng": lon,
                    "rating": round(self._safe_float(bakery.get("rating", self._safe_get_rating(bakery)), 0.0), 2),
                    "reviewCount": self._resolve_review_count(bakery),
                    "keywords": self._resolve_final_keywords(bakery)[:6],
                }
            )
        return fallback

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

    # =========================================================
    # Main query
    # =========================================================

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
            ctx=ctx,
            effective_query=effective_query,
            menu_keywords=menu_keywords,
            keyword=keyword,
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
            search_queries = [effective_query]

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
                "recommended_bakeries": recommended_bakeries,
            }

        self.ensure_runtime_indexes_loaded()

        vector_limit = self._determine_vector_limit(
            loc_filter=loc_filter,
            menu_keywords=menu_keywords,
        )
        retrieved_candidates = self._search_candidates_vectordb(
            search_queries,
            limit_per_query=vector_limit,
        )
        annotate_admin_areas(retrieved_candidates, debug=False)

        logs.append(f"📦 1차 후보 수집: {len(retrieved_candidates)}개")
        logs.append(f"🔎 벡터 검색 limit_per_query: {vector_limit}")

        sample_names = [
            str(b.get("name") or b.get("bakery_name") or b.get("slug_en") or "").strip()
            for b in retrieved_candidates[:5]
        ]
        logger.info("[AfterVectorSearch] count=%d", len(retrieved_candidates))
        logger.info("[AfterVectorSearch] sample=%s", sample_names)

        for b in retrieved_candidates[:10]:
            logger.info(
                "[LocationDebug] name=%s | city=%s | district=%s | _city=%s | _district=%s | address=%s | road_address=%s",
                b.get("name"),
                b.get("city"),
                b.get("district"),
                b.get("_city"),
                b.get("_district"),
                b.get("address"),
                b.get("road_address"),
            )

        filtered_candidates = filter_bakeries_by_location(
            bakeries=retrieved_candidates,
            loc_filter=loc_filter or LocationFilter(kind="none"),
        )

        if not filtered_candidates and retrieved_candidates:
            relaxed_candidates = self._fallback_filter_candidates_by_location(
                bakeries=retrieved_candidates,
                loc_filter=loc_filter,
            )
            if relaxed_candidates:
                filtered_candidates = relaxed_candidates
                logs.append(
                    f"⚠️ 엄격 위치 필터 0건 → 느슨한 위치 fallback 적용: {len(filtered_candidates)}개"
                )

        logs.append(f"📍 위치 필터 적용 후: {len(filtered_candidates)}개")
        logger.info("[AfterLocationFilter] count=%d", len(filtered_candidates))

        available_candidates: List[Dict[str, Any]] = []
        for bakery in filtered_candidates:
            try:
                if is_available_in_period(
                    bakery=bakery,
                    business_hours_index=self.business_hours_index,
                    constraint=dt_constraint,
                ):
                    available_candidates.append(bakery)
            except Exception:
                available_candidates.append(bakery)

        logs.append(f"🕒 영업시간 필터 적용 후: {len(available_candidates)}개")

        ranked_bakeries_only = self._rank_candidates(
            effective_query=effective_query,
            available_candidates=available_candidates,
            menu_keywords=menu_keywords,
            loc_filter=loc_filter,
            transport_mode=transport_mode,
            intent_flags=intent_flags,
            logs=logs,
        )

        if self.llm_client is not None and ranked_bakeries_only:
            rerank_input = [(b, self._safe_float(b.get("_rank_score", b.get("final_score", 0.0)), 0.0)) for b in ranked_bakeries_only]
            reranked = self._rerank_with_llm(
                effective_query,
                rerank_input,
                max_items=min(5, len(rerank_input)),
            )
            normalized_reranked = self._normalize_rank_result(reranked, logs)
            if normalized_reranked:
                ranked_bakeries_only = normalized_reranked

        logs.append(f"🏅 랭킹 후 후보 수: {len(ranked_bakeries_only)}개")
        logger.info("[AfterRank] count=%d", len(ranked_bakeries_only))

        route_planned_bakeries: List[Dict[str, Any]] = list(ranked_bakeries_only)

        if route_planned_bakeries:
            route_planned_bakeries = self._plan_route_with_subway_support(
                bakeries=route_planned_bakeries,
                transport_mode=transport_mode,
                loc_filter=loc_filter,
                logs=logs,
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

        logs.append(f"🗓️ 방문 스케줄링 후 후보 수: {len(scheduled_bakeries)}개")
        logger.info("[AfterVisitSchedule] count=%d", len(scheduled_bakeries))

        if route_planned_bakeries and not scheduled_bakeries:
            logs.append("⚠️ 스케줄링 결과가 0건이라 경로 최적화 결과를 fallback으로 사용합니다.")
            logger.warning(
                "[ScheduleFallback] route_count=%d schedule_count=%d query=%s",
                len(route_planned_bakeries),
                len(scheduled_bakeries),
                effective_query,
            )
            ranked_bakeries_only = route_planned_bakeries
        else:
            ranked_bakeries_only = scheduled_bakeries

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
        recommended_bakeries = self._ensure_recommended_bakeries(
            ranked_bakeries=ranked_bakeries_only,
            recommended_bakeries=recommended_bakeries,
        )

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
            "recommended_bakeries": recommended_bakeries,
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

        score = self._safe_float(
            bakery.get("final_score", bakery.get("_rank_score")),
            0.0,
        )
        rating = self._safe_float(
            bakery.get("rating", bakery.get("avg_rating", bakery.get("score"))),
            0.0,
        )
        review_count = self._resolve_review_count(bakery)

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
            total_wait_min += self._safe_float(
                bakery.get("_expected_wait_min", bakery.get("_waiting_time_minutes")),
                0.0,
            )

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

            rating = self._safe_float(bakery.get("rating", self._safe_get_rating(bakery)), 0.0)
            review_count = self._resolve_review_count(bakery)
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

            base_wait = self._safe_float(
                bakery.get("_expected_wait_min", bakery.get("_waiting_time_minutes")),
                0.0,
            )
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
            elif bakery.get("_recommended_arrival_time"):
                lines.append(f"   - 추천 도착 시각: {bakery.get('_recommended_arrival_time')}")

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

            opening = (
                bakery.get("business_hours_text")
                or bakery.get("opening_hours")
                or bakery.get("businessHours")
                or bakery.get("business_hours")
                or bakery.get("_opening_time")
                or ""
            )
            if opening:
                lines.append(f"   - 영업 정보: {opening}")

            top_keywords = self._resolve_final_keywords(bakery)
            if top_keywords:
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

        lines.append("")
        lines.append("원하시면 이 루트를 기준으로 오전형, 오후형, 오픈런형 코스로 더 세분화할 수 있습니다.")

        return "\n".join(lines)

    @staticmethod
    def _safe_get_rating(bakery: Dict[str, Any]) -> float:
        try:
            return float(_safe_rating(bakery))
        except Exception:
            return 0.0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    rag = BakeryExpertRAG()
    result = rag.answer_query(
        message="추천해줘",
        keyword={
            "region": "서울",
            "district": "강남구",
            "startDate": "2026-04-03",
            "endDate": "2026-04-05",
            "keywords": ["에그타르트"],
            "transport": "대중교통",
        },
    )
    print(result["answer"])
    print(result["normalized_keyword"])
    print(result["recommendedBakeries"])