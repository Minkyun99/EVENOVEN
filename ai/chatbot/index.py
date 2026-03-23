# index.py
import os
import traceback
import threading
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Union

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from bakery_rag_chatbot import BakeryExpertRAG
from location_module import extract_location_from_query
from ranking_module import extract_menu_keywords
from time_module import parse_date_time_from_query


# =========================================================
# Keyword Schema
# =========================================================

class KeywordPayload(BaseModel):
    region: Optional[str] = Field(default=None, description="지역")
    district: Optional[str] = Field(default=None, description="구/군")
    startDate: Optional[str] = Field(default=None, description="여행 시작일 YYYY-MM-DD")
    endDate: Optional[str] = Field(default=None, description="여행 종료일 YYYY-MM-DD")
    keywords: List[str] = Field(default_factory=list, description="사용자 선택 키워드 목록")
    transport: Optional[str] = Field(default=None, description="이동 수단")


# =========================================================
# Chatbot Request / Response Schema
# =========================================================

class ChatRequest(BaseModel):
    message: str = Field(..., description="사용자 질문")
    user_id: Optional[str] = Field(default=None, description="사용자 ID")
    session_id: Optional[str] = Field(default=None, description="세션 ID")
    short_memory: Optional[str] = Field(default=None, description="백엔드가 전달한 이전 압축 메모리")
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
    answer_summary: Optional[str] = None
    short_memory: Optional[str] = None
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
# Session Memory Store
# =========================================================

class SessionMemoryStore:
    """
    로컬 프로세스 메모리 저장소.
    운영에서는 Redis/DB를 source of truth로 쓰고,
    이 저장소는 테스트/보조 fallback 용도로만 사용하는 것이 안전합니다.
    """

    def __init__(self, max_sessions: int = 2000):
        self.max_sessions = max_sessions
        self._lock = threading.Lock()
        self._store: "OrderedDict[str, str]" = OrderedDict()

    def get(self, session_id: Optional[str]) -> Optional[str]:
        if not session_id:
            return None

        with self._lock:
            value = self._store.get(session_id)
            if value is not None:
                self._store.move_to_end(session_id)
            return value

    def set(self, session_id: Optional[str], memory: Optional[str]) -> None:
        if not session_id or not memory:
            return

        with self._lock:
            self._store[session_id] = memory
            self._store.move_to_end(session_id)

            while len(self._store) > self.max_sessions:
                self._store.popitem(last=False)

    def delete(self, session_id: Optional[str]) -> None:
        if not session_id:
            return

        with self._lock:
            self._store.pop(session_id, None)


session_memory_store = SessionMemoryStore(max_sessions=2000)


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
        normalized["region"] = keyword.region.strip() if keyword.region else None
        normalized["district"] = keyword.district.strip() if keyword.district else None
        normalized["startDate"] = keyword.startDate.strip() if keyword.startDate else None
        normalized["endDate"] = keyword.endDate.strip() if keyword.endDate else None
        normalized["keywords"] = [
            str(k).strip() for k in (keyword.keywords or []) if str(k).strip()
        ]
        normalized["transport"] = keyword.transport.strip() if keyword.transport else None
        return normalized

    return normalized


# =========================================================
# Query Merge Helpers
# =========================================================

def _has_structured_schedule(dt_constraint: Any) -> bool:
    if dt_constraint is None:
        return False

    return bool(
        getattr(dt_constraint, "has_date_range", False)
        or getattr(dt_constraint, "start_time", None) is not None
        or getattr(dt_constraint, "end_time", None) is not None
        or getattr(dt_constraint, "start_date", None) is not None
        or getattr(dt_constraint, "end_date", None) is not None
    )


