import json
import logging
import os
import signal
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import redis
from dotenv import load_dotenv
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from canonical_bakery_schema import normalize_vector_upload_item

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

env_name = os.getenv("APP_ENV", "").strip().lower()
if env_name == "local":
    load_dotenv(BASE_DIR / ".env.local", override=True)
elif env_name == "prod":
    load_dotenv(BASE_DIR / ".env.prod", override=True)

from bakery_rag_chatbot import BakeryExpertRAG
from schemas_api import ChatRequest, ChatResponse

logger = logging.getLogger("evenoven.ai.chatbot_service")


def _mask_secret(value: Optional[str], visible: int = 2) -> str:
    if not value:
        return ""
    value = str(value)
    if len(value) <= visible * 2:
        return "*" * len(value)
    return value[:visible] + "*" * (len(value) - visible * 2) + value[-visible:]


def _summarize_env_file(path: Path) -> str:
    return str(path) if path.exists() else f"{path} (missing)"


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "y", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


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
        "subwayPath": item.get("subwayPath") if isinstance(item.get("subwayPath"), list) else [],
        "transferCount": _safe_int(_pick_first(item, "transferCount", "transfer_count")),
        "transfer_count": _safe_int(_pick_first(item, "transfer_count", "transferCount")),
        "transportMode": _pick_first(item, "transportMode", "transport_mode"),
        "transport_mode": _pick_first(item, "transport_mode", "transportMode"),
        "tripDayIndex": item.get("tripDayIndex"),
        "visitDate": item.get("visitDate"),
        "schedule": item.get("schedule") or {
            "arrivalTime":     _pick_first(item, "arrivalTime", "arrival_time"),
            "departureTime":   _pick_first(item, "nextDepartureTime", "next_departure_time"),
            "travelMinutes":   _safe_int(_pick_first(item, "travelMinutesFromPrev")),
            "openWaitMinutes": _safe_int(_pick_first(item, "openWaitMinutes")),
            "waitingMinutes":  _safe_int(_pick_first(item, "waitMinutes", "waitingPrediction")),
            "purchaseMinutes": _safe_int(_pick_first(item, "purchaseMinutes")),
            "stayMinutes":     _safe_int(_pick_first(item, "stayMinutes")),
            "soldoutRisk":     bool(item.get("soldoutRisk", False)),
            "isFallback":      bool(item.get("isFallback", item.get("_schedule_fallback", False))),
        },
        "kakaoMapUrl": _pick_first(item, "kakaoMapUrl", "kakao_map_url"),
        "kakao_map_url": _pick_first(item, "kakao_map_url", "kakaoMapUrl"),
        "kakaoRouteUrl": _pick_first(item, "kakaoRouteUrl", "kakao_route_url"),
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
        if self.loaded and self.rag is not None:
            logger.info("AIContainer already loaded - skip")
            return

        logger.info(
            "AIContainer load env | BASE_DIR=%s | APP_ENV=%s | env_file=%s | env_local=%s | env_prod=%s",
            BASE_DIR,
            os.getenv("APP_ENV"),
            _summarize_env_file(BASE_DIR / ".env"),
            _summarize_env_file(BASE_DIR / ".env.local"),
            _summarize_env_file(BASE_DIR / ".env.prod"),
        )
        logger.info(
            "AIContainer load config | BASE_KEYWORDS_PATH=%s | VECTORDB_PATH=%s | PGVECTOR_HOST=%s | PGVECTOR_PORT=%s | PGVECTOR_DB=%s | PGVECTOR_USER=%s | PGVECTOR_TABLE=%s | LOAD_MODEL_ON_API=%s",
            os.getenv("BASE_KEYWORDS_PATH"),
            os.getenv("VECTORDB_PATH", "./bakery_vectordb_tuned"),
            os.getenv("PGVECTOR_HOST"),
            os.getenv("PGVECTOR_PORT"),
            os.getenv("PGVECTOR_DB"),
            os.getenv("PGVECTOR_USER"),
            os.getenv("PGVECTOR_TABLE", "bakery_embedding"),
            os.getenv("LOAD_MODEL_ON_API"),
        )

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
            logger.exception(
                "AIContainer load failed | BASE_KEYWORDS_PATH=%s | PGVECTOR_HOST=%s | PGVECTOR_PORT=%s | PGVECTOR_DB=%s | PGVECTOR_USER=%s | PGVECTOR_TABLE=%s",
                os.getenv("BASE_KEYWORDS_PATH"),
                os.getenv("PGVECTOR_HOST"),
                os.getenv("PGVECTOR_PORT"),
                os.getenv("PGVECTOR_DB"),
                os.getenv("PGVECTOR_USER"),
                os.getenv("PGVECTOR_TABLE", "bakery_embedding"),
            )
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
            raise RuntimeError(
                f"AI 모델이 로드되지 않았습니다. load_error={self.container.load_error}"
            )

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
            raise RuntimeError(
                f"AI 모델이 로드되지 않았습니다. load_error={self.container.load_error}"
            )

        raw_items = [item.model_dump() for item in req.items]
        items = [normalize_vector_upload_item(item) for item in raw_items]

        logger.info(
            "VectorDB upload normalized | requested=%s | normalized=%s | raw_sample=%s | normalized_sample=%s",
            len(raw_items),
            len(items),
            [
                {
                    "id": x.get("id"),
                    "name": x.get("name"),
                    "review_keywords_raw": x.get("review_keywords"),
                    "keywords_raw": x.get("keywords"),
                    "keyword_details_raw": x.get("keyword_details"),
                    "waiting_prediction_raw": x.get("waiting_prediction"),
                }
                for x in raw_items[:3]
            ],
            [
                {
                    "id": x.get("id"),
                    "name": x.get("name"),
                    "keywords_count": len((x.get("metadata") or {}).get("keywords") or []),
                    "review_keywords_count": len((x.get("metadata") or {}).get("review_keywords") or []),
                    "final_keywords_count": len((((x.get("metadata") or {}).get("keyword_details") or {}).get("final_keywords") or [])),
                    "keyword_details_keys": sorted(list((((x.get("metadata") or {}).get("keyword_details") or {}).keys()))),
                }
                for x in items[:3]
            ],
        )

        uploaded_count = self.container.rag.upsert_documents(items)
        return {"uploaded_count": uploaded_count}


