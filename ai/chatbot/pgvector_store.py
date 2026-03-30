import json
import logging
from typing import Any, Dict, List, Optional, Set

import psycopg
from pgvector.psycopg import register_vector
from psycopg import sql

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

        logger.info(
            "pgvector connect try | host=%s | port=%s | db=%s | user=%s | table=%s | connect_timeout=%s",
            self.config.host,
            self.config.port,
            self.config.db,
            self.config.user,
            self.config.table,
            self.config.connect_timeout,
        )

        try:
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
        except Exception:
            logger.exception(
                "pgvector connect failed | host=%s | port=%s | db=%s | user=%s | table=%s | connect_timeout=%s",
                self.config.host,
                self.config.port,
                self.config.db,
                self.config.user,
                self.config.table,
                self.config.connect_timeout,
            )
            self._conn = None
            raise

    def close(self) -> None:
        if self._conn is not None and not self._conn.closed:
            self._conn.close()
            logger.info("pgvector connection closed")

    def _rollback_safely(self) -> None:
        try:
            conn = self._conn
            if conn is not None and not conn.closed:
                conn.rollback()
        except Exception:
            logger.warning("pgvector rollback failed", exc_info=True)

    # =========================================================
    # Schema / Extension
    # =========================================================

    def ensure_extension(self) -> None:
        logger.info("ensure_extension start | table=%s", self.config.table)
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

    def ensure_table(self) -> None:
        conn = self.get_conn()

        create_table_query = sql.SQL(
            """
            CREATE TABLE IF NOT EXISTS public.{table} (
                id TEXT PRIMARY KEY,
                bakery_id TEXT,
                batch_id TEXT,
                name TEXT,
                region TEXT,
                district TEXT,
                dong TEXT,
                address TEXT,
                latitude DOUBLE PRECISION,
                longitude DOUBLE PRECISION,
                document TEXT NOT NULL,
                metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                embedding vector({dim}) NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        ).format(
            table=sql.Identifier(self.config.table),
            dim=sql.SQL(str(self.config.embedding_dim)),
        )

        create_indexes = [
            sql.SQL(
                """
                CREATE INDEX IF NOT EXISTS {idx_name}
                ON public.{table} (bakery_id)
                """
            ).format(
                idx_name=sql.Identifier(f"idx_{self.config.table}_bakery_id"),
                table=sql.Identifier(self.config.table),
            ),
            sql.SQL(
                """
                CREATE INDEX IF NOT EXISTS {idx_name}
                ON public.{table} (region, district)
                """
            ).format(
                idx_name=sql.Identifier(f"idx_{self.config.table}_region_district"),
                table=sql.Identifier(self.config.table),
            ),
            sql.SQL(
                """
                CREATE INDEX IF NOT EXISTS {idx_name}
                ON public.{table}
                USING GIN (metadata)
                """
            ).format(
                idx_name=sql.Identifier(f"idx_{self.config.table}_metadata_gin"),
                table=sql.Identifier(self.config.table),
            ),
        ]

        try:
            with conn.cursor() as cur:
                cur.execute(create_table_query)
                for query in create_indexes:
                    cur.execute(query)
            conn.commit()
            logger.info("pgvector table ensured/migrated | table=%s", self.config.table)
        except Exception:
            self._rollback_safely()
            logger.exception("failed to ensure pgvector table")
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

    def load_bakeries_by_batch_id(self, batch_id: str) -> List[Dict[str, Any]]:
        if not batch_id:
            return []

        conn = self.get_conn()
        query = sql.SQL(
            """
            SELECT id, document, metadata
            FROM public.{table}
            WHERE batch_id = %s
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.execute(query, (batch_id,))
                rows = cur.fetchall()
            conn.commit()
        except Exception:
            self._rollback_safely()
            logger.exception("failed to read pgvector table by batch_id | batch_id=%s", batch_id)
            return []

        bakeries: List[Dict[str, Any]] = []
        for doc_id, doc, meta in rows:
            bakery = self._parse_bakery_document(doc, meta)
            bakery["_doc_id"] = doc_id
            bakery["_batch_id"] = batch_id
            bakeries.append(bakery)

        logger.info(
            "pgvector batch load success | batch_id=%s | rows=%s",
            batch_id,
            len(bakeries),
        )
        return bakeries

    def count_by_batch_id(self, batch_id: str) -> int:
        if not batch_id:
            return 0

        conn = self.get_conn()
        query = sql.SQL(
            """
            SELECT COUNT(*)
            FROM public.{table}
            WHERE batch_id = %s
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.execute(query, (batch_id,))
                row = cur.fetchone()
            conn.commit()
            count = int(row[0]) if row and row[0] is not None else 0
            logger.info("pgvector batch count | batch_id=%s | count=%s", batch_id, count)
            return count
        except Exception:
            self._rollback_safely()
            logger.exception("failed to count pgvector rows by batch_id | batch_id=%s", batch_id)
            return 0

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
            return row[0] if row else None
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

    def delete_all_documents(self) -> int:
        conn = self.get_conn()

        count_query = sql.SQL(
            """
            SELECT COUNT(*)
            FROM public.{table}
            """
        ).format(table=sql.Identifier(self.config.table))

        delete_query = sql.SQL(
            """
            DELETE FROM public.{table}
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.execute(count_query)
                row = cur.fetchone()
                deleted_before_count = int(row[0]) if row and row[0] is not None else 0

                cur.execute(delete_query)

            conn.commit()
            logger.info(
                "pgvector table cleared | table=%s | deleted_rows=%s",
                self.config.table,
                deleted_before_count,
            )
            return deleted_before_count
        except Exception:
            self._rollback_safely()
            logger.exception("failed to clear pgvector table")
            raise

    def delete_by_batch_id(self, batch_id: str) -> int:
        if not batch_id:
            return 0

        conn = self.get_conn()

        count_query = sql.SQL(
            """
            SELECT COUNT(*)
            FROM public.{table}
            WHERE batch_id = %s
            """
        ).format(table=sql.Identifier(self.config.table))

        delete_query = sql.SQL(
            """
            DELETE FROM public.{table}
            WHERE batch_id = %s
            """
        ).format(table=sql.Identifier(self.config.table))

        try:
            with conn.cursor() as cur:
                cur.execute(count_query, (batch_id,))
                row = cur.fetchone()
                deleted_before_count = int(row[0]) if row and row[0] is not None else 0

                cur.execute(delete_query, (batch_id,))

            conn.commit()
            logger.info(
                "pgvector batch deleted | table=%s | batch_id=%s | deleted_rows=%s",
                self.config.table,
                batch_id,
                deleted_before_count,
            )
            return deleted_before_count
        except Exception:
            self._rollback_safely()
            logger.exception("failed to delete pgvector rows by batch_id | batch_id=%s", batch_id)
            raise

    @staticmethod
    def _chunked(seq: List[Any], size: int) -> List[List[Any]]:
        return [seq[i:i + size] for i in range(0, len(seq), size)]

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

            item_id = str(item.get("id") or "")
            if not item_id:
                raise ValueError(f"id가 비어 있는 item이 있습니다. item={item}")

            bakery_id = item.get("bakery_id") or meta.get("bakery_id") or item_id
            batch_id = item.get("batch_id") or meta.get("batch_id") or ""
            name = item.get("name") or meta.get("name")
            region = item.get("region") or meta.get("region")
            district = item.get("district") or meta.get("district")
            dong = item.get("dong") or meta.get("dong")
            address = item.get("address") or meta.get("address")
            latitude = item.get("latitude") if item.get("latitude") is not None else meta.get("latitude")
            longitude = item.get("longitude") if item.get("longitude") is not None else meta.get("longitude")

            merged_meta = dict(meta)
            merged_meta["bakery_id"] = bakery_id
            merged_meta["batch_id"] = batch_id
            merged_meta.setdefault("name", name)
            merged_meta.setdefault("region", region)
            merged_meta.setdefault("district", district)
            merged_meta.setdefault("dong", dong)
            merged_meta.setdefault("address", address)
            merged_meta.setdefault("latitude", latitude)
            merged_meta.setdefault("longitude", longitude)
            merged_meta.setdefault("keywords", [])
            merged_meta.setdefault("review_keywords", [])
            merged_meta.setdefault("keyword_details", {"final_keywords": []})

            rows.append(
                (
                    item_id,
                    bakery_id,
                    batch_id,
                    name,
                    region,
                    district,
                    dong,
                    address,
                    latitude,
                    longitude,
                    str(item.get("document") or ""),
                    json.dumps(merged_meta, ensure_ascii=False),
                    emb,
                )
            )

        sample_logs = []
        for item in items[:5]:
            meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            kd = meta.get("keyword_details") if isinstance(meta.get("keyword_details"), dict) else {}
            sample_logs.append(
                {
                    "id": item.get("id"),
                    "name": item.get("name"),
                    "region": item.get("region"),
                    "district": item.get("district"),
                    "dong": item.get("dong"),
                    "address": item.get("address"),
                    "road_address": meta.get("road_address"),
                    "latitude": item.get("latitude"),
                    "longitude": item.get("longitude"),
                    "review_keywords_count": len(meta.get("review_keywords") or []),
                    "keywords_count": len(meta.get("keywords") or []),
                    "final_keywords_count": len(kd.get("final_keywords") or []),
                    "review_keywords_preview": (meta.get("review_keywords") or [])[:3],
                    "keywords_preview": (meta.get("keywords") or [])[:10],
                    "keyword_details_keys": sorted(list(kd.keys())),
                }
            )
        logger.info("[PGVectorUpsertSample] %s", sample_logs)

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
                embedding,
                updated_at
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, NOW()
            )
            ON CONFLICT (id)
            DO UPDATE SET
                bakery_id  = EXCLUDED.bakery_id,
                batch_id   = EXCLUDED.batch_id,
                name       = EXCLUDED.name,
                region     = EXCLUDED.region,
                district   = EXCLUDED.district,
                dong       = EXCLUDED.dong,
                address    = EXCLUDED.address,
                latitude   = EXCLUDED.latitude,
                longitude  = EXCLUDED.longitude,
                document   = EXCLUDED.document,
                metadata   = EXCLUDED.metadata,
                embedding  = EXCLUDED.embedding,
                updated_at = NOW()
            """
        ).format(table=sql.Identifier(self.config.table))

        chunk_size = 100
        total_uploaded = 0
        row_chunks = self._chunked(rows, chunk_size)

        try:
            for idx, chunk in enumerate(row_chunks, start=1):
                with conn.cursor() as cur:
                    cur.executemany(query, chunk)
                conn.commit()
                total_uploaded += len(chunk)

                logger.info(
                    "pgvector upsert chunk success | chunk=%s/%s | chunk_rows=%s | total_uploaded=%s",
                    idx,
                    len(row_chunks),
                    len(chunk),
                    total_uploaded,
                )

            batch_ids = sorted({row[2] for row in rows if row[2]})
            logger.info(
                "pgvector upsert success | rows=%s | batch_ids=%s",
                total_uploaded,
                batch_ids,
            )
            return total_uploaded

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

        def _safe_list(value: Any) -> List[Any]:
            if isinstance(value, list):
                return value
            if isinstance(value, str):
                value = value.strip()
                if not value:
                    return []
                try:
                    loaded = json.loads(value)
                    return loaded if isinstance(loaded, list) else []
                except Exception:
                    return []
            return []

        def _safe_dict(value: Any) -> Dict[str, Any]:
            if isinstance(value, dict):
                return value
            if isinstance(value, str):
                value = value.strip()
                if not value:
                    return {}
                try:
                    loaded = json.loads(value)
                    return loaded if isinstance(loaded, dict) else {}
                except Exception:
                    return {}
            return {}

        if doc:
            try:
                parsed = json.loads(doc)
                if isinstance(parsed, dict):
                    bakery.update(parsed)
                else:
                    bakery["document"] = doc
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

        bakery["keywords"] = _safe_list(bakery.get("keywords"))
        bakery["review_keywords"] = _safe_list(bakery.get("review_keywords"))
        bakery["keyword_details"] = _safe_dict(bakery.get("keyword_details"))
        bakery["waiting_prediction"] = _safe_dict(bakery.get("waiting_prediction"))

        if not isinstance(bakery["keyword_details"].get("final_keywords"), list):
            bakery["keyword_details"]["final_keywords"] = []

        if not isinstance(bakery["keyword_details"].get("keyword_stats"), dict):
            bakery["keyword_details"]["keyword_stats"] = {}

        if not bakery["keywords"] and bakery["keyword_details"]["final_keywords"]:
            bakery["keywords"] = list(bakery["keyword_details"]["final_keywords"])

        if bakery.get("rating") in (None, "", "None"):
            if bakery.get("float_rate") not in (None, "", "None"):
                bakery["rating"] = bakery.get("float_rate")
            elif bakery.get("text_rate") not in (None, "", "None"):
                bakery["rating"] = bakery.get("text_rate")

        return bakery