import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# 1) 기본 .env 먼저 로드해서 APP_ENV를 읽을 수 있게 함
load_dotenv(BASE_DIR / ".env", override=True)

# 2) APP_ENV에 따라 최종 env 파일 결정
env_name = os.getenv("APP_ENV", "").strip().lower()
env_file = BASE_DIR / ".env"

if env_name == "prod":
    env_file = BASE_DIR / ".env.prod"
elif env_name == "local":
    env_file = BASE_DIR / ".env"

# 3) 최종 env 파일을 다시 강제 로드
load_dotenv(env_file, override=True)

print("BASE_DIR =", BASE_DIR)
print("APP_ENV =", os.getenv("APP_ENV"))
print("LOAD_MODEL_ON_API =", os.getenv("LOAD_MODEL_ON_API"))
print("STARTUP_VECTOR_SYNC_ENABLED =", os.getenv("STARTUP_VECTOR_SYNC_ENABLED"))
print("GOOGLE_APPLICATION_CREDENTIALS =", os.getenv("GOOGLE_APPLICATION_CREDENTIALS"))


from fastapi import FastAPI, HTTPException
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional



from chatbot_service import (
    AIContainer,
    ConfigService,
    EmbeddedWorkerRunner,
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


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "y", "yes", "on"}


# =========================
# Runtime flags
# =========================
PROCESS_ROLE = os.getenv("PROCESS_ROLE", "api").strip().lower()
# api    : API 전용
# worker : worker 전용
# all    : API + 모델 적재 + admin/rag 엔드포인트 사용 가능

LOAD_MODEL_ON_API = env_flag("LOAD_MODEL_ON_API", False)
AUTO_START_EMBEDDED_WORKER = env_flag("AUTO_START_EMBEDDED_WORKER", False)

QUEUE_WAIT_TIMEOUT_SEC = float(os.getenv("CHATBOT_QUEUE_WAIT_TIMEOUT_SEC", "90"))
QUEUE_POLL_INTERVAL_SEC = float(os.getenv("CHATBOT_QUEUE_POLL_INTERVAL_SEC", "0.2"))
USE_DEDUPE_LOCK = env_flag("CHATBOT_QUEUE_USE_DEDUPE_LOCK", True)

if PROCESS_ROLE not in {"api", "worker", "all"}:
    raise RuntimeError("PROCESS_ROLE must be one of: api, worker, all")

container = AIContainer()
vectordb_service = VectorDBService(container)
config_service = ConfigService(container)
queue_manager = RedisQueueManager()
embedded_worker_runner: Optional[EmbeddedWorkerRunner] = None

startup_sync_state: Dict[str, Any] = {
    "enabled": False,
    "ok": False,
    "skipped": False,
    "reason": None,
    "error": None,
    "result": None,
    "latest_bigquery_batch_id": None,
    "latest_pgvector_batch_id": None,
}


def get_latest_pgvector_batch_id() -> Optional[str]:
    if not container.loaded or container.rag is None:
        return None

    try:
        return container.rag.vector_store.fetch_latest_batch_id()
    except Exception:
        logger.exception("failed to get latest pgvector batch id")
        return None


def _should_load_model_in_this_process() -> bool:
    if PROCESS_ROLE == "all":
        return True
    if PROCESS_ROLE == "worker":
        return False
    return LOAD_MODEL_ON_API


def _should_run_startup_sync_in_this_process() -> bool:
    return _should_load_model_in_this_process()


def _should_autostart_embedded_worker() -> bool:
    if not AUTO_START_EMBEDDED_WORKER:
        return False
    return PROCESS_ROLE in {"api", "all"}


