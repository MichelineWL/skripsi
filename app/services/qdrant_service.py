import threading
from pathlib import Path
from uuid import uuid4

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    PointStruct,
    PointIdsList,
    VectorParams,
    Filter,
    FieldCondition,
    MatchAny,
    MatchValue,
    PayloadSchemaType,
)

from app.core.config import settings
from app.core.exceptions import BusinessRuleError


# Qdrant mode lokal mengunci folder penyimpanan: hanya satu klien per
# folder. Karena itu satu proses server memakai satu klien bersama, dan
# setiap operasi dijalankan bergantian (permintaan HTTP bisa paralel).
_shared_clients: dict[str, QdrantClient] = {}
_shared_lock = threading.RLock()


def _shared_client(path: str) -> QdrantClient:
    with _shared_lock:
        client = _shared_clients.get(path)
        if client is None:
            Path(path).mkdir(parents=True, exist_ok=True)
            client = QdrantClient(path=path)
            _shared_clients[path] = client
        return client


def _shared_cloud_client() -> QdrantClient:
    with _shared_lock:
        client = _shared_clients.get(settings.qdrant_url)
        if client is None:
            from app.core.file_store import clean_url

            api_key = settings.qdrant_api_key.strip().strip("'\"").strip() or None
            client = QdrantClient(url=clean_url(settings.qdrant_url), api_key=api_key, timeout=30)
            _shared_clients[settings.qdrant_url] = client
        return client


def close_shared_clients() -> None:
    with _shared_lock:
        for client in _shared_clients.values():
            client.close()
        _shared_clients.clear()


class QdrantService:
    def __init__(self, client=None):
        if client is not None:
            self.client = client
            self._shared = False
        elif settings.qdrant_url:
            # Qdrant Cloud (deploy): klien HTTP biasa, tanpa kunci folder.
            self.client = _shared_cloud_client()
            self._shared = True
        else:
            self.client = _shared_client(str(Path(settings.qdrant_path)))
            self._shared = True

        self.collection_name = (
            settings.qdrant_collection_name
        )
        self.vector_size = settings.qdrant_vector_size

        self.ensure_collection()

    def ensure_collection(self):
        with _shared_lock:
            self._ensure_collection()

    def _ensure_collection(self):
        if not self.client.collection_exists(
            self.collection_name
        ):
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=self.vector_size,
                    distance=Distance.COSINE,
                ),
            )
            if settings.qdrant_url:
                # Qdrant Cloud menolak filter pada kolom tanpa indeks.
                for field in ("organization_id", "document_version_id"):
                    self.client.create_payload_index(
                        collection_name=self.collection_name,
                        field_name=field,
                        field_schema=PayloadSchemaType.INTEGER,
                    )

    def upsert_chunk(
        self,
        vector: list[float],
        payload: dict,
        vector_id: str | None = None,
    ) -> str:
        if not vector:
            raise BusinessRuleError(
                "Vector cannot be empty."
            )

        if len(vector) != self.vector_size:
            raise BusinessRuleError(
                "Vector dimension does not match "
                "configured Qdrant dimension."
            )

        point_id = vector_id or str(uuid4())

        try:
            point = PointStruct(
                id=point_id,
                vector=vector,
                payload=payload,
            )

            with _shared_lock:
                self.client.upsert(
                    collection_name=self.collection_name,
                    points=[point],
                    wait=True,
                )

            return point_id

        except BusinessRuleError:
            raise

        except Exception as exc:
            raise BusinessRuleError(
                "Failed to store vector in Qdrant."
            ) from exc

    def delete_vectors(
        self,
        vector_ids: list[str],
    ) -> None:
        if not vector_ids:
            return

        try:
            with _shared_lock:
                self.client.delete(
                    collection_name=self.collection_name,
                    points_selector=PointIdsList(
                        points=vector_ids,
                    ),
                    wait=True,
                )

        except Exception as exc:
            raise BusinessRuleError(
                "Failed to delete vectors from Qdrant."
            ) from exc

    def search(
        self,
        query_vector: list[float],
        limit: int = 5,
        organization_id: int | None = None,
        document_version_ids: list[int] | None = None,
    ) -> list:
        if not query_vector:
            raise BusinessRuleError(
                "Query vector cannot be empty."
            )

        if len(query_vector) != self.vector_size:
            raise BusinessRuleError(
                "Query vector dimension does not match "
                "configured Qdrant dimension."
            )

        if limit <= 0:
            raise BusinessRuleError(
                "Search limit must be greater than zero."
            )

        if (
            organization_id is not None
            and organization_id <= 0
        ):
            raise BusinessRuleError(
                "Organization ID must be greater than zero."
            )

        # Daftar kosong berarti tidak ada versi yang memenuhi konteks;
        # jangan dikirim sebagai filter yang maknanya ambigu.
        if document_version_ids is not None and not document_version_ids:
            return []

        conditions = []

        if organization_id is not None:
            conditions.append(
                FieldCondition(
                    key="organization_id",
                    match=MatchValue(
                        value=organization_id,
                    ),
                )
            )

        if document_version_ids is not None:
            conditions.append(
                FieldCondition(
                    key="document_version_id",
                    match=MatchAny(
                        any=list(document_version_ids),
                    ),
                )
            )

        query_filter = Filter(must=conditions) if conditions else None

        try:
            with _shared_lock:
                response = self.client.query_points(
                    collection_name=self.collection_name,
                    query=query_vector,
                    limit=limit,
                    query_filter=query_filter,
                    with_payload=True,
                )

            return response.points

        except Exception as exc:
            raise BusinessRuleError(
                "Vector search failed."
            ) from exc

    def close(self) -> None:
        # Klien bersama tetap terbuka selama server hidup.
        if not self._shared:
            self.client.close()