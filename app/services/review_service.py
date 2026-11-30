import re
from datetime import datetime, timezone

from sqlalchemy import delete, func, select

from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent, ReviewStatus
from app.models.extraction_review import ExtractionReview
from app.services.extraction_service import ExtractionService
from app.services.qdrant_service import QdrantService


class ReviewService:
    """Review hasil ekstraksi sebelum dipublikasikan ke pencarian (FR04).

    - Teks mentah parser (`content`) tidak pernah diubah; koreksi
      disimpan di `reviewed_content`.
    - Setiap tindakan dicatat di `extraction_reviews`.
    - Menolak, atau mengoreksi teks yang sudah terindeks, menarik
      potongannya dari indeks agar tidak ada bukti basi yang tampil.
    """

    SHORT_TEXT_CHARS = 200
    MIN_LETTER_RATIO = 0.5

    def __init__(self, db, qdrant_service_factory=None):
        self.db = db
        self._qdrant_service_factory = qdrant_service_factory or QdrantService
        self._qdrant_service = None

    # ---------- baca ----------

    def list_queue(
        self,
        organization_id: int,
        review_status: str | None = None,
    ) -> list[dict]:
        if review_status is not None and review_status not in ReviewStatus.ALL:
            raise BusinessRuleError("Status review tidak dikenal.")

        chunk_counts = (
            select(
                Chunk.extracted_content_id,
                func.count(Chunk.id).label("chunk_count"),
            )
            .group_by(Chunk.extracted_content_id)
            .subquery()
        )

        statement = (
            select(
                ExtractedContent,
                Document.id.label("document_id"),
                Document.title,
                Document.document_type,
                DocumentVersion.version_number,
                func.coalesce(chunk_counts.c.chunk_count, 0).label("chunk_count"),
            )
            .join(DocumentVersion, DocumentVersion.id == ExtractedContent.document_version_id)
            .join(Document, Document.id == DocumentVersion.document_id)
            .outerjoin(chunk_counts, chunk_counts.c.extracted_content_id == ExtractedContent.id)
            .where(Document.organization_id == organization_id)
            .order_by(ExtractedContent.created_at.desc(), ExtractedContent.id.desc())
        )

        if review_status is not None:
            statement = statement.where(ExtractedContent.review_status == review_status)

        return [
            self._summary(row.ExtractedContent, row)
            for row in self.db.execute(statement)
        ]

    def get_detail(self, extracted_content_id: int) -> dict:
        row = self._get_row(extracted_content_id)
        extracted = row.ExtractedContent

        history = self.db.scalars(
            select(ExtractionReview)
            .where(ExtractionReview.extracted_content_id == extracted_content_id)
            .order_by(ExtractionReview.created_at.desc(), ExtractionReview.id.desc())
        ).all()

        return {
            **self._summary(extracted, row),
            "content": extracted.content,
            "reviewed_content": extracted.reviewed_content,
            "warnings": self.quality_warnings(extracted.extraction_method, extracted.effective_content),
            "history": [
                {
                    "action": item.action,
                    "reviewer": item.reviewer,
                    "note": item.note,
                    "created_at": item.created_at,
                }
                for item in history
            ],
        }

    # ---------- tindakan ----------

    def approve(
        self,
        extracted_content_id: int,
        reviewer: str,
        note: str | None = None,
        corrected_content: str | None = None,
    ) -> dict:
        reviewer = self._require_reviewer(reviewer)
        extracted = self._get_row(extracted_content_id).ExtractedContent
        note = (note or "").strip() or None

        new_reviewed = self._resolve_correction(extracted, corrected_content)
        content_changed = new_reviewed != extracted.reviewed_content
        warning = None

        if content_changed:
            extracted.reviewed_content = new_reviewed
            self._log(
                extracted.id,
                "correct",
                reviewer,
                "Koreksi dihapus; kembali ke teks asli parser."
                if new_reviewed is None
                else note,
            )
            # Potongan lama dibuat dari teks sebelum koreksi.
            warning = self._unpublish(extracted.id, reviewer)

        self._set_status(extracted, ReviewStatus.APPROVED, reviewer, note)
        self._log(extracted.id, "approve", reviewer, note)
        self.db.commit()

        detail = self.get_detail(extracted.id)
        detail["cleanup_warning"] = warning
        return detail

    def reject(
        self,
        extracted_content_id: int,
        reviewer: str,
        note: str,
    ) -> dict:
        reviewer = self._require_reviewer(reviewer)
        note = (note or "").strip()

        if not note:
            raise BusinessRuleError("Alasan penolakan wajib diisi.")

        extracted = self._get_row(extracted_content_id).ExtractedContent
        self._set_status(extracted, ReviewStatus.REJECTED, reviewer, note)
        self._log(extracted.id, "reject", reviewer, note)
        warning = self._unpublish(extracted.id, reviewer)
        self.db.commit()

        detail = self.get_detail(extracted.id)
        detail["cleanup_warning"] = warning
        return detail

    def close(self) -> None:
        if self._qdrant_service is not None:
            self._qdrant_service.close()

    # ---------- validasi & peringatan ----------

    @classmethod
    def validate_structure(cls, method: str, original: str, corrected: str) -> None:
        """Koreksi tidak boleh menggeser nomor halaman/blok/baris.

        Locator (hlm., blok, sheet & baris) dihitung dari struktur teks,
        sehingga strukturnya harus tetap sama dengan hasil parser.
        """
        if method in ExtractionService.PAGED_METHODS:
            separator = ExtractionService.PAGE_SEPARATOR
            if corrected.count(separator) != original.count(separator):
                raise BusinessRuleError(
                    "Jumlah halaman berubah. Jangan menghapus atau "
                    "menambah penanda batas halaman."
                )
        elif method == ExtractionService.XLSX_METHOD:
            if cls._sheet_rows(corrected) != cls._sheet_rows(original):
                raise BusinessRuleError(
                    "Struktur sheet atau nomor baris berubah. Perbaiki "
                    "isi sel saja; jangan ubah nama sheet, nomor baris, "
                    "atau penanda batas sheet."
                )
        elif method == ExtractionService.DOCX_METHOD:
            if cls._block_count(corrected) != cls._block_count(original):
                raise BusinessRuleError(
                    "Jumlah blok (paragraf yang dipisah baris kosong) "
                    "berubah. Perbaiki isi blok tanpa menambah atau "
                    "menghapus baris kosong pemisah."
                )

    @classmethod
    def quality_warnings(cls, method: str, content: str) -> list[str]:
        warnings = []

        if method == ExtractionService.OCR_METHOD:
            warnings.append(
                "Sebagian atau seluruh teks dibaca dengan OCR (Gemini) dari gambar. "
                "Cocokkan angka, nama, tanggal, dan tabel dengan berkas aslinya "
                "sebelum menyetujui."
            )
            unreadable = content.count("[tidak terbaca]")
            if unreadable:
                warnings.append(f"OCR menandai {unreadable} bagian yang tidak terbaca.")

        if method in ExtractionService.PAGED_METHODS:
            pages = content.split(ExtractionService.PAGE_SEPARATOR)
            empty = [str(n) for n, page in enumerate(pages, start=1) if not page.strip()]
            if empty:
                shown = ", ".join(empty[:15]) + (" …" if len(empty) > 15 else "")
                warnings.append(
                    f"{len(empty)} dari {len(pages)} halaman tidak berisi teks "
                    f"(hlm. {shown}). Kemungkinan berupa gambar/scan; isinya "
                    "tidak akan dapat dicari."
                )
        elif method not in (
            ExtractionService.DOCX_METHOD,
            ExtractionService.XLSX_METHOD,
            "utf-8",
        ):
            warnings.append(
                "Format ekstraksi lama tanpa nomor halaman. Unggah ulang "
                "berkas agar lokasi bukti lebih tepat."
            )

        broken = content.count("�")
        if broken:
            warnings.append(
                f"Terdapat {broken} karakter rusak (�); periksa encoding berkas."
            )

        visible = re.sub(r"\s+", "", content)
        if len(visible) < cls.SHORT_TEXT_CHARS:
            warnings.append(
                f"Teks sangat pendek ({len(visible)} karakter). Pastikan "
                "seluruh isi dokumen terbaca."
            )
        elif visible:
            letters = sum(ch.isalnum() for ch in visible)
            if letters / len(visible) < cls.MIN_LETTER_RATIO:
                warnings.append(
                    "Lebih dari separuh karakter bukan huruf/angka. "
                    "Hasil ekstraksi mungkin rusak."
                )

        return warnings

    # ---------- internal ----------

    def _get_row(self, extracted_content_id: int):
        row = self.db.execute(
            select(
                ExtractedContent,
                Document.id.label("document_id"),
                Document.title,
                Document.document_type,
                DocumentVersion.version_number,
                select(func.count(Chunk.id))
                .where(Chunk.extracted_content_id == ExtractedContent.id)
                .scalar_subquery()
                .label("chunk_count"),
            )
            .join(DocumentVersion, DocumentVersion.id == ExtractedContent.document_version_id)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(ExtractedContent.id == extracted_content_id)
        ).first()

        if row is None:
            raise ResourceNotFoundError("Extracted content not found.")

        return row

    @staticmethod
    def _summary(extracted: ExtractedContent, row) -> dict:
        return {
            "id": extracted.id,
            "document_id": row.document_id,
            "document_title": row.title,
            "document_type": row.document_type,
            "document_version_id": extracted.document_version_id,
            "version_number": row.version_number,
            "extraction_method": extracted.extraction_method,
            "created_at": extracted.created_at,
            "review_status": extracted.review_status,
            "reviewed_by": extracted.reviewed_by,
            "reviewed_at": extracted.reviewed_at,
            "review_note": extracted.review_note,
            "has_correction": extracted.reviewed_content is not None,
            "character_count": len(extracted.effective_content),
            "chunk_count": row.chunk_count or 0,
        }

    @staticmethod
    def _require_reviewer(reviewer: str) -> str:
        reviewer = (reviewer or "").strip()

        if not reviewer:
            raise BusinessRuleError("Nama reviewer wajib diisi.")

        return reviewer[:100]

    def _resolve_correction(
        self,
        extracted: ExtractedContent,
        corrected_content: str | None,
    ) -> str | None:
        if corrected_content is None:
            return extracted.reviewed_content

        # Koreksi yang sama dengan teks asli berarti tidak ada koreksi.
        if corrected_content == extracted.content:
            return None

        if not corrected_content.strip():
            raise BusinessRuleError("Teks koreksi tidak boleh kosong.")

        self.validate_structure(
            extracted.extraction_method,
            extracted.content,
            corrected_content,
        )
        return corrected_content

    @staticmethod
    def _set_status(extracted, status: str, reviewer: str, note: str | None) -> None:
        extracted.review_status = status
        extracted.reviewed_by = reviewer
        extracted.reviewed_at = datetime.now(timezone.utc)
        extracted.review_note = note

    def _log(self, extracted_content_id: int, action: str, reviewer: str, note: str | None) -> None:
        self.db.add(
            ExtractionReview(
                extracted_content_id=extracted_content_id,
                action=action,
                reviewer=reviewer,
                note=note,
            )
        )

    def _unpublish(self, extracted_content_id: int, reviewer: str) -> str | None:
        vector_ids = [
            vector_id
            for vector_id in self.db.scalars(
                select(Chunk.vector_id).where(Chunk.extracted_content_id == extracted_content_id)
            ).all()
            if vector_id
        ]
        chunk_count = self.db.scalar(
            select(func.count(Chunk.id)).where(Chunk.extracted_content_id == extracted_content_id)
        )

        if not chunk_count:
            return None

        self.db.execute(delete(Chunk).where(Chunk.extracted_content_id == extracted_content_id))
        self._log(
            extracted_content_id,
            "unpublish",
            reviewer,
            f"{chunk_count} potongan ditarik dari indeks pencarian.",
        )

        if not vector_ids:
            return None

        # Status review adalah gerbang utama (retrieval menolak konten
        # yang tidak approved), jadi kegagalan hapus vektor hanya
        # meninggalkan sampah di indeks, bukan bukti yang tampil.
        try:
            self._qdrant().delete_vectors(vector_ids)
        except Exception:
            return (
                "Potongan sudah ditarik dari database, tetapi vektor lama "
                "gagal dihapus dari indeks. Vektor itu tidak akan "
                "ditampilkan karena statusnya tidak lagi disetujui."
            )

        return None

    def _qdrant(self):
        if self._qdrant_service is None:
            self._qdrant_service = self._qdrant_service_factory()

        return self._qdrant_service

    @staticmethod
    def _block_count(content: str) -> int:
        return sum(
            1
            for block in content.split(ExtractionService.BLOCK_SEPARATOR)
            if block.strip()
        )

    @staticmethod
    def _sheet_rows(content: str) -> list[tuple[str, list[str]]]:
        sheets = []

        for section in content.split(ExtractionService.SHEET_SEPARATOR):
            lines = [line for line in section.split("\n") if line.strip()]
            if not lines:
                sheets.append(("", []))
                continue

            rows = [
                line.split(ExtractionService.ROW_NUMBER_SEPARATOR, 1)[0].strip()
                for line in lines[1:]
            ]
            sheets.append((lines[0].strip(), rows))

        return sheets
