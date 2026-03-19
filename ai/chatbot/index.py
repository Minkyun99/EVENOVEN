# main.py
import os
import traceback
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Union

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from bakery_rag_chatbot import BakeryExpertRAG


# =========================================================
# Keyword Schema
# =========================================================

class KeywordPayload(BaseModel):
    region: Optional[str] = Field(default="서울", description="지역")
    district: Optional[str] = Field(default="중구", description="구/군")
    startDate: Optional[str] = Field(default=None, description="여행 시작일 YYYY-MM-DD")
    endDate: Optional[str] = Field(default=None, description="여행 종료일 YYYY-MM-DD")
    keywords: List[str] = Field(default_factory=list, description="사용자 선택 키워드 목록")
    transport: Optional[str] = Field(default="대중교통", description="이동 수단")


# =========================================================
# Chatbot Request / Response Schema
# =========================================================

class ChatRequest(BaseModel):
    message: str = Field(..., description="사용자 질문")
    user_id: Optional[str] = Field(default=None, description="사용자 ID")
    session_id: Optional[str] = Field(default=None, description="세션 ID")
    short_memory: Optional[str] = Field(default=None, description="단기 메모리")
    keyword: Optional[Union[str, KeywordPayload]] = Field(
        default=None,
        description="사용자 키워드. 자연어 문자열 또는 구조화된 검색 조건 객체",
    )


class ChatResponse(BaseModel):
    success: bool
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    answer: str
    normalized_keyword: Optional[Dict[str, Any]] = None
    final_query: Optional[str] = None
    model: str = "evenoven-bakery-rag"
    source: str = "fastapi-ai-server"
    error: Optional[str] = None


# =========================================================
# Vector DB Upload Request / Response Schema
# =========================================================

class VectorDBDocument(BaseModel):
    id: str = Field(..., description="문서 고유 ID")
    document: str = Field(..., description="벡터화할 원문")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="문서 메타데이터")


class VectorDBUploadRequest(BaseModel):
    collection_name: str = Field(..., description="업로드 대상 컬렉션명")
    items: List[VectorDBDocument] = Field(..., description="업로드할 문서 목록")


class VectorDBUploadResponse(BaseModel):
    success: bool
    collection_name: str
    uploaded_count: int
    source: str = "fastapi-ai-server"
    error: Optional[str] = None


# =========================================================
# Health Schema
# =========================================================

class HealthResponse(BaseModel):
    success: bool
    status: str
    model_loaded: bool
    dessert_path: Optional[str] = None
    base_keywords_path: Optional[str] = None
    vectordb_path: Optional[str] = None


# =========================================================
# Keyword Normalizer
# =========================================================

def normalize_keyword_input(keyword: Optional[Union[str, KeywordPayload]]) -> Dict[str, Any]:
    normalized = {
        "region": None,
        "district": None,
        "startDate": None,
        "endDate": None,
        "keywords": [],
        "transport": None,
        "raw_text": None,
    }

    if keyword is None:
        return normalized

    if isinstance(keyword, str):
        normalized["raw_text"] = keyword.strip()
        return normalized

    if isinstance(keyword, KeywordPayload):
        normalized["region"] = keyword.region
        normalized["district"] = keyword.district
        normalized["startDate"] = keyword.startDate
        normalized["endDate"] = keyword.endDate
        normalized["keywords"] = keyword.keywords or []
        normalized["transport"] = keyword.transport
        return normalized

    return normalized


# =========================================================
# Shared AI Container
# =========================================================

class AIContainer:
    def __init__(self):
        self.rag: Optional[BakeryExpertRAG] = None
        self.loaded: bool = False
        self.load_error: Optional[str] = None

    def load(self):
        if self.loaded and self.rag is not None:
            return

        try:
            dessert_path = os.getenv("DESSERT_PATH", "dessert_en.json")
            base_keywords_path = os.getenv("BASE_KEYWORDS_PATH", "base_keywords.json")
            vectordb_path = os.getenv("VECTORDB_PATH", "./bakery_vectordb_tuned")

            self.rag = BakeryExpertRAG(
                dessert_path=dessert_path,
                base_keywords_path=base_keywords_path,
                vectordb_path=vectordb_path,
            )

            self.loaded = True
            self.load_error = None
            print("✅ BakeryExpertRAG 로딩 완료")

        except Exception as e:
            self.rag = None
            self.loaded = False
            self.load_error = str(e)
            print("❌ BakeryExpertRAG 로딩 실패")
            traceback.print_exc()
            raise


container = AIContainer()


# =========================================================
# Chatbot Service
# =========================================================