class ConfigService:
    def __init__(self, container: AIContainer):
        self.container = container

    def reload_sources(self) -> Dict[str, Any]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError(
                f"AI 모델이 로드되지 않았습니다. load_error={self.container.load_error}"
            )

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

    # dailySchedules: 일자별 그룹, 내부 bakeries도 normalize
    raw_daily = result.get("dailySchedules") or []
    daily_schedules = []
    for group in raw_daily:
        if not isinstance(group, dict):
            continue
        normalized_bakeries = _normalize_recommended_bakeries(group.get("bakeries") or [])
        daily_schedules.append({
            "day":      group.get("day", 1),
            "date":     group.get("date"),
            "label":    group.get("label", f"{group.get('day', 1)}일차"),
            "bakeries": normalized_bakeries,
            "summary":  group.get("summary") or {
                "totalBakeries":      len(normalized_bakeries),
                "totalTravelMinutes": 0,
                "totalWaitMinutes":   0,
                "totalStayMinutes":   0,
                "estimatedStartTime": None,
                "estimatedEndTime":   None,
            },
        })

    trip_days = result.get("tripDays") or len(daily_schedules) or 1

    logger.info(
        "create_chat_response | session_id=%s | recommendedBakeries=%s | tripDays=%s",
        req.session_id,
        len(normalized_recommended_bakeries),
        trip_days,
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
        dailySchedules=daily_schedules,
        tripDays=trip_days,
    )


