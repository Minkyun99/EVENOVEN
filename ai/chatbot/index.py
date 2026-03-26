import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

env_name = os.getenv("APP_ENV", "").strip().lower()
if env_name == "local":
    load_dotenv(BASE_DIR / ".env.local", override=True)
elif env_name == "prod":
    load_dotenv(BASE_DIR / ".env.prod", override=True)

from chatbot_service import (
    AIContainer,
    ChatbotService,
    ConfigService,
    RedisQueueManager,
    VectorDBService,
    build_dedupe_key,
    create_chat_response,
    wait_for_job_result,
)
from jobs.sync_bakery_snapshot_to_vectordb import (
    fetch_latest_bakery_snapshot_batch_id,
    sync_bakery_snapshot_to_vectordb,
)
from schemas_api import (
    ChatRequest,
    ChatResponse,
    ConfigReloadResponse,
    HealthResponse,
    VectorDBUploadRequest,
    VectorDBUploadResponse,
)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger("evenoven.ai.index")

# =========================
# Runtime flags
# =========================
PROCESS_ROLE = os.getenv("PROCESS_ROLE", "api").strip().lower()
# api: API 전용 (권장)
# all: API + 로컬 모델 적재
LOAD_MODEL_ON_API = os.getenv("LOAD_MODEL_ON_API", "false").strip().lower() in {"1", "true", "yes", "on"}

QUEUE_WAIT_TIMEOUT_SEC = float(os.getenv("CHATBOT_QUEUE_WAIT_TIMEOUT_SEC", "90"))
QUEUE_POLL_INTERVAL_SEC = float(os.getenv("CHATBOT_QUEUE_POLL_INTERVAL_SEC", "0.2"))
USE_DEDUPE_LOCK = os.getenv("CHATBOT_QUEUE_USE_DEDUPE_LOCK", "true").strip().lower() in {"1", "true", "yes", "on"}

container = AIContainer()
chatbot_service = ChatbotService(container)
vectordb_service = VectorDBService(container)
config_service = ConfigService(container)
queue_manager = RedisQueueManager()

startup_sync_state: Dict[str, Any] = {
    "enabled": False,
    "ok": False,
    "skipped": False,
    "reason": None,
    "error": None,
    "result": None,
    "latest_gcs_batch_id": None,
    "latest_pgvector_batch_id": None,
}


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "y", "yes", "on"}


def get_latest_pgvector_batch_id() -> Optional[str]:
    if not container.loaded or container.rag is None:
        return None

    try:
        return container.rag.vector_store.fetch_latest_batch_id()
    except Exception:
        logger.exception("failed to get latest pgvector batch id")
        return None


def should_skip_startup_vector_sync(
    latest_gcs_batch_id: Optional[str],
    latest_pgvector_batch_id: Optional[str],
) -> bool:
    if not latest_gcs_batch_id:
        return False
    if not latest_pgvector_batch_id:
        return False
    return latest_gcs_batch_id == latest_pgvector_batch_id


