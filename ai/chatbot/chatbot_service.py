import logging
import threading
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Union

from bakery_rag_chatbot import BakeryExpertRAG
from schemas_api import ChatRequest, ChatResponse, KeywordPayload, VectorDBUploadRequest

logger = logging.getLogger("evenoven.ai.chatbot_service")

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

    if normalized_keyword.get("region"):
        parts.append(f"지역={normalized_keyword['region']}")
    if normalized_keyword.get("district"):
        parts.append(f"구역={normalized_keyword['district']}")
    if normalized_keyword.get("startDate"):
        if normalized_keyword.get("endDate") and normalized_keyword["endDate"] != normalized_keyword["startDate"]:
            parts.append(f"일정={normalized_keyword['startDate']}~{normalized_keyword['endDate']}")
        else:
            parts.append(f"일정={normalized_keyword['startDate']}")
    elif normalized_keyword.get("endDate"):
        parts.append(f"일정={normalized_keyword['endDate']}")
    if normalized_keyword.get("transport"):
        parts.append(f"이동수단={normalized_keyword['transport']}")
    if normalized_keyword.get("keywords"):
        parts.append("키워드=" + ",".join([str(k) for k in normalized_keyword["keywords"][:5]]))
    if normalized_keyword.get("raw_text"):
        parts.append(f"raw={_truncate_text(normalized_keyword['raw_text'], 40)}")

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
    llm_model = getattr(rag, "llm_memory_model", None) or getattr(rag, "llm_answer_model", None)

    if llm_client is None or not llm_model:
        return fallback

    keyword_text = _compact_keyword_text(normalized_keyword)

    system_prompt = f"""
당신은 대화 장기기억 압축기입니다.
다음 턴에 필요한 사용자 선호와 조건만 남깁니다.
출력은 한국어 평문 한 단락이어야 하며 {MEMORY_MAX_CHARS}자 이내입니다.
""".strip()

    user_prompt = f"""
[이전 메모리]
{prev_short_memory or "(없음)"}

[이번 요청]
{message}

[이번 keyword]
{keyword_text or "(없음)"}

[최종 질의]
{final_query or "(없음)"}

[답변 요약]
{answer_summary or "(없음)"}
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
        return _truncate_text(memory_text or fallback, MEMORY_MAX_CHARS)
    except Exception:
        logger.warning("compress_long_term_memory failed. fallback memory is used.", exc_info=True)
        return fallback


class SessionMemoryStore:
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


session_memory_store = SessionMemoryStore(max_sessions=2000)


class AIContainer:
    def __init__(self):
        self.rag: Optional[BakeryExpertRAG] = None
        self.loaded: bool = False
        self.load_error: Optional[str] = None

    def load(self):
        if self.loaded and self.rag is not None:
            logger.info("AIContainer.load skipped: already loaded")
            return

        try:
            self.rag = BakeryExpertRAG()
            self.loaded = True
            self.load_error = None
            logger.info("✅ BakeryExpertRAG 로딩 완료")
        except Exception as e:
            self.rag = None
            self.loaded = False
            self.load_error = str(e)
            logger.exception("❌ BakeryExpertRAG 로딩 실패")
            raise


def normalize_keyword_input(keyword: Optional[Union[str, KeywordPayload, Dict[str, Any]]]) -> Dict[str, Any]:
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
        normalized["raw_text"] = keyword.strip() or None
        return normalized

    if isinstance(keyword, KeywordPayload):
        payload = keyword.model_dump()
    elif isinstance(keyword, dict):
        payload = keyword
    else:
        try:
            payload = keyword.model_dump()
        except Exception:
            payload = {}

    normalized["region"] = str(payload.get("region") or "").strip() or None
    normalized["district"] = str(payload.get("district") or "").strip() or None
    normalized["startDate"] = str(payload.get("startDate") or "").strip() or None
    normalized["endDate"] = str(payload.get("endDate") or "").strip() or None
    normalized["transport"] = str(payload.get("transport") or "").strip() or None
    normalized["raw_text"] = str(payload.get("raw_text") or "").strip() or None

    raw_keywords = payload.get("keywords") or []
    if isinstance(raw_keywords, list):
        normalized["keywords"] = [str(k).strip() for k in raw_keywords if str(k).strip()]

    return normalized


class ChatbotService:
    def __init__(self, shared_container: AIContainer):
        self.container = shared_container

    def _resolve_previous_memory(
        self,
        session_id: Optional[str],
        request_short_memory: Optional[str],
    ) -> Optional[str]:
        if request_short_memory and request_short_memory.strip():
            return request_short_memory.strip()

        saved = session_memory_store.get(session_id)
        if saved and saved.strip():
            return saved.strip()

        return None

    def answer(
        self,
        message: str,
        keyword: Optional[Union[str, KeywordPayload, Dict[str, Any]]] = None,
        session_id: Optional[str] = None,
        prev_short_memory: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError("AI 모델이 아직 로드되지 않았습니다.")

        normalized_keyword = normalize_keyword_input(keyword)
        resolved_prev_memory = self._resolve_previous_memory(
            session_id=session_id,
            request_short_memory=prev_short_memory,
        )

        logger.info("========== [CHATBOT REQUEST] ==========")
        logger.info("user_id=%s", user_id)
        logger.info("session_id=%s", session_id)
        logger.info("message=%s", message)
        logger.info("keyword=%s", normalized_keyword)
        logger.info("prev_short_memory=%s", _truncate_text(resolved_prev_memory, 150))
        logger.info("=======================================")

        result = self.container.rag.answer_query(
            message=message,
            keyword=normalized_keyword,
        )

        if result is None:
            raise ValueError("container.rag.answer_query returned None")
        if not isinstance(result, dict):
            raise TypeError(f"container.rag.answer_query must return dict, got {type(result)}")

        answer = str(result.get("answer", "추천 결과를 생성하지 못했습니다."))
        final_query = result.get("final_query") or message
        answer_summary = result.get("answer_summary") or _truncate_text(answer, 120)

        resolved_normalized_keyword = result.get("normalized_keyword", normalized_keyword)

        logger.info("resolved_normalized_keyword=%s", resolved_normalized_keyword)

        short_memory = compress_long_term_memory(
            rag=self.container.rag,  # ← container → self.container 로 수정
            prev_short_memory=resolved_prev_memory,
            message=message,
            normalized_keyword=resolved_normalized_keyword,
            answer_summary=answer_summary,
            final_query=final_query,
        )

        session_memory_store.set(session_id, short_memory)

        response_payload = {
            "answer": answer,
            "normalized_keyword": resolved_normalized_keyword,
            "final_query": final_query,
            "answer_summary": answer_summary,
            "short_memory": short_memory,
        }

        logger.info("chatbot response payload keys=%s", list(response_payload.keys()))
        logger.debug("chatbot response payload=%r", response_payload)

        return response_payload

class VectorDBService:
    def __init__(self, shared_container: AIContainer):
        self.container = shared_container

    def upload(self, request: VectorDBUploadRequest) -> Dict[str, Any]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError("AI 모델이 아직 로드되지 않았습니다.")

        uploaded_count = self.container.rag.upsert_documents(
            items=[
                {
                    "id": item.id,
                    "document": item.document,
                    "metadata": item.metadata or {},
                }
                for item in request.items
            ]
        )
        return {"uploaded_count": uploaded_count}


class ConfigService:
    def __init__(self, shared_container: AIContainer):
        self.container = shared_container

    def reload_sources(self) -> Dict[str, int]:
        if not self.container.loaded or self.container.rag is None:
            raise RuntimeError("AI 모델이 아직 로드되지 않았습니다.")

        base_keyword_count = self.container.rag.reload_base_keywords_from_source()
        bakery_count = self.container.rag.reload_bakeries_from_source()

        return {
            "base_keyword_count": base_keyword_count,
            "bakery_count": bakery_count,
        }


def create_chat_response(req: ChatRequest, result: Dict[str, Any]) -> ChatResponse:
    required_keys = ["answer", "normalized_keyword"]
    missing = [k for k in required_keys if k not in result]
    if missing:
        raise KeyError(f"Missing keys in chatbot_service.answer result: {missing}")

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