@dataclass
class RedisQueueConfig:
    host: str = os.getenv("REDIS_HOST", "127.0.0.1")
    port: int = _env_int("REDIS_PORT", 6379)
    db: int = _env_int("REDIS_DB", 0)
    password: Optional[str] = os.getenv("REDIS_PASSWORD")
    queue_name: str = os.getenv("CHATBOT_QUEUE_NAME", "evenoven:chatbot:jobs")
    result_prefix: str = os.getenv("CHATBOT_RESULT_PREFIX", "evenoven:chatbot:result:")
    status_prefix: str = os.getenv("CHATBOT_STATUS_PREFIX", "evenoven:chatbot:status:")
    lock_prefix: str = os.getenv("CHATBOT_LOCK_PREFIX", "evenoven:chatbot:lock:")
    result_ttl_sec: int = _env_int("CHATBOT_RESULT_TTL_SEC", 300)
    status_ttl_sec: int = _env_int("CHATBOT_STATUS_TTL_SEC", 300)
    lock_ttl_sec: int = _env_int("CHATBOT_LOCK_TTL_SEC", 30)
    dequeue_timeout_sec: int = _env_int("CHATBOT_DEQUEUE_TIMEOUT_SEC", 5)
    socket_timeout_sec: float = _env_float("REDIS_SOCKET_TIMEOUT_SEC", 5.0)
    socket_connect_timeout_sec: float = _env_float("REDIS_SOCKET_CONNECT_TIMEOUT_SEC", 5.0)


class RedisQueueManager:
    def __init__(self, config: Optional[RedisQueueConfig] = None):
        self.config = config or RedisQueueConfig()
        self.client = self._create_client()

    def _create_client(self) -> redis.Redis:
        return redis.Redis(
            host=self.config.host,
            port=self.config.port,
            db=self.config.db,
            password=self.config.password,
            decode_responses=True,
            socket_timeout=self.config.socket_timeout_sec,
            socket_connect_timeout=self.config.socket_connect_timeout_sec,
            health_check_interval=30,
        )

    def reconnect(self) -> None:
        self.client = self._create_client()
        self.client.ping()
        logger.info("redis reconnected")

    def ping(self) -> bool:
        try:
            return bool(self.client.ping())
        except Exception:
            logger.exception("redis ping failed")
            return False

    def build_job_id(self) -> str:
        return str(uuid.uuid4())

    def result_key(self, job_id: str) -> str:
        return f"{self.config.result_prefix}{job_id}"

    def status_key(self, job_id: str) -> str:
        return f"{self.config.status_prefix}{job_id}"

    def lock_key(self, dedupe_key: str) -> str:
        return f"{self.config.lock_prefix}{dedupe_key}"

    def set_status(self, job_id: str, status: str, extra: Optional[Dict[str, Any]] = None) -> None:
        payload = {
            "job_id": job_id,
            "status": status,
            "updated_at": time.time(),
        }
        if extra:
            payload.update(extra)

        self.client.setex(
            self.status_key(job_id),
            self.config.status_ttl_sec,
            json.dumps(payload, ensure_ascii=False),
        )

    def get_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        raw = self.client.get(self.status_key(job_id))
        if not raw:
            return None
        return json.loads(raw)

    def set_result(self, job_id: str, payload: Dict[str, Any]) -> None:
        self.client.setex(
            self.result_key(job_id),
            self.config.result_ttl_sec,
            json.dumps(payload, ensure_ascii=False),
        )

    def get_result(self, job_id: str) -> Optional[Dict[str, Any]]:
        raw = self.client.get(self.result_key(job_id))
        if not raw:
            return None
        return json.loads(raw)

    def try_acquire_dedupe_lock(self, dedupe_key: str) -> bool:
        return bool(
            self.client.set(
                self.lock_key(dedupe_key),
                "1",
                ex=self.config.lock_ttl_sec,
                nx=True,
            )
        )

    def release_dedupe_lock(self, dedupe_key: str) -> None:
        try:
            self.client.delete(self.lock_key(dedupe_key))
        except Exception:
            logger.exception(
                "failed to release dedupe lock | dedupe_key=%s",
                dedupe_key,
            )

    def enqueue_chat_request(
        self,
        req: ChatRequest,
        dedupe_key: Optional[str] = None,
    ) -> str:
        job_id = self.build_job_id()

        payload = {
            "job_id": job_id,
            "type": "chatbot",
            "created_at": time.time(),
            "request": {
                "message": req.message,
                "keyword": req.keyword.model_dump() if hasattr(req.keyword, "model_dump") else req.keyword,
                "session_id": req.session_id,
                "short_memory": req.short_memory,
                "user_id": req.user_id,
            },
            "dedupe_key": dedupe_key,
        }

        self.set_status(
            job_id,
            "queued",
            extra={
                "session_id": req.session_id,
                "user_id": req.user_id,
            },
        )

        self.client.rpush(
            self.config.queue_name,
            json.dumps(payload, ensure_ascii=False),
        )
        logger.info("job enqueued | job_id=%s | session_id=%s", job_id, req.session_id)
        return job_id

    def dequeue_job(self) -> Optional[Dict[str, Any]]:
        try:
            item = self.client.blpop(
                self.config.queue_name,
                timeout=self.config.dequeue_timeout_sec,
            )
        except (RedisTimeoutError, TimeoutError):
            logger.warning("redis dequeue timeout | reconnecting client")
            self.reconnect()
            return None
        except RedisConnectionError:
            logger.warning(
                "redis connection error during dequeue | reconnecting client",
                exc_info=True,
            )
            self.reconnect()
            return None

        if not item:
            return None

        _, raw = item
        return json.loads(raw)


