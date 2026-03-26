from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, ConfigDict


class KeywordRequest(BaseModel):
    region: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    startDate: Optional[str] = None
    endDate: Optional[str] = None
    keywords: List[str] = Field(default_factory=list)
    transport: Optional[str] = None
    raw_text: Optional[str] = None


class RecommendedBakeryItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: Optional[str] = None

    bakeryId: Optional[str] = None
    bakery_id: Optional[str] = None

    name: Optional[str] = None
    slug: Optional[str] = None

    city: Optional[str] = None
    district: Optional[str] = None
    dong: Optional[str] = None
    region: Optional[str] = None

    address: Optional[str] = None
    roadAddress: Optional[str] = None
    road_address: Optional[str] = None
    jibunAddress: Optional[str] = None
    jibun_address: Optional[str] = None

    latitude: Optional[float] = None
    longitude: Optional[float] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    lng: Optional[float] = None

    rating: Optional[float] = None
    reviewCount: Optional[int] = None
    review_count: Optional[int] = None
    popularityScore: Optional[float] = None
    popularity_score: Optional[float] = None

    routeOrder: Optional[int] = None
    route_order: Optional[int] = None
    arrivalTime: Optional[str] = None
    arrival_time: Optional[str] = None
    nextDepartureTime: Optional[str] = None
    next_departure_time: Optional[str] = None

    waitingPrediction: Optional[int] = None
    waiting_prediction: Optional[int] = None
    waitMinutes: Optional[int] = None
    wait_minutes: Optional[int] = None
    stayMinutes: Optional[int] = None
    stay_minutes: Optional[int] = None

    stationName: Optional[str] = None
    station_name: Optional[str] = None
    stationWalkMinutes: Optional[int] = None
    station_walk_minutes: Optional[int] = None
    transferCount: Optional[int] = None
    transfer_count: Optional[int] = None

    transportMode: Optional[str] = None
    transport_mode: Optional[str] = None
    kakaoMapUrl: Optional[str] = None
    kakao_map_url: Optional[str] = None

    keywords: List[str] = Field(default_factory=list)


class ChatRequest(BaseModel):
    session_id: str
    message: str
    user_id: Optional[str] = None
    short_memory: Optional[str] = None
    keyword: Optional[KeywordRequest] = None


class ChatResponse(BaseModel):
    success: bool = True
    session_id: str
    answer: str

    normalized_keyword: Dict[str, Any] = Field(default_factory=dict)
    short_memory: Optional[str] = None
    answer_summary: Optional[str] = None
    final_query: Optional[str] = None
    search_queries: List[str] = Field(default_factory=list)

    recommendedBakeries: List[RecommendedBakeryItem] = Field(default_factory=list)


class HealthResponse(BaseModel):
    success: bool
    status: str
    model_loaded: bool
    vectordb_backend: str
    startup_sync_enabled: bool
    startup_sync_ok: bool
    startup_sync_error: Optional[str] = None


class VectorDBUploadItem(BaseModel):
    id: Optional[str] = None
    bakery_id: Optional[str] = None
    batch_id: Optional[str] = None
    name: Optional[str] = None
    region: Optional[str] = None
    district: Optional[str] = None
    dong: Optional[str] = None
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    document: str
    metadata: Dict[str, Any] = Field(default_factory=dict)


class VectorDBUploadRequest(BaseModel):
    items: List[VectorDBUploadItem] = Field(default_factory=list)


class VectorDBUploadResponse(BaseModel):
    success: bool
    uploaded_count: int


class ConfigReloadResponse(BaseModel):
    success: bool
    bakery_count: int
    base_keyword_count: int