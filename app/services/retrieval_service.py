import logging

from app.core.exceptions import BusinessRuleError
from app.repositories.source_repository import SourceRepository
from app.services.embedding_service import EmbeddingService
from app.services.qdrant_service import QdrantService
from app.services.title_match import named_documents


logger = logging.getLogger(__name__)


class RetrievalService:
    def __init__(
        self,
        db=None,
        embedding_service=None,
        qdrant_service=None,
        source_repository=None,
    ):
        if source_repository is None:
            if db is None:
                raise ValueError(
                    "RetrievalService requires a database session "
                    "or a source repository."
                )

            source_repository = SourceRepository(db)

        self.source_repository = source_repository

        self.embedding_service = (
            embedding_service or EmbeddingService()
        )

        self.qdrant_service = (
            qdrant_service or QdrantService()
        )

    NOTE_LOCATOR_PREFIX = "Catatan pemeriksa"

    def _add_named_document_points(self, query, query_vector, points, limit, organization_id, version_ids):
        """Jika pertanyaan menyebut judul dokumen, potongan isi dokumen itu
        ikut diambil. Potongan isi tidak memuat judul, sehingga tanpa ini
        catatan pemeriksa (yang memuat judul) selalu menang."""
        finder = getattr(self.source_repository, "latest_versions_by_title", None)
        if finder is None:
            return points
        titles, versions = finder(organization_id, version_ids)
        named = named_documents(query, titles)
        if not named:
            return points

        extra = self.qdrant_service.search(
            query_vector=query_vector,
            limit=limit * 2,
            organization_id=organization_id,
            document_version_ids=[versions[d] for d in named],
        )
        seen = {getattr(point, "id", None) for point in points} - {None}
        content = [
            p for p in extra
            if getattr(p, "id", None) not in seen
            and not str((p.payload or {}).get("locator", "")).startswith(self.NOTE_LOCATOR_PREFIX)
        ][: max(2, limit // 2)]
        if not content:
            return points
        # Potongan isi dokumen yang disebut didahulukan; sisanya hasil biasa.
        return (content + list(points))[: max(limit, len(content))]

    def search(
        self,
        query: str,
        organization_id: int,
        limit: int = 3,
        period_id: int | None = None,
        division_id: int | None = None,
        program_id: int | None = None,
        latest_versions_only: bool = False,
        folder_id: int | None = None,
    ) -> dict:
        filters = {
            "period_id": period_id,
            "division_id": division_id,
            "program_id": program_id,
            "latest_versions_only": latest_versions_only,
        }
        if folder_id is not None:
            filters["folder_id"] = folder_id

        version_ids = None

        if (
            period_id is not None
            or division_id is not None
            or program_id is not None
            or folder_id is not None
            or latest_versions_only
        ):
            invalid = self.source_repository.find_invalid_context(
                organization_id=organization_id,
                period_id=period_id,
                division_id=division_id,
                program_id=program_id,
                folder_id=folder_id,
            )

            if invalid:
                raise BusinessRuleError(
                    "Context filter not found in organization: "
                    + ", ".join(invalid)
                    + "."
                )

            # Pre-filter: hanya versi dokumen dalam konteks yang
            # diperingkat, sehingga top-k tidak terpotong setelahnya.
            version_ids = self.source_repository.get_version_ids(
                organization_id=organization_id,
                period_id=period_id,
                division_id=division_id,
                program_id=program_id,
                latest_versions_only=latest_versions_only,
                folder_id=folder_id,
            )

            if not version_ids:
                return {
                    "query": query,
                    "result_count": 0,
                    "excluded_count": 0,
                    "filters": filters,
                    "results": [],
                }

        query_vector = (
            self.embedding_service.embed_text(query)
        )

        points = self.qdrant_service.search(
            query_vector=query_vector,
            limit=limit,
            organization_id=organization_id,
            document_version_ids=version_ids,
        )
        points = self._add_named_document_points(
            query, query_vector, points, limit, organization_id, version_ids
        )

        payloads = [
            (point, point.payload or {})
            for point in points
        ]

        sources = self.source_repository.get_by_version_ids(
            payload.get("document_version_id")
            for _, payload in payloads
        )

        unapproved = self.source_repository.get_unapproved_content_ids(
            payload.get("extracted_content_id")
            for _, payload in payloads
        )

        results = []
        excluded_count = 0

        for point, payload in payloads:
            source = sources.get(
                payload.get("document_version_id")
            )

            # Bukti tanpa sumber yang dapat dilacak (versi sudah
            # dihapus), milik organisasi lain, atau yang teksnya tidak
            # (lagi) disetujui reviewer tidak ditampilkan.
            if (
                source is None
                or source["organization_id"] != organization_id
                or payload.get("extracted_content_id") in unapproved
            ):
                excluded_count += 1
                continue

            results.append({
                "score": point.score,
                "content": payload.get("content", ""),
                "extracted_content_id": (
                    payload.get("extracted_content_id")
                ),
                "document_version_id": (
                    payload.get("document_version_id")
                ),
                "chunk_index": payload.get("chunk_index"),
                "locator": payload.get("locator"),
                "page_number": payload.get("page_number"),
                "source": {
                    key: value
                    for key, value in source.items()
                    if key != "organization_id"
                },
            })

        if excluded_count:
            logger.warning(
                "Retrieval excluded %d result(s) without a "
                "traceable, approved source for organization %d.",
                excluded_count,
                organization_id,
            )

        return {
            "query": query,
            "result_count": len(results),
            "excluded_count": excluded_count,
            "filters": filters,
            "results": results,
        }