class ChatbotWorker:
    def __init__(
        self,
        container: AIContainer,
        queue_manager: RedisQueueManager,
        worker_name: Optional[str] = None,
    ):
        self.container = container
        self.queue_manager = queue_manager
        self.chatbot_service = ChatbotService(container)
        self._stop_event = threading.Event()
        self.worker_name = worker_name or os.getenv("WORKER_NAME", f"worker-{os.getpid()}")

    def stop(self) -> None:
        logger.info("worker stop requested | worker_name=%s", self.worker_name)
        self._stop_event.set()

    def process_job(self, job: Dict[str, Any]) -> None:
        job_id = job.get("job_id")
        req = job.get("request", {}) or {}
        dedupe_key = job.get("dedupe_key")

        if not job_id:
            logger.warning("skip invalid job without job_id")
            return

        session_id = req.get("session_id")
        user_id = req.get("user_id")
        message = (req.get("message") or "").strip()
        keyword = req.get("keyword")
        short_memory = req.get("short_memory")

        self.queue_manager.set_status(
            job_id,
            "processing",
            extra={
                "session_id": session_id,
                "user_id": user_id,
                "worker_name": self.worker_name,
            },
        )

        started_at = time.time()

        try:
            logger.info(
                "job processing started | worker_name=%s | job_id=%s | session_id=%s",
                self.worker_name,
                job_id,
                session_id,
            )

            result = self.chatbot_service.answer(
                message=message,
                keyword=keyword,
                session_id=session_id,
                prev_short_memory=short_memory,
                user_id=user_id,
            )

            payload = {
                "success": True,
                "job_id": job_id,
                "session_id": session_id,
                "result": result,
                "elapsed_ms": int((time.time() - started_at) * 1000),
                "worker_name": self.worker_name,
            }

            self.queue_manager.set_result(job_id, payload)
            self.queue_manager.set_status(
                job_id,
                "completed",
                extra={
                    "session_id": session_id,
                    "user_id": user_id,
                    "elapsed_ms": payload["elapsed_ms"],
                    "worker_name": self.worker_name,
                },
            )

            logger.info(
                "job completed | worker_name=%s | job_id=%s | session_id=%s | elapsed_ms=%s",
                self.worker_name,
                job_id,
                session_id,
                payload["elapsed_ms"],
            )

        except Exception as e:
            logger.exception(
                "job failed | worker_name=%s | job_id=%s | session_id=%s",
                self.worker_name,
                job_id,
                session_id,
            )

            error_payload = {
                "success": False,
                "job_id": job_id,
                "session_id": session_id,
                "error": str(e),
                "elapsed_ms": int((time.time() - started_at) * 1000),
                "worker_name": self.worker_name,
            }

            self.queue_manager.set_result(job_id, error_payload)
            self.queue_manager.set_status(
                job_id,
                "failed",
                extra={
                    "session_id": session_id,
                    "user_id": user_id,
                    "error": str(e),
                    "elapsed_ms": error_payload["elapsed_ms"],
                    "worker_name": self.worker_name,
                },
            )
        finally:
            if dedupe_key:
                self.queue_manager.release_dedupe_lock(dedupe_key)

    def run_forever(self) -> None:
        logger.info(
            "worker bootstrap started | worker_name=%s | redis_host=%s | redis_port=%s | redis_db=%s | queue=%s",
            self.worker_name,
            self.queue_manager.config.host,
            self.queue_manager.config.port,
            self.queue_manager.config.db,
            self.queue_manager.config.queue_name,
        )

        if not self.queue_manager.ping():
            raise RuntimeError("Redis 연결 실패")

        if not self.container.loaded or self.container.rag is None:
            self.container.load()

        logger.info(
            "worker ready | worker_name=%s | queue=%s",
            self.worker_name,
            self.queue_manager.config.queue_name,
        )

        while not self._stop_event.is_set():
            try:
                job = self.queue_manager.dequeue_job()
                if not job:
                    continue
                self.process_job(job)
            except (RedisTimeoutError, TimeoutError):
                logger.warning("worker loop redis timeout | reconnecting")
                try:
                    self.queue_manager.reconnect()
                except Exception:
                    time.sleep(2.0)
                continue
            except RedisConnectionError:
                logger.warning(
                    "worker loop redis connection error | reconnecting",
                    exc_info=True,
                )
                try:
                    self.queue_manager.reconnect()
                except Exception:
                    time.sleep(2.0)
                continue
            except Exception:
                logger.exception("worker loop error")
                time.sleep(1.0)

        logger.info("worker stopped | worker_name=%s", self.worker_name)


