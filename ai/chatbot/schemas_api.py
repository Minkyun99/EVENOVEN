from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field


class KeywordPayload(BaseModel):
    region: Optional[str] = Field(default=None, description="지역")
    district: Optional[str] = Field(default=None, description="구/군")
    startDate: Optional[str] = Field(default=None, description="여행 시작일 YYYY-MM-DD")
    endDate: Optional[str] = Field(default=None, description="여행 종료일 YYYY-MM-DD")
    keywords: List[str] = Field(default_factory=list, description="사용자 선택 키워드 목록")
    transport: Optional[str] = Field(default=None, description="이동 수단")
    raw_text: Optional[str] = Field(default=None, description="자연어 keyword 원문")


class ChatRequest(BaseModel):
    message: str = Field(..., description="사용자 질문")
    user_id: Optional[str] = Field(default=None, description="사용자 ID")
    session_id: Optional[str] = Field(default=None, description="세션 ID")
    short_memory: Optional[str] = Field(default=None, description="이전 압축 메모리")
    keyword: Optional[Union[str, KeywordPayload, Dict[str, Any]]] = Field(
        default=None,
        description="자연어 또는 구조화 keyword",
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
    search_queries: List[str] = Field(default_factory=list)

    # ── 추천 빵집 ────────────────────────────────────────────────────────────
    # flat 배열: 프론트가 직접 순회하거나 tripDayIndex로 직접 필터링할 때 사용
    recommendedBakeries: List[Dict[str, Any]] = Field(default_factory=list)

    # 일자별 그룹 배열: 당일/1박/2박 일정 UI 렌더링에 바로 사용
    # 구조: [
    #   { "day": 1, "date": "2026-03-28", "bakeries": [...] },
    #   { "day": 2, "date": "2026-03-29", "bakeries": [...] },
    # ]
    dailySchedules: List[Dict[str, Any]] = Field(default_factory=list)

    # 총 여행 일수 (1=당일, 2=1박2일, 3=2박3일 등)
    tripDays: int = 1

    model: str = "evenoven-chromadb-rag"
    source: str = "fastapi-ai-server"
    error: Optional[str] = None


class VectorDBDocument(BaseModel):
    id: str
    document: str
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)


class VectorDBUploadRequest(BaseModel):
    items: List[VectorDBDocument]


class VectorDBUploadResponse(BaseModel):
    success: bool
    uploaded_count: int
    source: str = "fastapi-ai-server"
    error: Optional[str] = None


class ConfigReloadResponse(BaseModel):
    success: bool
    bakery_count: int
    base_keyword_count: int
    source: str = "fastapi-ai-server"
    error: Optional[str] = None


class HealthResponse(BaseModel):
    success: bool
    status: str
    model_loaded: bool
    vectordb_backend: str
    startup_sync_enabled: bool = False
    startup_sync_ok: bool = False
    startup_sync_error: Optional[str] = None