"""Pemeriksaan dokumen lewat tanya-jawab (DR03, DR04, DR05; DP2-DP4).

Saat dokumen diperiksa, sistem mengajukan tiga pertanyaan tentang hal yang
belum tertulis di dokumen (alasan keputusan, pihak yang bisa dihubungi,
pelajaran untuk periode berikutnya). Jawaban pemeriksa disimpan sebagai
catatan terpisah dan ikut dimasukkan ke pencarian dengan label jelas
"catatan pemeriksa, bukan isi dokumen asli".
"""

import logging

from sqlalchemy import select

from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.follow_up_question import FollowUpQuestion
from app.models.knowledge_answer import KnowledgeAnswer
from app.models.knowledge_interview import KnowledgeInterview

logger = logging.getLogger(__name__)

QUESTION_COUNT = 3
EXTRA_INFO_ORDER = 99
EXTRA_INFO_QUESTION = "Info lain yang ingin ditambahkan pemeriksa"
MAX_DOCUMENT_CHARS = 12_000

# Pertanyaan baku versi lama; hanya untuk mengenali data yang sudah tersimpan.
TEMPLATE_QUESTIONS = [
    "Apa alasan di balik keputusan, angka, atau tenggat penting di dokumen ini yang belum tertulis?",
    "Kalau penerus butuh penjelasan lebih lanjut tentang dokumen ini, peran atau divisi mana yang sebaiknya dihubungi?",
    "Apa yang sebaiknya dipertahankan atau diubah oleh panitia berikutnya terkait isi dokumen ini?",
]

QUESTION_INSTRUCTION = """Kamu membantu serah terima (handover) organisasi mahasiswa.
Kamu diberi isi sebuah dokumen. Tugasmu menyusun TEPAT 3 pertanyaan singkat
untuk orang yang menyerahkan dokumen ini, agar pengetahuan yang TIDAK tertulis
di dokumen ikut terdokumentasi untuk penerusnya.

Aturan:
1. Tanyakan hal yang penting bagi penerus tetapi tidak ada di dokumen,
   misalnya alasan suatu keputusan atau angka, peran/pihak yang bisa
   dihubungi, kendala yang pernah terjadi, atau apa yang sebaiknya diubah.
2. Jangan menanyakan hal yang sudah dijawab di dokumen.
3. Setiap pertanyaan satu kalimat, bahasa Indonesia sederhana, dan merujuk
   hal spesifik di dokumen bila memungkinkan.
4. Jangan meminta nomor telepon, alamat, atau data pribadi lain; cukup peran.

Balas HANYA dengan JSON: {"questions": ["...", "...", "..."]}"""


def build_question_prompt(title: str, document_type: str, text: str) -> str:
    body = text[:MAX_DOCUMENT_CHARS]
    if len(text) > MAX_DOCUMENT_CHARS:
        body += "\n\n[dokumen dipotong]"
    return f"Judul dokumen: {title}\nJenis dokumen: {document_type}\n\nIsi dokumen:\n{body}"


class GeminiQuestionGenerator:
    """Membuat pertanyaan lanjutan memakai model yang sama dengan chatbot."""

    def __init__(self, generator=None):
        if generator is None:
            from app.services.answer_service import GeminiAnswerGenerator

            # Pemeriksa sedang menunggu: cukup dua kali coba, lalu beri tahu
            # pemeriksa agar mencoba lagi.
            generator = GeminiAnswerGenerator(system_instruction=QUESTION_INSTRUCTION, max_attempts=2)
        self.generator = generator

    def generate(self, title: str, document_type: str, text: str) -> list[str]:
        from app.services.answer_service import parse_model_output

        data = parse_model_output(self.generator.generate(build_question_prompt(title, document_type, text)))
        questions = [str(q).strip() for q in data.get("questions") or [] if str(q).strip()]
        if len(questions) < QUESTION_COUNT:
            raise BusinessRuleError("Model tidak mengembalikan tiga pertanyaan.")
        return [q[:500] for q in questions[:QUESTION_COUNT]]


def knowledge_chunk_text(title: str, question: str, answer: str, contributor: str | None) -> str:
    who = f" ({contributor})" if contributor else ""
    return (
        f"Catatan pemeriksa untuk dokumen \"{title}\" (bukan isi dokumen asli).\n"
        f"Pertanyaan: {question}\n"
        f"Jawaban pemeriksa{who}: {answer}"
    )


