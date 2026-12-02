"""Menghapus dokumen beserta semua turunannya.

Satu dokumen punya versi, teks hasil ekstraksi, riwayat pemeriksaan,
tanya-jawab pemeriksa, potongan teks (chunk) di database, vektor di
Qdrant, dan berkas asli di penyimpanan. Semuanya dihapus agar isi dokumen
tidak lagi muncul di chatbot.

Ruang kerja peserta UAT adalah salinan template yang memakai berkas asli
yang sama, sehingga berkas hanya dihapus jika tidak dipakai versi lain.
Log jawaban (answer_logs.jsonl) tidak diubah karena merupakan data
penelitian.
"""

import logging
from pathlib import Path

from sqlalchemy import delete, func, select, update

from app.core.config import settings
from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.models.chunk import Chunk
from app.models.decision_context import DecisionContext
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.extraction_review import ExtractionReview
from app.models.follow_up_question import FollowUpQuestion
from app.models.knowledge_answer import KnowledgeAnswer
from app.models.knowledge_interview import KnowledgeInterview
from app.models.lesson_learned import LessonLearned
from app.models.task_guide import TaskGuide

logger = logging.getLogger(__name__)


class DocumentDeletionService:
    def __init__(self, db, qdrant_service=None, storage_root: str | None = None):
        self.db = db
        self._qdrant_service = qdrant_service
        self.storage_root = Path(storage_root or settings.source_storage_path).resolve()

    @property
    def qdrant(self):
        if self._qdrant_service is None:
            from app.services.qdrant_service import QdrantService

            self._qdrant_service = QdrantService()
        return self._qdrant_service

    def _ids(self, statement) -> list:
        return list(self.db.execute(statement).scalars().all())

    def delete(self, document_id: int) -> dict:
        document = self.db.get(Document, document_id)
        if document is None:
            raise ResourceNotFoundError("Dokumen tidak ditemukan.")
        title = document.title

        version_ids = self._ids(select(DocumentVersion.id).where(DocumentVersion.document_id == document_id))
        content_ids = self._ids(
            select(ExtractedContent.id).where(ExtractedContent.document_version_id.in_(version_ids))
        ) if version_ids else []
        vector_ids = [
            v for v in self._ids(select(Chunk.vector_id).where(Chunk.document_version_id.in_(version_ids)))
            if v
        ] if version_ids else []
        interview_ids = self._ids(
            select(KnowledgeInterview.id).where(KnowledgeInterview.document_version_id.in_(version_ids))
        ) if version_ids else []
        question_ids = self._ids(
            select(FollowUpQuestion.id).where(FollowUpQuestion.knowledge_interview_id.in_(interview_ids))
        ) if interview_ids else []
        answer_ids = self._ids(
            select(KnowledgeAnswer.id).where(KnowledgeAnswer.follow_up_question_id.in_(question_ids))
        ) if question_ids else []
        file_paths = self._ids(select(DocumentVersion.file_path).where(DocumentVersion.document_id == document_id))

        # Vektor dihapus lebih dulu: jika gagal, database belum berubah dan
        # pengguna bisa mencoba lagi.
        if vector_ids:
            try:
                self.qdrant.delete_vectors(vector_ids)
            except Exception as exc:
                raise BusinessRuleError(
                    "Dokumen belum terhapus karena indeks pencarian tidak dapat diperbarui. Coba lagi."
                ) from exc

        db = self.db
        try:
            # Catatan program yang merujuk dokumen ini tetap disimpan, hanya rujukannya dilepas.
            for model in (DecisionContext, TaskGuide):
                db.execute(update(model).where(model.document_id == document_id).values(document_id=None))
            db.execute(update(LessonLearned).where(LessonLearned.document_id == document_id).values(document_id=None))
            if answer_ids:
                db.execute(
                    update(LessonLearned)
                    .where(LessonLearned.knowledge_answer_id.in_(answer_ids))
                    .values(knowledge_answer_id=None)
                )
                db.execute(delete(KnowledgeAnswer).where(KnowledgeAnswer.id.in_(answer_ids)))
            if question_ids:
                db.execute(delete(FollowUpQuestion).where(FollowUpQuestion.id.in_(question_ids)))
            if interview_ids:
                db.execute(delete(KnowledgeInterview).where(KnowledgeInterview.id.in_(interview_ids)))
            if version_ids:
                db.execute(delete(Chunk).where(Chunk.document_version_id.in_(version_ids)))
            if content_ids:
                db.execute(delete(ExtractionReview).where(ExtractionReview.extracted_content_id.in_(content_ids)))
                db.execute(delete(ExtractedContent).where(ExtractedContent.id.in_(content_ids)))
            if version_ids:
                db.execute(delete(DocumentVersion).where(DocumentVersion.id.in_(version_ids)))
            db.execute(delete(Document).where(Document.id == document_id))
            db.commit()
        except Exception:
            db.rollback()
            raise

        removed_files = self._remove_unused_files(file_paths)
        return {
            "document_id": document_id,
            "title": title,
            "versions": len(version_ids),
            "chunks_removed": len(vector_ids),
            "files_removed": removed_files,
        }

    def _remove_unused_files(self, file_paths: list[str]) -> int:
        removed = 0
        for raw in dict.fromkeys(file_paths):
            still_used = self.db.scalar(
                select(func.count(DocumentVersion.id)).where(DocumentVersion.file_path == raw)
            )
            if still_used:
                continue
            path = Path(raw)
            if not path.is_absolute():
                path = Path.cwd() / path
            path = path.resolve()
            # Hanya berkas di dalam folder penyimpanan yang boleh dihapus.
            if self.storage_root not in path.parents:
                continue
            try:
                path.unlink(missing_ok=True)
                removed += 1
                parent = path.parent
                if parent != self.storage_root and not any(parent.iterdir()):
                    parent.rmdir()
            except OSError:
                logger.warning("Berkas %s tidak dapat dihapus.", path)
        return removed
