import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from bakery_rag_chatbot import BakeryExpertRAG
from schemas_api import ChatRequest, ChatResponse

logger = logging.getLogger("evenoven.ai.chatbot_service")


def _pick_first(payload: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = payload.get(key)
        if value is not None:
            return value
    return None


def _safe_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _normalize_recommended_bakery_item(item: Any) -> Dict[str, Any]:
    if not isinstance(item, dict):
        return {}

    bakery_id = _pick_first(item, "bakeryId", "bakery_id", "id")
    latitude = _safe_float(_pick_first(item, "latitude", "lat"))
    longitude = _safe_float(_pick_first(item, "longitude", "lon", "lng"))

    normalized = {
        "id": _pick_first(item, "id", "bakeryId", "bakery_id"),
        "bakeryId": bakery_id,
        "bakery_id": bakery_id,
        "name": _pick_first(item, "name"),
        "slug": _pick_first(item, "slug"),
        "region": _pick_first(item, "region"),
        "city": _pick_first(item, "city", "region"),
        "district": _pick_first(item, "district"),
        "dong": _pick_first(item, "dong"),
        "address": _pick_first(item, "address", "roadAddress", "road_address"),
        "roadAddress": _pick_first(item, "roadAddress", "road_address"),
        "road_address": _pick_first(item, "road_address", "roadAddress"),
        "jibunAddress": _pick_first(item, "jibunAddress", "jibun_address"),
        "jibun_address": _pick_first(item, "jibun_address", "jibunAddress"),
        "latitude": latitude,
        "longitude": longitude,
        "lat": latitude,
        "lon": longitude,
        "lng": longitude,
        "rating": _safe_float(_pick_first(item, "rating")),
        "reviewCount": _safe_int(_pick_first(item, "reviewCount", "review_count")),
        "review_count": _safe_int(_pick_first(item, "review_count", "reviewCount")),
        "popularityScore": _safe_float(_pick_first(item, "popularityScore", "popularity_score")),
        "popularity_score": _safe_float(_pick_first(item, "popularity_score", "popularityScore")),
        "routeOrder": _safe_int(_pick_first(item, "routeOrder", "route_order")),
        "route_order": _safe_int(_pick_first(item, "route_order", "routeOrder")),
        "arrivalTime": _pick_first(item, "arrivalTime", "arrival_time"),
        "arrival_time": _pick_first(item, "arrival_time", "arrivalTime"),
        "nextDepartureTime": _pick_first(item, "nextDepartureTime", "next_departure_time"),
        "next_departure_time": _pick_first(item, "next_departure_time", "nextDepartureTime"),
        "waitingPrediction": _safe_int(_pick_first(item, "waitingPrediction", "waiting_prediction")),
        "waiting_prediction": _safe_int(_pick_first(item, "waiting_prediction", "waitingPrediction")),
        "waitMinutes": _safe_int(_pick_first(item, "waitMinutes", "wait_minutes")),
        "wait_minutes": _safe_int(_pick_first(item, "wait_minutes", "waitMinutes")),
        "stayMinutes": _safe_int(_pick_first(item, "stayMinutes", "stay_minutes")),
        "stay_minutes": _safe_int(_pick_first(item, "stay_minutes", "stayMinutes")),
        "stationName": _pick_first(item, "stationName", "station_name"),
        "station_name": _pick_first(item, "station_name", "stationName"),
        "stationWalkMinutes": _safe_int(_pick_first(item, "stationWalkMinutes", "station_walk_minutes")),
        "station_walk_minutes": _safe_int(_pick_first(item, "station_walk_minutes", "stationWalkMinutes")),
        "transferCount": _safe_int(_pick_first(item, "transferCount", "transfer_count")),
        "transfer_count": _safe_int(_pick_first(item, "transfer_count", "transferCount")),
        "transportMode": _pick_first(item, "transportMode", "transport_mode"),
        "transport_mode": _pick_first(item, "transport_mode", "transportMode"),
        "kakaoMapUrl": _pick_first(item, "kakaoMapUrl", "kakao_map_url"),
        "kakao_map_url": _pick_first(item, "kakao_map_url", "kakaoMapUrl"),
        "keywords": item.get("keywords") if isinstance(item.get("keywords"), list) else [],
    }

    for key, value in item.items():
        if key not in normalized:
            normalized[key] = value

    return normalized


def _normalize_recommended_bakeries(items: Any) -> List[Dict[str, Any]]:
    if not isinstance(items, list):
        return []

    normalized_items: List[Dict[str, Any]] = []
    for item in items:
        normalized = _normalize_recommended_bakery_item(item)
        if normalized:
            normalized_items.append(normalized)

    return normalized_items


@dataclass
class AIContainer:
    rag: Optional[BakeryExpertRAG] = None
    loaded: bool = False
    load_error: Optional[str] = None

    def load(self) -> None:
        try:
            self.rag = BakeryExpertRAG(
                base_keywords_path=os.getenv("BASE_KEYWORDS_PATH"),
                vectordb_path=os.getenv("VECTORDB_PATH", "./bakery_vectordb_tuned"),
                collection_name=os.getenv("PGVECTOR_TABLE", "bakery_embedding"),
            )
            self.loaded = True
            self.load_error = None
            logger.info("AIContainer loaded successfully")
        except Exception as e:
            self.loaded = False
            self.load_error = str(e)
            logger.exception("AIContainer load failed")
            raise


class ChatbotService:
    def __init__(self, container: AIContainer):
        self.container = container

    def answer(
        self,
        message: str,
        keyword: Optional[Any],
        session_id: str,
        prev_short_memory: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError(f"AI 모델이 로드되지 않았습니다. load_error={self.container.load_error}")

        result = self.container.rag.answer_query(
            message=message,
            keyword=keyword,
            short_memory=prev_short_memory,
            user_id=user_id,
            session_id=session_id,
        )

        if "short_memory" not in result:
            result["short_memory"] = prev_short_memory

        if "normalized_keyword" not in result:
            result["normalized_keyword"] = {}

        if "search_queries" not in result:
            result["search_queries"] = []

        result["recommendedBakeries"] = _normalize_recommended_bakeries(
            result.get("recommendedBakeries", [])
        )

        logger.info(
            "chatbot answer normalized | session_id=%s | recommendedBakeries=%s",
            session_id,
            len(result["recommendedBakeries"]),
        )

        return result


class VectorDBService:
    def __init__(self, container: AIContainer):
        self.container = container

    def upload(self, req) -> Dict[str, Any]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError(f"AI 모델이 로드되지 않았습니다. load_error={self.container.load_error}")

        items = [item.model_dump() for item in req.items]
        uploaded_count = self.container.rag.upsert_documents(items)
        return {"uploaded_count": uploaded_count}


class ConfigService:
    def __init__(self, container: AIContainer):
        self.container = container

    def reload_sources(self) -> Dict[str, Any]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError(f"AI 모델이 로드되지 않았습니다. load_error={self.container.load_error}")

        bakery_count = self.container.rag.reload_bakeries_from_source()
        base_keyword_count = self.container.rag.reload_base_keywords_from_source()

        return {
            "bakery_count": bakery_count,
            "base_keyword_count": base_keyword_count,
        }


def create_chat_response(req: ChatRequest, result: Dict[str, Any]) -> ChatResponse:
    normalized_recommended_bakeries = _normalize_recommended_bakeries(
        result.get("recommendedBakeries", [])
    )

    logger.info(
        "create_chat_response | session_id=%s | recommendedBakeries=%s",
        req.session_id,
        len(normalized_recommended_bakeries),
    )

    return ChatResponse(
        success=True,
        session_id=req.session_id,
        answer=result.get("answer", ""),
        normalized_keyword=result.get("normalized_keyword", {}),
        short_memory=result.get("short_memory"),
        answer_summary=result.get("answer_summary"),
        final_query=result.get("final_query"),
        search_queries=result.get("search_queries", []),
        recommendedBakeries=normalized_recommended_bakeries,
    )