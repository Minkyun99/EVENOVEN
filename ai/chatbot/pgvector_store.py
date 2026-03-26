import json
import logging
from typing import Any, Dict, List, Optional, Set

import psycopg
from psycopg import sql
from pgvector.psycopg import register_vector

from pgvector_config import PGVectorConfig

logger = logging.getLogger("evenoven.ai.pgvector_store")


class PGVectorStore:
    def __init__(self, config: PGVectorConfig):
        self.config = config
        self._conn: Optional[psycopg.Connection] = None

    # =========================================================
    # Connection
    # =========================================================

    def get_conn(self) -> psycopg.Connection:
        if self._conn is not None and not self._conn.closed:
            return self._conn

        self._conn = psycopg.connect(
            host=self.config.host,
            port=self.config.port,
            dbname=self.config.db,
            user=self.config.user,
            password=self.config.password,
            autocommit=False,
            connect_timeout=self.config.connect_timeout,
        )
        register_vector(self._conn)

        logger.info(
            "pgvector connected | host=%s | port=%s | db=%s | user=%s | table=%s",
            self.config.host,
            self.config.port,
            self.config.db,
            self.config.user,
            self.config.table,
        )
        return self._conn

    def close(self) -> None:
        if self._conn is not None and not self._conn.closed:
            self._conn.close()
            logger.info("pgvector connection closed")

    def _rollback_safely(self) -> None:
        try:
            conn = self.get_conn()
            if not conn.closed:
                conn.rollback()
        except Exception:
            logger.warning("pgvector rollback failed", exc_info=True)

    # =========================================================
    # Schema / Extension
    # =========================================================

    def ensure_extension(self) -> None:
        conn = self.get_conn()

        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT 1
                    FROM pg_extension
                    WHERE extname = 'vector'
                    """
                )
                exists = cur.fetchone() is not None

                if exists:
                    conn.commit()
                    logger.info("pgvector extension already exists")
                    return

                cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            conn.commit()
            logger.info("pgvector extension created")
        except Exception:
            self._rollback_safely()
            logger.exception("failed to ensure pgvector extension")
            raise

    # =========================================================
    # Reads
    # =========================================================

    def load_bakeries(self) -> List[Dict[str, Any]]:
        conn = self.get_conn()
        query = sql.SQL(
            """
            SELECT id, document, metadata
            FROM public.{table}
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.execute(query)
                rows = cur.fetchall()
            conn.commit()
        except Exception:
            self._rollback_safely()
            logger.exception("failed to read pgvector table")
            return []

        bakeries: List[Dict[str, Any]] = []
        for doc_id, doc, meta in rows:
            bakery = self._parse_bakery_document(doc, meta)
            bakery["_doc_id"] = doc_id
            bakeries.append(bakery)

        return bakeries

    def fetch_existing_ids(self, ids: List[str]) -> Set[str]:
        if not ids:
            return set()

        conn = self.get_conn()
        query = sql.SQL(
            """
            SELECT id
            FROM public.{table}
            WHERE id = ANY(%s)
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.execute(query, (ids,))
                rows = cur.fetchall()
            conn.commit()
            return {row[0] for row in rows}
        except Exception:
            self._rollback_safely()
            logger.exception("failed to fetch existing ids")
            raise

    def fetch_latest_batch_id(self) -> Optional[str]:
        conn = self.get_conn()
        query = sql.SQL(
            """
            SELECT batch_id
            FROM public.{table}
            WHERE batch_id IS NOT NULL
              AND batch_id <> ''
            ORDER BY updated_at DESC NULLS LAST, created_at DESC NULLS LAST
            LIMIT 1
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.execute(query)
                row = cur.fetchone()
            conn.commit()
            if not row:
                return None
            return row[0]
        except Exception:
            self._rollback_safely()
            logger.exception("failed to fetch latest batch id")
            return None

    def has_any_rows(self) -> bool:
        conn = self.get_conn()
        query = sql.SQL(
            """
            SELECT 1
            FROM public.{table}
            LIMIT 1
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.execute(query)
                row = cur.fetchone()
            conn.commit()
            return row is not None
        except Exception:
            self._rollback_safely()
            logger.exception("failed to check pgvector row existence")
            return False

    # =========================================================
    # Writes
    # =========================================================

    def upsert_documents(
        self,
        items: List[Dict[str, Any]],
        embeddings: List[List[float]],
    ) -> int:
        if not items:
            return 0

        if len(items) != len(embeddings):
            raise ValueError(
                f"items와 embeddings 길이가 다릅니다. items={len(items)}, embeddings={len(embeddings)}"
            )

        conn = self.get_conn()
        rows = []

        for item, emb in zip(items, embeddings):
            meta = item.get("metadata") or {}
            if not isinstance(meta, dict):
                meta = {}

            rows.append(
                (
                    str(item["id"]),
                    meta.get("bakery_id"),
                    meta.get("batch_id"),
                    meta.get("name"),
                    meta.get("region"),
                    meta.get("district"),
                    meta.get("dong"),
                    meta.get("address"),
                    meta.get("latitude"),
                    meta.get("longitude"),
                    str(item.get("document") or ""),
                    json.dumps(meta, ensure_ascii=False),
                    emb,
                )
            )

        query = sql.SQL(
            """
            INSERT INTO public.{table} (
                id,
                bakery_id,
                batch_id,
                name,
                region,
                district,
                dong,
                address,
                latitude,
                longitude,
                document,
                metadata,
                embedding
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s
            )
            ON CONFLICT (id)
            DO UPDATE SET
                bakery_id = EXCLUDED.bakery_id,
                batch_id = EXCLUDED.batch_id,
                name = EXCLUDED.name,
                region = EXCLUDED.region,
                district = EXCLUDED.district,
                dong = EXCLUDED.dong,
                address = EXCLUDED.address,
                latitude = EXCLUDED.latitude,
                longitude = EXCLUDED.longitude,
                document = EXCLUDED.document,
                metadata = EXCLUDED.metadata,
                embedding = EXCLUDED.embedding,
                updated_at = NOW();
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.executemany(query, rows)
            conn.commit()

            logger.info("pgvector upsert success | rows=%s", len(rows))
            return len(rows)

        except Exception:
            self._rollback_safely()
            logger.exception("pgvector upsert failed")
            raise

    # =========================================================
    # Search
    # =========================================================

    def search(
        self,
        query_embedding: List[float],
        limit: int = 12,
    ) -> List[Dict[str, Any]]:
        conn = self.get_conn()

        query = sql.SQL(
            """
            SELECT
                id,
                document,
                metadata,
                1 - (embedding <=> %s::vector) AS score
            FROM public.{table}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.execute(query, (query_embedding, query_embedding, limit))
                rows = cur.fetchall()
            conn.commit()
        except Exception:
            self._rollback_safely()
            logger.exception("pgvector search failed")
            raise

        results: List[Dict[str, Any]] = []
        for doc_id, doc, meta, score in rows:
            bakery = self._parse_bakery_document(doc, meta)
            bakery["_doc_id"] = doc_id
            bakery["_score"] = float(score)
            results.append(bakery)

        return results

    # =========================================================
    # Parser
    # =========================================================

    @staticmethod
    def _parse_bakery_document(
        doc: Optional[str],
        meta: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        bakery: Dict[str, Any] = {}

        if doc:
            try:
                parsed = json.loads(doc)
                if isinstance(parsed, dict):
                    bakery.update(parsed)
            except Exception:
                bakery["document"] = doc

        if meta and isinstance(meta, dict):
            for k, v in meta.items():
                if k not in bakery or bakery.get(k) in (None, "", [], {}):
                    bakery[k] = v

        if "name" not in bakery:
            bakery["name"] = (
                bakery.get("bakery_name")
                or bakery.get("slug")
                or bakery.get("slug_en")
                or bakery.get("slug_ko")
                or "이름 없는 빵집"
            )

        if "review_keywords" not in bakery or not isinstance(bakery.get("review_keywords"), list):
            bakery["review_keywords"] = []

        if "keyword_details" not in bakery or not isinstance(bakery.get("keyword_details"), dict):
            bakery["keyword_details"] = {"final_keywords": []}

        return bakery