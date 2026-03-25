import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional

from bakery_rag_chatbot import BakeryExpertRAG
from schemas_api import ChatRequest, ChatResponse

logger = logging.getLogger("evenoven.ai.chatbot_service")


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
                collection_name=os.getenv("VECTORDB_COLLECTION_NAME", "bakery_collection"),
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

        if "recommendedBakeries" not in result:
            result["recommendedBakeries"] = []

        if "search_queries" not in result:
            result["search_queries"] = []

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
    return ChatResponse(
        success=True,
        session_id=req.session_id,
        answer=result.get("answer", ""),
        normalized_keyword=result.get("normalized_keyword", {}),
        short_memory=result.get("short_memory"),
        answer_summary=result.get("answer_summary"),
        final_query=result.get("final_query"),
        search_queries=result.get("search_queries", []),
        recommendedBakeries=result.get("recommendedBakeries", []),
    )