"""Saran nama dokumen.

Nama file dari ponsel atau pemindai ("WhatsApp Image 2026-12-01 at 13.05",
"IMG_20261201", "CamScanner 01-12-2026") tidak menjelaskan isi dokumen.
Penerus yang melihat daftar dokumen, dan chatbot yang menampilkan sumber,
jadi tidak tahu dokumen itu tentang apa. Setelah isi file terbaca, sistem
menyarankan nama yang lebih jelas; pengguna tetap memutuskan dipakai atau
tidak.
"""

import re

from sqlalchemy import select

from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent

MAX_TITLE_CHARS = 120
MAX_DOCUMENT_CHARS = 6_000

# Pola nama bawaan aplikasi kamera, chat, pemindai, dan editor dokumen.
_GENERIC_PATTERNS = [
    r"whats ?app",
    r"^(img|image|gambar|foto|photo|pic|pxl|dsc|dcim|mvimg|vid|video)\b",
    r"^(img|pxl|dsc|dscn|mvimg|vid)[\s_-]*\d",
    r"^(screenshot|screen shot|tangkapan layar|capture)",
    r"^(scan|scanned|camscanner|adobe scan|genius scan|doc scanner)",
    r"^(untitled|tanpa judul|dokumen tanpa judul|new document|dokumen baru|document|dokumen|doc|file|berkas|download|unduhan)\s*\d*$",
    r"^(telegram|line|signal)[\s_-]",
]
_GENERIC = re.compile("|".join(f"(?:{p})" for p in _GENERIC_PATTERNS), re.IGNORECASE)

TITLE_INSTRUCTION = """Kamu membantu merapikan arsip dokumen organisasi mahasiswa.
Kamu diberi isi sebuah dokumen. Usulkan SATU nama dokumen yang menjelaskan isinya.

Aturan:
1. Bahasa Indonesia, 3 sampai 10 kata, tanpa ekstensi file dan tanpa tanda kutip.
2. Sebut jenis dokumen dan topiknya, misalnya "Notulen Rapat Divisi Logistik
   Konsumsi FKD 2027" atau "Daftar Peminjaman Barang Logistik FKD 2027".
3. Sertakan nama acara, divisi, atau tahun HANYA jika tertulis di dokumen.
   Jangan mengarang.
4. Jangan memasukkan nama orang, nomor telepon, atau data pribadi.

Balas HANYA dengan JSON: {"title": "..."}"""


def is_generic_title(title: str | None) -> bool:
    """True jika nama tidak menjelaskan isi (nama bawaan ponsel/pemindai, hanya angka)."""
    name = re.sub(r"\.[a-z0-9]{2,5}$", "", (title or "").strip(), flags=re.IGNORECASE)
    name = re.sub(r"[_]+", " ", name).strip()
    if not name:
        return True
    if _GENERIC.search(name):
        return True
    # Hanya angka, tanggal, atau jam (misalnya "20261201 130512" atau "01-12-2026").
    letters = re.sub(r"[^a-zA-Z]", "", name)
    return len(letters) < 3


def clean_suggestion(raw: str) -> str:
    title = re.sub(r"\s+", " ", str(raw or "")).strip().strip("\"'“”‘’").strip()
    title = re.sub(r"\.(pdf|docx?|xlsx?|txt|png|jpe?g)$", "", title, flags=re.IGNORECASE).strip()
    if len(title) > MAX_TITLE_CHARS:
        title = title[:MAX_TITLE_CHARS].rsplit(" ", 1)[0].strip()
    return title


class GeminiTitleGenerator:
    def __init__(self, generator=None):
        if generator is None:
            from app.services.answer_service import GeminiAnswerGenerator

            # Pengguna sedang menunggu di layar: cepat, tanpa penalaran panjang.
            generator = GeminiAnswerGenerator(
                system_instruction=TITLE_INSTRUCTION, max_attempts=2, thinking_level="low"
            )
        self.generator = generator

    def generate(self, document_type: str, text: str) -> str:
        from app.services.answer_service import parse_model_output

        body = text[:MAX_DOCUMENT_CHARS]
        prompt = f"Jenis dokumen: {document_type}\n\nIsi dokumen:\n{body}"
        title = clean_suggestion(parse_model_output(self.generator.generate(prompt)).get("title"))
        if not title or is_generic_title(title):
            raise BusinessRuleError("Model tidak memberi saran nama yang jelas. Coba lagi.")
        return title


class TitleService:
    def __init__(self, db, generator=None):
        self.db = db
        self._generator = generator

    @property
    def generator(self):
        if self._generator is None:
            self._generator = GeminiTitleGenerator()
        return self._generator

    def _document(self, document_id: int) -> Document:
        document = self.db.get(Document, document_id)
        if document is None:
            raise ResourceNotFoundError("Dokumen tidak ditemukan.")
        return document

    def _latest_text(self, document_id: int) -> str:
        content = self.db.execute(
            select(ExtractedContent)
            .join(DocumentVersion, DocumentVersion.id == ExtractedContent.document_version_id)
            .where(
                DocumentVersion.document_id == document_id,
                ExtractedContent.extraction_status == "completed",
            )
            .order_by(DocumentVersion.version_number.desc(), ExtractedContent.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        text = content.effective_content.strip() if content is not None else ""
        if not text:
            raise BusinessRuleError("Isi dokumen belum terbaca, jadi belum bisa disarankan namanya.")
        return text

    def suggest(self, document_id: int) -> dict:
        document = self._document(document_id)
        suggestion = self.generator.generate(document.document_type, self._latest_text(document_id))
        return {
            "document_id": document.id,
            "current_title": document.title,
            "generic": is_generic_title(document.title),
            "suggestion": suggestion,
        }

    def rename(self, document_id: int, title: str) -> Document:
        document = self._document(document_id)
        title = re.sub(r"\s+", " ", title or "").strip()
        if not title:
            raise BusinessRuleError("Nama dokumen tidak boleh kosong.")
        if len(title) > 255:
            raise BusinessRuleError("Nama dokumen maksimal 255 karakter.")
        document.title = title
        self.db.commit()
        self.db.refresh(document)
        return document