def _normalize_transport_label(value: Optional[str]) -> Optional[str]:
    if not value:
        return None

    raw = value.strip()
    if not raw:
        return None

    lowered = raw.lower()

    mapping = {
        "도보": "도보",
        "걸어서": "도보",
        "걷기": "도보",
        "walk": "도보",

        "지하철": "지하철",
        "전철": "지하철",
        "subway": "지하철",

        "버스": "버스",
        "bus": "버스",

        "대중교통": "대중교통",
        "public": "대중교통",
        "publictransport": "대중교통",
        "transit": "대중교통",

        "자차": "자차",
        "자동차": "자차",
        "차": "자차",
        "운전": "자차",
        "car": "자차",
        "drive": "자차",
    }

    return mapping.get(lowered, mapping.get(raw, raw))


def _message_has_explicit_transport(message: str) -> bool:
    compact = (message or "").replace(" ", "")
    transport_tokens = [
        "도보", "걸어서", "걷기",
        "지하철", "전철",
        "버스", "대중교통",
        "자차", "자동차", "운전", "차로",
    ]
    return any(token in compact for token in transport_tokens)


def _message_has_explicit_location(message: str) -> bool:
    if not message.strip():
        return False

    try:
        loc_filter, _ = extract_location_from_query(message)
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
    except Exception:
        return False


def _keyword_fallback_parts(
    normalized_keyword: Dict[str, Any],
    message: str,
    menu_keyword_set: set,
) -> List[str]:
    parts: List[str] = []

    has_message_location = _message_has_explicit_location(message)

    try:
        dt_constraint = parse_date_time_from_query(message)
    except Exception:
        dt_constraint = None

    has_message_schedule = _has_structured_schedule(dt_constraint)
    has_message_transport = _message_has_explicit_transport(message)

    try:
        msg_menu_keywords = extract_menu_keywords(message, menu_keyword_set)
    except Exception:
        msg_menu_keywords = []

    raw_text = normalized_keyword.get("raw_text")
    if raw_text:
        parts.append(raw_text)

    if not has_message_location:
        region = normalized_keyword.get("region")
        district = normalized_keyword.get("district")

        if region and district:
            parts.append(f"{region} {district} 쪽으로")
        elif district:
            parts.append(f"{district} 쪽으로")
        elif region:
            parts.append(f"{region} 쪽으로")

    if not has_message_schedule:
        start_date = normalized_keyword.get("startDate")
        end_date = normalized_keyword.get("endDate")

        if start_date and end_date:
            if start_date == end_date:
                parts.append(f"{start_date}에 갈 예정이야")
            else:
                parts.append(f"{start_date}부터 {end_date}까지 갈 예정이야")
        elif start_date:
            parts.append(f"{start_date}에 갈 예정이야")
        elif end_date:
            parts.append(f"{end_date}까지 일정이 있어")

    if not has_message_transport:
        transport = _normalize_transport_label(normalized_keyword.get("transport"))
        if transport:
            if transport == "도보":
                parts.append("도보로 이동할게")
            elif transport == "자차":
                parts.append("자차로 이동할게")
            else:
                parts.append(f"{transport}으로 이동할게")

    if not msg_menu_keywords:
        selected_keywords = normalized_keyword.get("keywords") or []
        if selected_keywords:
            parts.append("원하는 키워드는 " + ", ".join(selected_keywords))

    return parts


def build_effective_query(
    message: str,
    normalized_keyword: Dict[str, Any],
    menu_keyword_set: set,
) -> str:
    base_message = (message or "").strip()
    if not base_message:
        base_message = "빵집 추천해줘"

    parts = [base_message]
    parts.extend(_keyword_fallback_parts(normalized_keyword, base_message, menu_keyword_set))
    return " ".join(part.strip() for part in parts if str(part).strip()).strip()


# =========================================================
# Memory Helpers
# =========================================================

MEMORY_MAX_CHARS = 300