class EmbeddedWorkerRunner:
    def __init__(self):
        self.container = AIContainer()
        self.queue_manager = RedisQueueManager()
        self.worker = ChatbotWorker(
            container=self.container,
            queue_manager=self.queue_manager,
            worker_name=os.getenv("WORKER_NAME", f"embedded-worker-{os.getpid()}"),
        )
        self.thread: Optional[threading.Thread] = None
        self._started = False

    def start(self) -> None:
        if self._started:
            logger.info("embedded worker already started")
            return

        self.thread = threading.Thread(
            target=self.worker.run_forever,
            name="evenoven-embedded-worker",
            daemon=True,
        )
        self.thread.start()
        self._started = True
        logger.info("embedded worker thread started")

    def stop(self, join_timeout_sec: float = 5.0) -> None:
        if not self._started:
            return

        self.worker.stop()

        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=join_timeout_sec)

        logger.info("embedded worker thread stopped")


def build_dedupe_key(
    session_id: str,
    message: str,
    user_id: Optional[str] = None,
) -> str:
    normalized_message = (message or "").strip()
    normalized_user_id = user_id or "anonymous"
    return f"{normalized_user_id}:{session_id}:{normalized_message}"


def wait_for_job_result(
    queue_manager: RedisQueueManager,
    job_id: str,
    timeout_sec: float,
    poll_interval_sec: float = 0.2,
) -> Optional[Dict[str, Any]]:
    deadline = time.time() + timeout_sec

    while time.time() < deadline:
        result = queue_manager.get_result(job_id)
        if result is not None:
            return result
        time.sleep(poll_interval_sec)

    return None


def run_worker_main() -> None:
    logging.basicConfig(
        level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    container = AIContainer()
    queue_manager = RedisQueueManager()
    worker = ChatbotWorker(
        container=container,
        queue_manager=queue_manager,
        worker_name=os.getenv("WORKER_NAME", f"worker-{os.getpid()}"),
    )

    def _handle_signal(signum, frame):
        logger.info("received signal=%s, shutting down worker", signum)
        worker.stop()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    worker.run_forever()


if __name__ == "__main__":
    run_worker_main()