class InterviewService:
    def __init__(self, db, question_generator=None, review_service=None, ingestion_service=None):
        self.db = db
        self._question_generator = question_generator
        self._review_service = review_service
        self._ingestion_service = ingestion_service

    # ---------- pertanyaan ----------

    def start(self, extracted_content_id: int) -> dict:
        """Membuka pemeriksaan tanpa memanggil AI. Pertanyaan baru dibuat
        saat pemeriksa menekan tombol (generate_questions)."""
        _, version, _ = self._load(extracted_content_id)
        interview = self._ensure_interview(version.id)
        return self._view(interview, None)

    def generate_questions(self, extracted_content_id: int, regenerate: bool = False) -> dict:
        """Meminta model AI menyusun tiga pertanyaan dari isi dokumen.
        Tidak ada pertanyaan cadangan: bila AI gagal, pemeriksa diberi tahu
        dan dapat mencoba lagi."""
        extracted, version, document = self._load(extracted_content_id)
        interview = self._ensure_interview(version.id)
        main = [q for q in self._questions(interview.id) if q.question_order != EXTRA_INFO_ORDER]

        if main and not regenerate:
            return self._view(interview, None)
        if main and self._has_answers(main):
            raise BusinessRuleError(
                "Pertanyaan sudah dijawab dan disimpan, jadi tidak dapat dibuat ulang."
            )

        text = extracted.reviewed_content or extracted.content or ""
        try:
            generator = self._question_generator or GeminiQuestionGenerator()
            questions = generator.generate(document.title, document.document_type, text)
        except BusinessRuleError as exc:
            logger.warning("Follow-up question generation failed: %s", exc)
            raise BusinessRuleError(f"AI belum berhasil membuat pertanyaan. {exc} Silakan coba lagi.") from exc
        except Exception as exc:
            logger.warning("Follow-up question generation failed: %s", exc)
            raise BusinessRuleError(
                "AI belum berhasil membuat pertanyaan karena layanan sedang sibuk. Silakan coba lagi."
            ) from exc

        for old in main:
            self.db.delete(old)
        self.db.flush()
        for order, question_text in enumerate(questions, start=1):
            self.db.add(FollowUpQuestion(
                knowledge_interview_id=interview.id, question_text=question_text, question_order=order,
            ))
        self.db.commit()
        return self._view(interview, "model")

    def _ensure_interview(self, document_version_id: int) -> KnowledgeInterview:
        interview = self._interview_for(document_version_id)
        if interview is None:
            interview = KnowledgeInterview(document_version_id=document_version_id, status="active")
            self.db.add(interview)
            self.db.commit()
        return interview

    def _has_answers(self, questions: list[FollowUpQuestion]) -> bool:
        return self.db.scalars(
            select(KnowledgeAnswer.id).where(
                KnowledgeAnswer.follow_up_question_id.in_([q.id for q in questions])
            )
        ).first() is not None

    # ---------- simpan ----------

    def complete(
        self,
        extracted_content_id: int,
        reviewer: str,
        answers: dict[int, str],
        extra_info: str | None = None,
    ) -> dict:
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise BusinessRuleError("Nama pemeriksa wajib diisi.")

        _, version, _ = self._load(extracted_content_id)
        interview = self._ensure_interview(version.id)

        questions = self._questions(interview.id)
        known = {q.id for q in questions}
        unknown = set(answers) - known
        if unknown:
            raise BusinessRuleError("Ada jawaban untuk pertanyaan yang tidak dikenal.")

        extra = (extra_info or "").strip()
        extra_question = next((q for q in questions if q.question_order == EXTRA_INFO_ORDER), None)
        if extra and extra_question is None:
            extra_question = FollowUpQuestion(
                knowledge_interview_id=interview.id, question_text=EXTRA_INFO_QUESTION,
                question_order=EXTRA_INFO_ORDER,
            )
            self.db.add(extra_question)
            self.db.flush()
            questions.append(extra_question)

        answered = 0
        for question in questions:
            text = extra if question is extra_question else (answers.get(question.id) or "").strip()
            self._replace_answer(question, text[:5000], reviewer)
            answered += bool(text)

        interview.status = "completed"
        self.db.commit()

        # Satu langkah: setujui teks lalu masukkan ke pencarian.
        review = self._reviews()
        review.approve(extracted_content_id, reviewer=reviewer,
                       note=f"Diperiksa lewat tanya-jawab ({answered} jawaban).")
        result = self._ingestion().ingest_extracted_content(extracted_content_id)

        return {
            "extracted_content_id": extracted_content_id,
            "answered": answered,
            "chunk_count": result["chunk_count"],
            "status": "ready",
            "interview": self._view(interview, None),
        }

    def _replace_answer(self, question: FollowUpQuestion, text: str, reviewer: str) -> None:
        for old in self.db.scalars(
            select(KnowledgeAnswer).where(KnowledgeAnswer.follow_up_question_id == question.id)
        ).all():
            self.db.delete(old)
        if text:
            self.db.add(KnowledgeAnswer(
                follow_up_question_id=question.id, answer_text=text,
                contributor=reviewer, review_status="approved",
            ))
            question.status = "answered"
        else:
            question.status = "skipped"

    # ---------- dipakai ingestion ----------

    def knowledge_chunks_for_version(self, document_version_id: int) -> list[dict]:
        """Jawaban pemeriksa yang ikut dimasukkan ke pencarian."""
        interview = self._interview_for(document_version_id)
        if interview is None:
            return []
        version = self.db.get(DocumentVersion, document_version_id)
        document = self.db.get(Document, version.document_id)

        rows = self.db.execute(
            select(FollowUpQuestion, KnowledgeAnswer)
            .join(KnowledgeAnswer, KnowledgeAnswer.follow_up_question_id == FollowUpQuestion.id)
            .where(FollowUpQuestion.knowledge_interview_id == interview.id)
            .where(KnowledgeAnswer.review_status == "approved")
            .order_by(FollowUpQuestion.question_order)
        ).all()

        chunks = []
        for question, answer in rows:
            label = ("info tambahan" if question.question_order == EXTRA_INFO_ORDER
                     else f"pertanyaan {question.question_order}")
            chunks.append({
                "content": knowledge_chunk_text(document.title, question.question_text,
                                                answer.answer_text, answer.contributor),
                "locator": f"Catatan pemeriksa, {label}",
            })
        return chunks

    # ---------- internal ----------

    def _load(self, extracted_content_id: int):
        row = self.db.execute(
            select(ExtractedContent, DocumentVersion, Document)
            .join(DocumentVersion, DocumentVersion.id == ExtractedContent.document_version_id)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(ExtractedContent.id == extracted_content_id)
        ).first()
        if row is None:
            raise ResourceNotFoundError("Dokumen yang diperiksa tidak ditemukan.")
        return row

    def _interview_for(self, document_version_id: int):
        return self.db.scalars(
            select(KnowledgeInterview)
            .where(KnowledgeInterview.document_version_id == document_version_id)
            .order_by(KnowledgeInterview.id.desc())
        ).first()

    def _questions(self, interview_id: int) -> list[FollowUpQuestion]:
        return list(self.db.scalars(
            select(FollowUpQuestion)
            .where(FollowUpQuestion.knowledge_interview_id == interview_id)
            .order_by(FollowUpQuestion.question_order)
        ).all())

    def _view(self, interview: KnowledgeInterview, generated_by: str | None) -> dict:
        questions = self._questions(interview.id)
        answers = {
            a.follow_up_question_id: a
            for a in self.db.scalars(
                select(KnowledgeAnswer).where(
                    KnowledgeAnswer.follow_up_question_id.in_([q.id for q in questions] or [0])
                )
            ).all()
        }
        main = [q for q in questions if q.question_order != EXTRA_INFO_ORDER]
        extra = next((q for q in questions if q.question_order == EXTRA_INFO_ORDER), None)
        if generated_by is None and main:
            texts = [q.question_text for q in main]
            generated_by = "template" if texts == TEMPLATE_QUESTIONS else "model"
        return {
            "interview_id": interview.id,
            "status": interview.status,
            "generated_by": generated_by,
            "questions": [
                {
                    "id": q.id,
                    "order": q.question_order,
                    "text": q.question_text,
                    "answer": answers[q.id].answer_text if q.id in answers else "",
                }
                for q in main
            ],
            "extra_info": answers[extra.id].answer_text if extra and extra.id in answers else "",
        }

    def _reviews(self):
        if self._review_service is None:
            from app.services.review_service import ReviewService

            self._review_service = ReviewService(self.db)
        return self._review_service

    def _ingestion(self):
        if self._ingestion_service is None:
            from app.services.ingestion_service import IngestionService

            self._ingestion_service = IngestionService(self.db)
        return self._ingestion_service

    def close(self) -> None:
        if self._review_service is not None:
            self._review_service.close()
        if self._ingestion_service is not None:
            self._ingestion_service.qdrant_service.close()