class ChatbotService:
    def __init__(self, shared_container: AIContainer):
        self.container = shared_container

    def answer(
        self,
        message: str,
        keyword: Optional[Union[str, KeywordPayload]] = None,
    ) -> Dict[str, Any]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError("AI 모델이 아직 로드되지 않았습니다.")

        try:
            normalized_keyword = normalize_keyword_input(keyword)

            print("\n========== [CHATBOT REQUEST] ==========")
            print(f"message: {message}")
            print(f"keyword: {normalized_keyword}")
            print("=======================================\n")

            result = self.container.rag.answer_query(
                query=message,
                keyword=normalized_keyword,
            )

            if result is None:
                answer = "추천 결과를 생성하지 못했습니다."
                final_query = None
            elif isinstance(result, dict):
                answer = str(result.get("answer", "추천 결과를 생성하지 못했습니다."))
                final_query = result.get("final_query")
            else:
                answer = str(result)
                final_query = None

            return {
                "answer": answer,
                "normalized_keyword": normalized_keyword,
                "final_query": final_query,
            }

        except Exception as e:
            print("❌ answer_query 실행 실패")
            traceback.print_exc()
            raise RuntimeError(f"answer_query 실행 중 오류: {e}") from e


# =========================================================
# Vector DB Service
# =========================================================

class VectorDBService:
    def __init__(self, shared_container: AIContainer):
        self.container = shared_container

    def upload(self, request: VectorDBUploadRequest) -> Dict[str, Any]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError("AI 모델이 아직 로드되지 않았습니다.")

        rag = self.container.rag

        if rag.embedding_client is None:
            raise RuntimeError("임베딩 클라이언트가 초기화되지 않았습니다. GMS_KEY를 확인해 주세요.")

        if rag.chroma_client is None:
            raise RuntimeError("ChromaDB 클라이언트가 초기화되지 않았습니다.")

        try:
            ids = [item.id for item in request.items]
            documents = [item.document for item in request.items]
            metadatas = [item.metadata or {} for item in request.items]

            print("\n========== [VECTOR DB UPLOAD REQUEST] ==========")
            print(f"collection_name: {request.collection_name}")
            print(f"item_count: {len(request.items)}")
            print("===============================================\n")

            embeddings = rag.embedding_client.embed_documents(documents)

            collection = rag.chroma_client.get_or_create_collection(
                name=request.collection_name,
                metadata={"hnsw:space": "cosine"},
            )

            collection.upsert(
                ids=ids,
                documents=documents,
                metadatas=metadatas,
                embeddings=embeddings,
            )

            return {
                "collection_name": request.collection_name,
                "uploaded_count": len(ids),
            }

        except Exception as e:
            print("❌ 벡터DB 업로드 실패")
            traceback.print_exc()
            raise RuntimeError(f"벡터DB 업로드 중 오류: {e}") from e


chatbot_service = ChatbotService(container)
vectordb_service = VectorDBService(container)


# =========================================================
# FastAPI lifespan
# =========================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("🚀 FastAPI 서버 시작 - AI 모델 로딩 시도")
    try:
        container.load()
    except Exception:
        print("⚠️ 서버는 실행되지만 AI 모델 로딩에는 실패했습니다.")
    yield
    print("🛑 FastAPI 서버 종료")


app = FastAPI(
    title="EVENOVEN AI Server",
    description="BakeryExpertRAG 기반 FastAPI AI 서버",
    version="1.3.0",
    lifespan=lifespan,
)


# =========================================================
# Routes
# =========================================================

@app.get("/", tags=["Root"])
def root() -> Dict[str, Any]:
    return {
        "success": True,
        "message": "EVENOVEN AI Server is running",
        "endpoints": {
            "health": "/health",
            "chatbot": "/api/v1/ai/chatbot",
            "vectordb_upload": "/api/v1/ai/vectordb/upload",
        },
    }


@app.get("/health", response_model=HealthResponse, tags=["Health"])
def health() -> HealthResponse:
    dessert_path = os.getenv("DESSERT_PATH", "dessert_en.json")
    base_keywords_path = os.getenv("BASE_KEYWORDS_PATH", "base_keywords.json")
    vectordb_path = os.getenv("VECTORDB_PATH", "./bakery_vectordb_tuned")

    return HealthResponse(
        success=True,
        status="ok" if container.loaded else "degraded",
        model_loaded=container.loaded,
        dessert_path=dessert_path,
        base_keywords_path=base_keywords_path,
        vectordb_path=vectordb_path,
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

    try:
        result = chatbot_service.answer(
            message=req.message.strip(),
            keyword=req.keyword,
        )

        return ChatResponse(
            success=True,
            session_id=req.session_id,
            user_id=req.user_id,
            answer=result["answer"],
            normalized_keyword=result["normalized_keyword"],
            final_query=result.get("final_query"),
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/ai/vectordb/upload", response_model=VectorDBUploadResponse, tags=["VectorDB"])
def upload_vectordb(req: VectorDBUploadRequest) -> VectorDBUploadResponse:
    if not req.collection_name.strip():
        raise HTTPException(status_code=400, detail="collection_name 값이 비어 있습니다.")

    if not req.items:
        raise HTTPException(status_code=400, detail="업로드할 items가 비어 있습니다.")

    if not container.loaded or container.rag is None:
        raise HTTPException(
            status_code=503,
            detail=f"AI 모델이 로드되지 않았습니다. load_error={container.load_error}",
        )

    try:
        result = vectordb_service.upload(req)

        return VectorDBUploadResponse(
            success=True,
            collection_name=result["collection_name"],
            uploaded_count=result["uploaded_count"],
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================================================
# Local run
# =========================================================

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