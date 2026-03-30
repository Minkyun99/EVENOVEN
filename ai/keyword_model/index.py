from pathlib import Path
from typing import Optional

import json
import psycopg2
from fastapi import FastAPI
from pydantic import BaseModel

from scripts.model3 import (
    setup_logger,
    load_alias_keywords,
    load_keyword_config,
    load_trained_model_for_inference,
    predict_keywords_for_texts,
)

app = FastAPI()
logger = setup_logger()


class KeywordUpdateRequest(BaseModel):
    userId: int


class KeywordUpdateResponse(BaseModel):
    code: int
    error: Optional[str] = None


BASE_DIR = Path(__file__).resolve().parent

KEYWORD_DIR = BASE_DIR / "artifacts" / "keywords"
MODEL_DIR = BASE_DIR / "models" / "production"

BASE_KW_PATH = KEYWORD_DIR / "base_keywords.json"
NEW_KW_PATH = KEYWORD_DIR / "new_keyword.json"
ALIAS_KW_PATH = KEYWORD_DIR / "alias_keywords.json"
CHECKPOINT_PATH = MODEL_DIR / "keyword_model.pth"


def validate_required_files() -> None:
    missing = []

    if not BASE_KW_PATH.exists():
        missing.append(f"BASE_KW_PATH not found: {BASE_KW_PATH}")

    if not NEW_KW_PATH.exists():
        missing.append(f"NEW_KW_PATH not found: {NEW_KW_PATH}")

    if not CHECKPOINT_PATH.exists():
        missing.append(f"CHECKPOINT_PATH not found: {CHECKPOINT_PATH}")

    if missing:
        raise FileNotFoundError(" | ".join(missing))


validate_required_files()

logger.info("BASE_KW_PATH=%s", BASE_KW_PATH)
logger.info("NEW_KW_PATH=%s", NEW_KW_PATH)
logger.info("ALIAS_KW_PATH=%s", ALIAS_KW_PATH)
logger.info("CHECKPOINT_PATH=%s", CHECKPOINT_PATH)

alias_to_canonical, alias_canonical_to_category, _, _ = load_alias_keywords(
    str(ALIAS_KW_PATH), logger
)

kw_by_cat, label_list_all, _, _, kw2cat_all, _ = load_keyword_config(
    str(BASE_KW_PATH),
    str(NEW_KW_PATH),
    logger,
    alias_to_canonical=alias_to_canonical,
    alias_canonical_to_category=alias_canonical_to_category,
)

model, tokenizer, label_list_ckpt, kw2cat_ckpt = load_trained_model_for_inference(
    str(CHECKPOINT_PATH),
    logger,
)


def get_conn():
    return psycopg2.connect(
        host="127.0.0.1",
        port=15432,
        dbname="evenoven",
        user="minkyung",
        password="1234",
    )


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "base_keywords": str(BASE_KW_PATH),
        "new_keywords": str(NEW_KW_PATH),
        "alias_keywords": str(ALIAS_KW_PATH),
        "checkpoint": str(CHECKPOINT_PATH),
    }


@app.post("/api/v1/ai/keyword_update", response_model=KeywordUpdateResponse)
def keyword_update(req: KeywordUpdateRequest):
    conn = None
    try:
        conn = get_conn()

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, long_memory_summary
                FROM users
                WHERE id = %s
                """,
                (req.userId,),
            )
            row = cur.fetchone()

            if not row:
                logger.warning("사용자 없음: userId=%s", req.userId)
                return {"code": 404, "error": None}

            user_id, long_memory_summary = row

            if not long_memory_summary or not str(long_memory_summary).strip():
                logger.warning("long_memory_summary 없음: userId=%s", user_id)
                return {"code": 404, "error": None}

            result = predict_keywords_for_texts(
                texts=[str(long_memory_summary)],
                model=model,
                tokenizer=tokenizer,
                label_list=label_list_ckpt,
                kw_by_cat=kw_by_cat,
                kw2cat=kw2cat_ckpt,
                place_profile=None,
                alias_to_canonical=alias_to_canonical,
            )

            extracted_keywords = result.get("final_keywords", [])
            logger.info("keyword 추출 완료 userId=%s keywords=%s", user_id, extracted_keywords)

            cur.execute(
                """
                UPDATE users
                SET preference_keywords = %s
                WHERE id = %s
                """,
                (json.dumps(extracted_keywords, ensure_ascii=False), user_id),
            )

            conn.commit()
            logger.info("preference_keywords 업데이트 완료 userId=%s", user_id)

            return {"code": 200, "error": None}

    except Exception as e:
        logger.exception("keyword_update 처리 중 오류 발생")
        if conn:
            conn.rollback()
        return {"code": 404, "error": str(e)}

    finally:
        if conn:
            conn.close()