def run_startup_vector_sync() -> None:
    startup_sync_state["enabled"] = env_flag("STARTUP_VECTOR_SYNC_ENABLED", True)
    startup_sync_state["ok"] = False
    startup_sync_state["skipped"] = False
    startup_sync_state["reason"] = None
    startup_sync_state["error"] = None
    startup_sync_state["result"] = None
    startup_sync_state["latest_gcs_batch_id"] = None
    startup_sync_state["latest_pgvector_batch_id"] = None

    if not startup_sync_state["enabled"]:
        logger.info("ℹ️ STARTUP_VECTOR_SYNC_ENABLED=false 이므로 startup 동기화를 건너뜁니다.")
        startup_sync_state["ok"] = True
        startup_sync_state["skipped"] = True
        startup_sync_state["reason"] = "STARTUP_VECTOR_SYNC_ENABLED=false"
        return

    if not container.loaded or container.rag is None:
        raise RuntimeError("startup 동기화 전에 AI 모델이 로드되어야 합니다.")

    skip_if_batch_match = env_flag("STARTUP_VECTOR_SYNC_SKIP_IF_BATCH_MATCH", True)

    latest_gcs_batch_id = None
    latest_pgvector_batch_id = None

    try:
        latest_gcs_batch_id = fetch_latest_bakery_snapshot_batch_id()
        latest_pgvector_batch_id = get_latest_pgvector_batch_id()

        startup_sync_state["latest_gcs_batch_id"] = latest_gcs_batch_id
        startup_sync_state["latest_pgvector_batch_id"] = latest_pgvector_batch_id

        logger.info(
            "startup batch check | latest_gcs_batch_id=%s | latest_pgvector_batch_id=%s",
            latest_gcs_batch_id,
            latest_pgvector_batch_id,
        )
    except Exception:
        logger.exception("startup batch id precheck failed - fallback to full sync")

    if (
        skip_if_batch_match
        and should_skip_startup_vector_sync(
            latest_gcs_batch_id=latest_gcs_batch_id,
            latest_pgvector_batch_id=latest_pgvector_batch_id,
        )
    ):
        startup_sync_state["ok"] = True
        startup_sync_state["skipped"] = True
        startup_sync_state["reason"] = "latest batch_id matches; startup vector sync skipped"
        startup_sync_state["result"] = {
            "fetched_rows": 0,
            "uploaded_count": 0,
            "pgvector_upserted_count": 0,
            "batch_id": latest_gcs_batch_id,
            "collection_name": getattr(container.rag, "collection_name", "bakery_collection"),
            "skipped": True,
        }

        logger.info(
            "✅ startup vector sync skipped | batch_id=%s already loaded in pgvector",
            latest_gcs_batch_id,
        )
        return

    result = sync_bakery_snapshot_to_vectordb(rag=container.rag)

    startup_sync_state["ok"] = True
    startup_sync_state["skipped"] = bool(result.skipped)
    startup_sync_state["reason"] = result.skip_reason
    startup_sync_state["result"] = {
        "fetched_rows": result.fetched_rows,
        "uploaded_count": result.uploaded_count,
        "pgvector_upserted_count": result.pgvector_upserted_count,
        "batch_id": result.batch_id,
        "collection_name": result.collection_name,
        "skipped": result.skipped,
        "skip_reason": result.skip_reason,
    }
    logger.info("startup vector sync completed: %s", startup_sync_state["result"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🚀 FastAPI 서버 시작 | PROCESS_ROLE=%s", PROCESS_ROLE)

    if not queue_manager.ping():
        logger.error("❌ Redis 연결 실패")
    else:
        logger.info("✅ Redis 연결 성공")

    # API 서버에서는 기본적으로 모델을 로드하지 않습니다.
    # admin 성격의 vectordb/config/reload 엔드포인트를 API에서도 직접 쓸 거면 LOAD_MODEL_ON_API=true 로 켜세요.
    should_load_model = PROCESS_ROLE == "all" or LOAD_MODEL_ON_API

    if should_load_model:
        try:
            container.load()
        except Exception:
            logger.exception("❌ AI 모델 로딩 실패 - admin/rag 기능 사용 불가")

        try:
            run_startup_vector_sync()
        except Exception as e:
            startup_sync_state["ok"] = False
            startup_sync_state["error"] = str(e)
            logger.exception("⚠️ 벡터 DB 동기화 실패 - 기존 데이터로 동작합니다.")
    else:
        startup_sync_state["enabled"] = False
        startup_sync_state["ok"] = True
        startup_sync_state["skipped"] = True
        startup_sync_state["reason"] = "API 전용 프로세스 - 모델/벡터 동기화 생략"
        logger.info("ℹ️ API 전용 모드 - AI 모델 로딩 생략")

    yield
    logger.info("🛑 FastAPI 서버 종료")


app = FastAPI(
    title="EVENOVEN AI Server",
    description="Redis Queue + Worker 기반 Bakery RAG 서버",
    version="3.0.0",
    lifespan=lifespan,
)


@app.get("/", tags=["Root"])
def root() -> Dict[str, Any]:
    return {
        "success": True,
        "message": "EVENOVEN AI Server is running",
        "process_role": PROCESS_ROLE,
        "endpoints": {
            "health": "/health",
            "chatbot": "/api/v1/ai/chatbot",
            "chatbot_job_status": "/api/v1/ai/chatbot/jobs/{job_id}",
            "vectordb_upload": "/api/v1/ai/vectordb/upload",
            "config_reload": "/api/v1/ai/config/reload",
        },
    }


@app.get("/health", response_model=HealthResponse, tags=["Health"])
def health() -> HealthResponse:
    redis_ok = queue_manager.ping()

    return HealthResponse(
        success=True,
        status="ok" if redis_ok else "degraded",
        model_loaded=container.loaded,
        vectordb_backend=f"pgvector(public.{os.getenv('PGVECTOR_TABLE', 'bakery_embedding')})",
        startup_sync_enabled=bool(startup_sync_state.get("enabled")),
        startup_sync_ok=bool(startup_sync_state.get("ok")),
        startup_sync_error=None if redis_ok else "Redis 연결 실패",
    )


@app.post("/api/v1/ai/chatbot", response_model=ChatResponse, tags=["Chatbot"])
def chatbot(req: ChatRequest) -> ChatResponse:
    if not req.message or not req.message.strip():
        raise HTTPException(status_code=400, detail="message 값이 비어 있습니다.")

    if not queue_manager.ping():
        raise HTTPException(status_code=503, detail="Redis Queue에 연결할 수 없습니다.")

    logger.info(
        "POST /api/v1/ai/chatbot called | session_id=%s | user_id=%s | has_keyword=%s | has_short_memory=%s",
        req.session_id,
        req.user_id,
        req.keyword is not None,
        bool(req.short_memory),
    )

    dedupe_key = build_dedupe_key(
        session_id=req.session_id,
        message=req.message.strip(),
        user_id=req.user_id,
    )

    if USE_DEDUPE_LOCK:
        locked = queue_manager.try_acquire_dedupe_lock(dedupe_key)
        if not locked:
            raise HTTPException(
                status_code=429,
                detail="동일한 요청이 이미 처리 중입니다. 잠시 후 다시 시도해주세요.",
            )

    try:
        job_id = queue_manager.enqueue_chat_request(req=req, dedupe_key=dedupe_key if USE_DEDUPE_LOCK else None)

        result_payload = wait_for_job_result(
            queue_manager=queue_manager,
            job_id=job_id,
            timeout_sec=QUEUE_WAIT_TIMEOUT_SEC,
            poll_interval_sec=QUEUE_POLL_INTERVAL_SEC,
        )

        if result_payload is None:
            raise HTTPException(
                status_code=504,
                detail=f"챗봇 응답 대기 시간이 초과되었습니다. job_id={job_id}",
            )

        if not result_payload.get("success", False):
            raise HTTPException(
                status_code=500,
                detail=result_payload.get("error", "알 수 없는 worker 오류"),
            )

        result = result_payload.get("result", {}) or {}

        logger.info(
            "response short_memory=%s | recommended_count=%s | first_bakery=%s | job_id=%s",
            result.get("short_memory"),
            len(result.get("recommendedBakeries") or []),
            ((result.get("recommendedBakeries") or [{}])[0].get("name") if (result.get("recommendedBakeries") or []) else None),
            job_id,
        )

        return create_chat_response(req=req, result=result)

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("chatbot endpoint failed")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        # dedupe lock은 worker 완료 시 해제하는 것이 기본입니다.
        # 다만 enqueue 전에 예외가 나면 여기서 정리합니다.
        pass


@app.get("/api/v1/ai/chatbot/jobs/{job_id}", tags=["Chatbot"])
def get_chatbot_job(job_id: str) -> Dict[str, Any]:
    if not queue_manager.ping():
        raise HTTPException(status_code=503, detail="Redis Queue에 연결할 수 없습니다.")

    result = queue_manager.get_result(job_id)
    if result is not None:
        return {
            "success": True,
            "job_id": job_id,
            "status": "completed" if result.get("success") else "failed",
            "data": result,
        }

    status = queue_manager.get_status(job_id)
    if status is not None:
        return {
            "success": True,
            "job_id": job_id,
            "status": status.get("status", "unknown"),
            "data": status,
        }

    raise HTTPException(status_code=404, detail=f"job_id={job_id} 결과를 찾을 수 없습니다.")


@app.post("/api/v1/ai/vectordb/upload", response_model=VectorDBUploadResponse, tags=["VectorDB"])
def upload_vectordb(req: VectorDBUploadRequest) -> VectorDBUploadResponse:
    if not req.items:
        raise HTTPException(status_code=400, detail="업로드할 items가 비어 있습니다.")

    if not container.loaded or container.rag is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "AI 모델이 로드되지 않았습니다. "
                "API 서버에서 이 엔드포인트를 직접 쓰려면 LOAD_MODEL_ON_API=true 로 실행하세요."
            ),
        )

    logger.info("POST /api/v1/ai/vectordb/upload called | items=%s", len(req.items))

    try:
        result = vectordb_service.upload(req)
        return VectorDBUploadResponse(
            success=True,
            uploaded_count=result["uploaded_count"],
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("vectordb upload failed")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/ai/config/reload", response_model=ConfigReloadResponse, tags=["Config"])
def reload_config() -> ConfigReloadResponse:
    if not container.loaded or container.rag is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "AI 모델이 로드되지 않았습니다. "
                "API 서버에서 이 엔드포인트를 직접 쓰려면 LOAD_MODEL_ON_API=true 로 실행하세요."
            ),
        )

    logger.info("POST /api/v1/ai/config/reload called")

    try:
        result = config_service.reload_sources()
        return ConfigReloadResponse(
            success=True,
            bakery_count=result["bakery_count"],
            base_keyword_count=result["base_keyword_count"],
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("config reload failed")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("FASTAPI_HOST", "0.0.0.0")
    port = int(os.getenv("FASTAPI_PORT", "8000"))

    uvicorn.run(
        "index:app",
        host=host,
        port=port,
        reload=False,
    )