def _truncate_text(text: Optional[str], max_len: int) -> str:
    if not text:
        return ""
    cleaned = str(text).strip().replace("\n", " ")
    cleaned = " ".join(cleaned.split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[:max_len].rstrip() + "..."


def _compact_keyword_text(normalized_keyword: Dict[str, Any]) -> str:
    parts: List[str] = []

    region = normalized_keyword.get("region")
    district = normalized_keyword.get("district")
    start_date = normalized_keyword.get("startDate")
    end_date = normalized_keyword.get("endDate")
    transport = normalized_keyword.get("transport")
    keywords = normalized_keyword.get("keywords") or []
    raw_text = normalized_keyword.get("raw_text")

    if region:
        parts.append(f"지역={region}")
    if district:
        parts.append(f"구역={district}")
    if start_date:
        if end_date and end_date != start_date:
            parts.append(f"일정={start_date}~{end_date}")
        else:
            parts.append(f"일정={start_date}")
    elif end_date:
        parts.append(f"일정={end_date}")
    if transport:
        parts.append(f"이동수단={transport}")
    if keywords:
        parts.append("키워드=" + ",".join([str(k) for k in keywords[:5]]))
    if raw_text:
        parts.append(f"raw={_truncate_text(raw_text, 40)}")

    return "; ".join(parts)


def _build_memory_fallback(
    prev_short_memory: Optional[str],
    message: str,
    normalized_keyword: Dict[str, Any],
    answer_summary: Optional[str],
    final_query: Optional[str],
) -> str:
    prev = _truncate_text(prev_short_memory, 90)
    msg = _truncate_text(message, 60)
    kw = _truncate_text(_compact_keyword_text(normalized_keyword), 90)
    fq = _truncate_text(final_query, 80)
    ans = _truncate_text(answer_summary, 90)

    parts: List[str] = []

    if prev:
        parts.append(f"이전: {prev}")
    if msg:
        parts.append(f"요청: {msg}")
    if kw:
        parts.append(f"조건: {kw}")
    if fq:
        parts.append(f"해석: {fq}")
    if ans:
        parts.append(f"응답: {ans}")

    return _truncate_text(" | ".join(parts), MEMORY_MAX_CHARS)


def compress_long_term_memory(
    rag: Optional[BakeryExpertRAG],
    prev_short_memory: Optional[str],
    message: str,
    normalized_keyword: Dict[str, Any],
    answer_summary: Optional[str],
    final_query: Optional[str],
) -> str:
    fallback = _build_memory_fallback(
        prev_short_memory=prev_short_memory,
        message=message,
        normalized_keyword=normalized_keyword,
        answer_summary=answer_summary,
        final_query=final_query,
    )

    if rag is None:
        return fallback

    llm_client = getattr(rag, "llm_client", None)
    llm_model = (
        getattr(rag, "llm_memory_model", None)
        or getattr(rag, "llm_knowledge_model", None)
        or getattr(rag, "llm_rerank_model", None)
    )

    if llm_client is None or not llm_model:
        return fallback

    keyword_text = _compact_keyword_text(normalized_keyword)

    system_prompt = f"""
당신은 대화 장기기억 압축기입니다.
입력으로 이전 압축 메모리와 이번 턴 정보가 들어옵니다.

목표:
- 다음 턴에 필요한 사용자 선호/조건/맥락만 남깁니다.
- 위치, 일정, 이동수단, 빵 취향, 제외 조건, 방금 추천한 핵심 결과만 유지합니다.
- 장황한 설명, 동선 세부사항, 링크, 반복 문장은 제거합니다.
- 출력은 반드시 한국어 평문 한 단락입니다.
- 출력 길이는 반드시 {MEMORY_MAX_CHARS}자 이내입니다.
- JSON, 마크다운, 번호 목록을 사용하지 마세요.
""".strip()

    user_prompt = f"""
[이전 압축 메모리]
{prev_short_memory or "(없음)"}

[이번 사용자 message]
{message}

[이번 선택 keyword]
{keyword_text or "(없음)"}

[이번 최종 해석 질의]
{final_query or "(없음)"}

[이번 답변 요약]
{answer_summary or "(없음)"}

위 정보를 합쳐 다음 턴에서 참고할 장기기억 메모리 한 단락만 작성하세요.
반드시 {MEMORY_MAX_CHARS}자 이내로 압축하세요.
""".strip()

    try:
        resp = llm_client.chat.completions.create(
            model=llm_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=220,
        )
        memory_text = (resp.choices[0].message.content or "").strip()
        if not memory_text:
            return fallback
        return _truncate_text(memory_text, MEMORY_MAX_CHARS)
    except Exception as e:
        print(f"⚠️ short_memory LLM 압축 실패, fallback 사용: {e}")
        return fallback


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

    def _resolve_previous_memory(
        self,
        session_id: Optional[str],
        request_short_memory: Optional[str],
    ) -> Optional[str]:
        # 1순위: 백엔드가 준 short_memory
        if request_short_memory and request_short_memory.strip():
            return request_short_memory.strip()

        # 2순위: 서버 내부 session store
        saved = session_memory_store.get(session_id)
        if saved and saved.strip():
            return saved.strip()

        return None

    def answer(
        self,
        message: str,
        keyword: Optional[Union[str, KeywordPayload]] = None,
        session_id: Optional[str] = None,
        prev_short_memory: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError("AI 모델이 아직 로드되지 않았습니다.")

        try:
            normalized_keyword = normalize_keyword_input(keyword)
            resolved_prev_memory = self._resolve_previous_memory(
                session_id=session_id,
                request_short_memory=prev_short_memory,
            )

            menu_keyword_set = getattr(self.container.rag, "menu_keywords_set", set()) or set()
            effective_query = build_effective_query(
                message=message,
                normalized_keyword=normalized_keyword,
                menu_keyword_set=menu_keyword_set,
            )

            menu_keyword_set = getattr(self.container.rag, "menu_keywords_set", set()) or set()
            effective_query = build_effective_query(
                message=message,
                normalized_keyword=normalized_keyword,
                menu_keyword_set=menu_keyword_set,
            )

            print("\n========== [CHATBOT REQUEST] ==========")
            print(f"session_id: {session_id}")
            print(f"message: {message}")
            print(f"keyword: {normalized_keyword}")
            print(f"prev_short_memory: {_truncate_text(resolved_prev_memory, 150)}")
            print(f"effective_query: {effective_query}")
            print("=======================================\n")

            result = self.container.rag.answer_query(
                query=effective_query,
                keyword=normalized_keyword,
            )

            if result is None:
                answer = "추천 결과를 생성하지 못했습니다."
                final_query = effective_query
                answer_summary = "추천 결과 생성에 실패했습니다."
            elif isinstance(result, dict):
                answer = str(result.get("answer", "추천 결과를 생성하지 못했습니다."))
                final_query = result.get("final_query") or effective_query
                answer_summary = result.get("answer_summary") or _truncate_text(answer, 120)
            else:
                answer = str(result)
                final_query = effective_query
                answer_summary = _truncate_text(answer, 120)

            short_memory = compress_long_term_memory(
                rag=self.container.rag,
                prev_short_memory=resolved_prev_memory,
                message=message,
                normalized_keyword=normalized_keyword,
                answer_summary=answer_summary,
                final_query=final_query,
            )

            # session 기반 누적 저장
            session_memory_store.set(session_id, short_memory)

            return {
                "answer": answer,
                "normalized_keyword": normalized_keyword,
                "final_query": final_query,
                "answer_summary": answer_summary,
                "short_memory": short_memory,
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
    version="1.5.0",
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
            session_id=req.session_id,
            prev_short_memory=req.short_memory,
        )

        return ChatResponse(
            success=True,
            session_id=req.session_id,
            user_id=req.user_id,
            answer=result["answer"],
            normalized_keyword=result["normalized_keyword"],
            final_query=result.get("final_query"),
            answer_summary=result.get("answer_summary"),
            short_memory=result.get("short_memory"),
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