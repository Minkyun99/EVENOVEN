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
    VectorDBService,
    create_chat_response,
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

container = AIContainer()
chatbot_service = ChatbotService(container)
vectordb_service = VectorDBService(container)
config_service = ConfigService(container)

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
    logger.info("🚀 FastAPI 서버 시작 - AI 모델 로딩 시도")

    try:
        container.load()
    except Exception:
        logger.exception("❌ AI 모델 로딩 실패 - 챗봇 기능을 사용할 수 없습니다.")

    try:
        run_startup_vector_sync()
    except Exception as e:
        startup_sync_state["ok"] = False
        startup_sync_state["error"] = str(e)
        logger.exception("⚠️ 벡터 DB 동기화 실패 - 챗봇은 기존 데이터로 정상 동작합니다.")

    yield
    logger.info("🛑 FastAPI 서버 종료")


app = FastAPI(
    title="EVENOVEN AI Server",
    description="pgvector 기반 Bakery RAG 서버",
    version="2.4.0",
    lifespan=lifespan,
)


@app.get("/", tags=["Root"])
def root() -> Dict[str, Any]:
    return {
        "success": True,
        "message": "EVENOVEN AI Server is running",
        "endpoints": {
            "health": "/health",
            "chatbot": "/api/v1/ai/chatbot",
            "vectordb_upload": "/api/v1/ai/vectordb/upload",
            "config_reload": "/api/v1/ai/config/reload",
        },
    }


@app.get("/health", response_model=HealthResponse, tags=["Health"])
def health() -> HealthResponse:
    return HealthResponse(
        success=True,
        status="ok" if container.loaded else "degraded",
        model_loaded=container.loaded,
        vectordb_backend=f"pgvector(public.{os.getenv('PGVECTOR_TABLE', 'bakery_embedding')})",
        startup_sync_enabled=bool(startup_sync_state.get("enabled")),
        startup_sync_ok=bool(startup_sync_state.get("ok")),
        startup_sync_error=startup_sync_state.get("error"),
    )


@app.post("/api/v1/ai/chatbot", response_model=ChatResponse, tags=["Chatbot"])
def chatbot(req: ChatRequest) -> ChatResponse:
    if not req.message or not req.message.strip():
        raise HTTPException(status_code=400, detail="message 값이 비어 있습니다.")

    if not container.loaded or container.rag is None:
        raise HTTPException(
            status_code=503,
            detail=f"AI 모델이 로드되지 않았습니다. load_error={container.load_error}",
        )

    logger.info(
        "POST /api/v1/ai/chatbot called | session_id=%s | user_id=%s | has_keyword=%s | has_short_memory=%s",
        req.session_id,
        req.user_id,
        req.keyword is not None,
        bool(req.short_memory),
    )

    try:
        result = chatbot_service.answer(
            message=req.message.strip(),
            keyword=req.keyword,
            session_id=req.session_id,
            prev_short_memory=req.short_memory,
            user_id=req.user_id,
        )
        logger.info(
            "response short_memory=%s | recommended_count=%s | first_bakery=%s",
            result.get("short_memory"),
            len(result.get("recommendedBakeries") or []),
            ((result.get("recommendedBakeries") or [{}])[0].get("name") if (result.get("recommendedBakeries") or []) else None),
        )
        return create_chat_response(req=req, result=result)

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("chatbot endpoint failed")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/ai/vectordb/upload", response_model=VectorDBUploadResponse, tags=["VectorDB"])
def upload_vectordb(req: VectorDBUploadRequest) -> VectorDBUploadResponse:
    if not req.items:
        raise HTTPException(status_code=400, detail="업로드할 items가 비어 있습니다.")

    if not container.loaded or container.rag is None:
        raise HTTPException(
            status_code=503,
            detail=f"AI 모델이 로드되지 않았습니다. load_error={container.load_error}",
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
            detail=f"AI 모델이 로드되지 않았습니다. load_error={container.load_error}",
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
        reload=True,
    )