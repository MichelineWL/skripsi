
from sqlalchemy import select

from app.core.config import settings
from app.core.exceptions import BusinessRuleError
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent, ReviewStatus
from app.repositories.chunk_repository import ChunkRepository
from app.services.chunking_service import ChunkingService
from app.services.embedding_service import EmbeddingService
from app.services.qdrant_service import QdrantService


class IngestionService:
    def __init__(
        self,
        db,
        chunking_service=None,
        embedding_service=None,
        qdrant_service=None,
        knowledge_notes=None,
    ):
        self.db = db
        # Sumber catatan pemeriksa per versi dokumen (bisa diganti saat tes).
        self.knowledge_notes = knowledge_notes
        self.chunk_repository = ChunkRepository(db)
        self.chunking_service = (
            chunking_service or ChunkingService(db)
        )
        self.embedding_service = (
            embedding_service or EmbeddingService()
        )
        self.qdrant_service = (
            qdrant_service or QdrantService()
        )

    def ingest_extracted_content(
        self,
        extracted_content_id: int,
        remove_preamble: bool = False,
    ) -> dict:
        statement = (
            select(Document.organization_id)
            .join(
                DocumentVersion,
                DocumentVersion.document_id == Document.id,
            )
            .join(
                ExtractedContent,
                ExtractedContent.document_version_id
                == DocumentVersion.id,
            )
            .where(
                ExtractedContent.id == extracted_content_id
            )
        )

        organization_id = self.db.scalar(statement)

        if organization_id is None:
            raise BusinessRuleError(
                "Organization could not be resolved "
                "for extracted content."
            )

        review_status = self.db.scalar(
            select(ExtractedContent.review_status).where(
                ExtractedContent.id == extracted_content_id
            )
        )

        # FR04: hanya teks yang telah disetujui reviewer yang boleh
        # masuk indeks pencarian.
        if review_status != ReviewStatus.APPROVED:
            raise BusinessRuleError(
                "Teks hasil ekstraksi belum disetujui reviewer, "
                "sehingga belum boleh dimasukkan ke pencarian."
            )

        new_chunks = self.chunking_service.build_chunks(
            extracted_content_id,
            remove_preamble=remove_preamble,
        )

        # Jawaban pemeriksaan ikut dicari, dengan label "Catatan pemeriksa".
        new_chunks.extend(self._knowledge_chunks(new_chunks))

        old_chunks = (
            self.chunk_repository.get_by_extracted_content(
                extracted_content_id
            )
        )

        old_vector_ids = [
            chunk.vector_id
            for chunk in old_chunks
            if chunk.vector_id
        ]

        new_vector_ids = []

        try:
            batch_size = settings.embedding_batch_size

            if batch_size < 1:
                raise BusinessRuleError(
                    "Embedding batch size must be positive."
                )

            for start in range(0, len(new_chunks), batch_size):
                batch_chunks = new_chunks[
                    start:start + batch_size
                ]

                texts = [
                    chunk.content for chunk in batch_chunks
                ]

                vectors = self.embedding_service.embed_texts(
                    texts
                )

                if len(vectors) != len(batch_chunks):
                    raise BusinessRuleError(
                        "Embedding count does not match "
                        "chunk count."
                    )

                for chunk, vector in zip(
                    batch_chunks,
                    vectors,
                ):
                    payload = {
                        "organization_id": organization_id,
                        "extracted_content_id": (
                            chunk.extracted_content_id
                        ),
                        "document_version_id": (
                            chunk.document_version_id
                        ),
                        "chunk_index": chunk.chunk_index,
                        "content": chunk.content,
                        "locator": chunk.locator,
                        "page_number": chunk.page_number,
                    }

                    vector_id = (
                        self.qdrant_service.upsert_chunk(
                            vector=vector,
                            payload=payload,
                        )
                    )

                    chunk.vector_id = vector_id
                    new_vector_ids.append(vector_id)

            persisted_chunks = (
                self.chunk_repository
                .replace_by_extracted_content(
                    extracted_content_id=extracted_content_id,
                    chunks=new_chunks,
                )
            )

        except Exception as exc:
            self._cleanup_vectors_safely(new_vector_ids)
            self.db.rollback()

            if isinstance(exc, BusinessRuleError):
                raise

            raise BusinessRuleError(
                "Ingestion process failed."
            ) from exc

        cleanup_warning = None

        try:
            self.qdrant_service.delete_vectors(
                old_vector_ids
            )
        except Exception:
            cleanup_warning = (
                "New chunks were ingested successfully, "
                "but old vectors could not be deleted."
            )

        return {
            "extracted_content_id": extracted_content_id,
            "chunk_count": len(persisted_chunks),
            "vector_count": len(new_vector_ids),
            "status": "completed",
            "cleanup_warning": cleanup_warning,
        }

    def _knowledge_chunks(self, document_chunks: list[Chunk]) -> list[Chunk]:
        if not document_chunks:
            return []
        first = document_chunks[0]
        if self.knowledge_notes is None:
            from app.services.interview_service import InterviewService

            self.knowledge_notes = InterviewService(self.db).knowledge_chunks_for_version
        notes = self.knowledge_notes(first.document_version_id)
        return [
            Chunk(
                extracted_content_id=first.extracted_content_id,
                document_version_id=first.document_version_id,
                chunk_index=len(document_chunks) + offset,
                content=note["content"],
                page_number=None,
                locator=note["locator"],
            )
            for offset, note in enumerate(notes)
        ]

    def _cleanup_vectors_safely(
        self,
        vector_ids: list[str],
    ) -> None:
        if not vector_ids:
            return

        try:
            self.qdrant_service.delete_vectors(vector_ids)
        except Exception:
            pass