def run_startup_vector_sync() -> None:
    """
    startup sync 판단은 이 함수에서 최소화하고,
    실제 skip/실행 여부는 sync_bakery_snapshot_to_vectordb() 결과를 그대로 반영합니다.
    """
    startup_sync_state["enabled"] = env_flag("STARTUP_VECTOR_SYNC_ENABLED", True)
    startup_sync_state["ok"] = False
    startup_sync_state["skipped"] = False
    startup_sync_state["reason"] = None
    startup_sync_state["error"] = None
    startup_sync_state["result"] = None
    startup_sync_state["latest_bigquery_batch_id"] = None
    startup_sync_state["latest_pgvector_batch_id"] = None

    if not startup_sync_state["enabled"]:
        logger.info("ℹ️ STARTUP_VECTOR_SYNC_ENABLED=false 이므로 startup 동기화를 건너뜁니다.")
        startup_sync_state["ok"] = True
        startup_sync_state["skipped"] = True
        startup_sync_state["reason"] = "STARTUP_VECTOR_SYNC_ENABLED=false"
        return

    if not container.loaded or container.rag is None:
        raise RuntimeError("startup 동기화 전에 AI 모델이 로드되어야 합니다.")

    try:
        latest_bigquery_batch_id = fetch_latest_bakery_snapshot_batch_id()
    except Exception:
        latest_bigquery_batch_id = None
        logger.exception("failed to fetch latest bakery_snapshot batch id before sync")

    try:
        latest_pgvector_batch_id = get_latest_pgvector_batch_id()
    except Exception:
        latest_pgvector_batch_id = None
        logger.exception("failed to fetch latest pgvector batch id before sync")

    startup_sync_state["latest_bigquery_batch_id"] = latest_bigquery_batch_id
    startup_sync_state["latest_pgvector_batch_id"] = latest_pgvector_batch_id

    logger.info(
        "startup sync precheck | latest_bigquery_batch_id=%s | latest_pgvector_batch_id=%s",
        latest_bigquery_batch_id,
        latest_pgvector_batch_id,
    )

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

    # sync 이후 상태 재조회
    try:
        refreshed_pgvector_batch_id = get_latest_pgvector_batch_id()
    except Exception:
        refreshed_pgvector_batch_id = latest_pgvector_batch_id
        logger.exception("failed to fetch latest pgvector batch id after sync")

    startup_sync_state["latest_bigquery_batch_id"] = result.batch_id or latest_bigquery_batch_id
    startup_sync_state["latest_pgvector_batch_id"] = refreshed_pgvector_batch_id

    logger.info("startup vector sync completed: %s", startup_sync_state["result"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    global embedded_worker_runner

    logger.info(
        "🚀 FastAPI 서버 시작 | PROCESS_ROLE=%s | AUTO_START_EMBEDDED_WORKER=%s | LOAD_MODEL_ON_API=%s",
        PROCESS_ROLE,
        AUTO_START_EMBEDDED_WORKER,
        LOAD_MODEL_ON_API,
    )

    if not queue_manager.ping():
        logger.error("❌ Redis 연결 실패")
    else:
        logger.info("✅ Redis 연결 성공")

    should_load_model = _should_load_model_in_this_process()

    if should_load_model:
        try:
            container.load()
        except Exception:
            logger.exception("❌ AI 모델 로딩 실패 - admin/rag 기능 사용 불가")

        try:
            if _should_run_startup_sync_in_this_process():
                run_startup_vector_sync()
        except Exception as e:
            startup_sync_state["ok"] = False
            startup_sync_state["error"] = str(e)
            logger.exception("⚠️ 벡터 DB 동기화 실패 - 기존 데이터로 동작합니다.")
    else:
        startup_sync_state["enabled"] = False
        startup_sync_state["ok"] = True
        startup_sync_state["skipped"] = True
        startup_sync_state["reason"] = "이 프로세스에서는 모델/벡터 동기화를 수행하지 않음"
        logger.info("ℹ️ 현재 프로세스에서 AI 모델 로딩 생략")

    if _should_autostart_embedded_worker():
        try:
            embedded_worker_runner = EmbeddedWorkerRunner()
            embedded_worker_runner.start()
            logger.info("✅ embedded worker 자동 시작 완료")
        except Exception:
            logger.exception("❌ embedded worker 자동 시작 실패")
            raise

    yield

    if embedded_worker_runner is not None:
        embedded_worker_runner.stop()
        embedded_worker_runner = None

    logger.info("🛑 FastAPI 서버 종료")


app = FastAPI(
    title="EVENOVEN AI Server",
    description="Redis Queue + Worker 기반 Bakery RAG 서버",
    version="3.2.0",
    lifespan=lifespan,
)


@app.get("/", tags=["Root"])
def root() -> Dict[str, Any]:
    return {
        "success": True,
        "message": "EVENOVEN AI Server is running",
        "process_role": PROCESS_ROLE,
        "auto_start_embedded_worker": AUTO_START_EMBEDDED_WORKER,
        "load_model_on_api": LOAD_MODEL_ON_API,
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
        startup_sync_error=startup_sync_state.get("error"),
    )


@app.post("/api/v1/ai/chatbot", response_model=ChatResponse, tags=["Chatbot"])
def chatbot(req: ChatRequest) -> ChatResponse:
    if PROCESS_ROLE == "worker":
        raise HTTPException(
            status_code=503,
            detail="현재 프로세스는 worker 전용입니다. API 요청은 PROCESS_ROLE=api 또는 all 로 실행된 서버로 보내야 합니다.",
        )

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

    job_id = queue_manager.enqueue_chat_request(
        req=req,
        dedupe_key=dedupe_key if USE_DEDUPE_LOCK else None,
    )

    result_payload = wait_for_job_result(
        queue_manager=queue_manager,
        job_id=job_id,
        timeout_sec=QUEUE_WAIT_TIMEOUT_SEC,
        poll_interval_sec=QUEUE_POLL_INTERVAL_SEC,
    )

    if result_payload is None:
        status_payload = queue_manager.get_status(job_id)
        raise HTTPException(
            status_code=504,
            detail={
                "message": "챗봇 응답 대기 시간이 초과되었습니다.",
                "job_id": job_id,
                "job_status": status_payload,
            },
        )

    if not result_payload.get("success", False):
        raise HTTPException(
            status_code=500,
            detail={
                "message": result_payload.get("error", "알 수 없는 worker 오류"),
                "job_id": job_id,
                "worker_name": result_payload.get("worker_name"),
            },
        )

    result = result_payload.get("result", {}) or {}

    logger.info(
        "response short_memory=%s | recommended_count=%s | first_bakery=%s | job_id=%s | worker_name=%s",
        result.get("short_memory"),
        len(result.get("recommendedBakeries") or []),
        ((result.get("recommendedBakeries") or [{}])[0].get("name") if (result.get("recommendedBakeries") or []) else None),
        job_id,
        result_payload.get("worker_name"),
    )

    return create_chat_response(req=req, result=result)


@app.get("/api/v1/ai/chatbot/jobs/{job_id}", tags=["Chatbot"])
def chatbot_job_status(job_id: str) -> Dict[str, Any]:
    status_payload = queue_manager.get_status(job_id)
    result_payload = queue_manager.get_result(job_id)

    return {
        "success": True,
        "job_id": job_id,
        "status": status_payload,
        "has_result": result_payload is not None,
        "result_success": None if result_payload is None else result_payload.get("success"),
    }


@app.post("/api/v1/ai/vectordb/upload", response_model=VectorDBUploadResponse, tags=["VectorDB"])
def upload_vectordb(req: VectorDBUploadRequest) -> VectorDBUploadResponse:
    if not container.loaded or container.rag is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "AI 모델이 로드되지 않았습니다. "
                "이 엔드포인트를 직접 쓰려면 LOAD_MODEL_ON_API=true 또는 PROCESS_ROLE=all 로 실행하세요."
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
                "이 엔드포인트를 직접 쓰려면 LOAD_MODEL_ON_API=true 또는 PROCESS_ROLE=all 로 실행하세요."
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