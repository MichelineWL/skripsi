"""Jawaban berbasis bukti (DR03, DR06; DP2, DP5).

Alur: ambil potongan sumber yang disetujui (RetrievalService), minta model
menjawab HANYA dari potongan itu, lalu periksa sitasinya. Jika tidak ada
potongan yang terambil, model tidak dipanggil sama sekali dan sistem
menyatakan bukti tidak cukup.
"""

import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings
from app.core.exceptions import BusinessRuleError
from app.core.gemini_errors import BILLING_DEPLETED_MESSAGE, is_billing_depleted


logger = logging.getLogger(__name__)

PROMPT_VERSION = "answer-v3"


class AnswerStatus:
    ANSWERED = "answered"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient_evidence"
    CONFLICT = "conflict"

    ALL = (ANSWERED, PARTIAL, INSUFFICIENT, CONFLICT)


NO_EVIDENCE_TEXT = (
    "Informasi ini tidak ditemukan di dokumen yang tersedia. "
    "Tanyakan ke pengurus sebelumnya atau pihak yang bertanggung jawab."
)

UNCITED_WARNING = (
    "Jawaban tidak menyertakan sumber yang valid, jadi tidak dapat diverifikasi."
)

SYSTEM_INSTRUCTION = """Kamu adalah asisten handover organisasi mahasiswa.
Jawab pertanyaan HANYA berdasarkan potongan sumber bernomor yang diberikan.

Aturan:
1. Jangan memakai pengetahuan di luar sumber. Jangan mengarang nama, angka,
   tanggal, alasan, atau kontak yang tidak tertulis.
2. Setiap klaim penting harus didukung sumber. Cantumkan nomor sumber yang
   dipakai pada daftar "citations".
3. Pilih status:
   - "answered": sumber menjawab pertanyaan secara lengkap.
   - "partial": sumber hanya menjawab sebagian; sebutkan bagian yang tidak ada.
   - "insufficient_evidence": sumber tidak memuat jawabannya.
   - "conflict": sumber saling bertentangan; sebutkan masing-masing versi
     beserta sumbernya, jangan memilih salah satu sebagai kebenaran.
4. Jika sumber secara eksplisit menyatakan sesuatu tidak tercatat atau belum
   ada, sampaikan itu apa adanya.
5. Jawab dalam bahasa Indonesia yang singkat dan jelas.
6. Sumber yang bagiannya berlabel "Catatan pemeriksa" adalah keterangan
   tambahan dari manusia yang memeriksa dokumen, bukan isi dokumen asli.
   Jika kamu memakainya, katakan bahwa informasi itu berasal dari catatan
   pemeriksa.
7. Jika status bukan "answered", isi "verify_with" dengan pihak atau peran
   yang TERTULIS di sumber dan relevan untuk memastikan informasi tersebut
   (misalnya peran, divisi, atau forum), tulis persis seperti di sumber,
   beserta nomor sumbernya. Jika sumber tidak menyebut pihak mana pun,
   kosongkan. Jangan menebak pihak yang tidak tertulis.

Balas HANYA dengan JSON:
{"status": "...", "answer": "...", "citations": [1, 2], "missing": "...",
 "verify_with": [{"who": "...", "source": 1}]}
"missing" berisi informasi yang dicari tetapi tidak ada di sumber (kosongkan
jika tidak ada)."""


def build_prompt(question: str, results: list[dict]) -> str:
    blocks = []
    for number, result in enumerate(results, start=1):
        source = result["source"]
        context = " / ".join(
            value for value in (
                source.get("period_name"),
                source.get("division_name"),
                source.get("program_name"),
            ) if value
        )
        header = (
            f"[{number}] {source['document_title']} "
            f"(versi {source['version_number']}"
            f"{', terbaru' if source.get('is_latest_version') else ', versi lama'}"
            f"{'; ' + context if context else ''}"
            f"{'; bagian: ' + result['locator'] if result.get('locator') else ''})"
        )
        blocks.append(f"{header}\n{result['content']}")

    return (
        "SUMBER:\n\n" + "\n\n---\n\n".join(blocks)
        + f"\n\nPERTANYAAN:\n{question}"
    )


def parse_model_output(text: str) -> dict:
    """Ambil objek JSON dari keluaran model (boleh dibungkus ```json)."""
    if not text:
        raise BusinessRuleError("Model tidak mengembalikan jawaban.")

    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fenced:
        cleaned = fenced.group(1)
    elif not cleaned.startswith("{"):
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start:end + 1]

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise BusinessRuleError("Jawaban model tidak dapat dibaca.") from exc

    if not isinstance(data, dict):
        raise BusinessRuleError("Jawaban model tidak dapat dibaca.")

    return data


def _status_code(exc: Exception):
    for attr in ("code", "status_code", "status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    match = re.search(r"\b(429|500|502|503|504)\b", str(exc))
    return int(match.group(1)) if match else None


def _is_daily_quota(exc: Exception) -> bool:
    text = str(exc)
    return "RESOURCE_EXHAUSTED" in text and ("PerDay" in text or "per day" in text)


# Gangguan sementara di sisi model (kuota per menit, server sibuk).
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class GeminiAnswerGenerator:
    """Memanggil Gemini; jika model utama penuh atau kuotanya habis,
    otomatis pindah ke model cadangan (settings.gemini_answer_fallback_models).
    """

    # Model selain yang terakhir dicoba lebih sedikit agar cepat pindah.
    PRIMARY_ATTEMPTS = 2

    def __init__(self, client=None, model: str | None = None, sleep=time.sleep,
                 system_instruction: str | None = None, max_attempts: int | None = None,
                 fallback_models: list[str] | None = None, thinking_level: str | None = None):
        if client is None:
            if not settings.gemini_api_key:
                raise BusinessRuleError("Gemini API key is not configured.")
            from google import genai

            client = genai.Client(api_key=settings.gemini_api_key)

        self.client = client
        self.model = model or settings.gemini_answer_model
        fallbacks = settings.gemini_answer_fallback_models if fallback_models is None else fallback_models
        self.models = list(dict.fromkeys([self.model, *fallbacks]))
        self.max_attempts = max(1, max_attempts or settings.answer_retry_max_attempts)
        # Mis. "low" untuk OCR: transkripsi tidak perlu penalaran panjang dan jauh lebih cepat.
        self.thinking_level = thinking_level
        self._sleep = sleep
        self.system_instruction = system_instruction or SYSTEM_INSTRUCTION
        # Model yang benar-benar menjawab permintaan terakhir.
        self.last_model = None

    def generate(self, prompt: str) -> str:
        last_error = None
        daily_quota = False
        for index, model in enumerate(self.models):
            is_last = index == len(self.models) - 1
            attempts = self.max_attempts if is_last else min(self.PRIMARY_ATTEMPTS, self.max_attempts)
            try:
                text = self._generate_with(model, prompt, attempts)
            except _ModelUnavailable as exc:
                last_error = exc.__cause__
                daily_quota = daily_quota or exc.daily_quota
                if not is_last:
                    logger.warning("Model %s unavailable; switching to fallback %s.", model, self.models[index + 1])
                continue
            self.last_model = model
            return text

        if daily_quota and _status_code(last_error) not in {500, 502, 503, 504}:
            raise BusinessRuleError(
                "Kuota harian model AI sudah habis. Coba lagi besok, "
                "atau aktifkan billing di Google AI Studio."
            ) from last_error
        if _status_code(last_error) in RETRYABLE_STATUS:
            raise BusinessRuleError(
                "Model AI sedang sibuk atau kuota per menit habis. Coba lagi sebentar lagi."
            ) from last_error
        raise BusinessRuleError("Gagal menghubungi model AI.") from last_error

    def _config(self) -> dict:
        config = {
            "system_instruction": self.system_instruction,
            "temperature": 0,
            "response_mime_type": "application/json",
        }
        if self.thinking_level:
            config["thinking_config"] = {"thinking_level": self.thinking_level}
        return config

    def _generate_with(self, model: str, prompt: str, attempts: int) -> str:
        for attempt in range(1, attempts + 1):
            try:
                response = self.client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=self._config(),
                )
                return getattr(response, "text", "") or ""
            except Exception as exc:
                status = _status_code(exc)
                if is_billing_depleted(exc):
                    # Semua model memakai saldo project yang sama.
                    logger.error("Gemini prepaid credits depleted. Model: %s", model)
                    raise BusinessRuleError(BILLING_DEPLETED_MESSAGE) from exc
                if _is_daily_quota(exc):
                    # Kuota harian tidak pulih dengan menunggu beberapa detik.
                    logger.error("Gemini daily quota exhausted. Model: %s", model)
                    raise _ModelUnavailable(daily_quota=True) from exc
                if status in RETRYABLE_STATUS and attempt < attempts:
                    delay = min(2 ** attempt, 20)
                    logger.warning(
                        "Gemini %s returned %s; retrying in %ss (attempt %d/%d).",
                        model, status, delay, attempt, attempts,
                    )
                    self._sleep(delay)
                    continue
                logger.warning("Gemini request failed. Model: %s, status: %s", model, status)
                # 404: model tidak tersedia untuk key ini -> coba cadangan juga.
                raise _ModelUnavailable(daily_quota=False) from exc
        raise _ModelUnavailable(daily_quota=False)  # pragma: no cover


class _ModelUnavailable(Exception):
    def __init__(self, daily_quota: bool):
        super().__init__("model unavailable")
        self.daily_quota = daily_quota


class AnswerService:
    def __init__(
        self,
        retrieval_service,
        generator=None,
        log_path: str | None = None,
    ):
        self.retrieval_service = retrieval_service
        self._generator = generator
        self.log_path = Path(log_path or settings.answer_log_path) if (
            log_path or settings.answer_log_path
        ) else None
        # Lokal: berkas JSONL; deploy (Postgres): tabel research_records.
        from app.core.record_log import JsonlRecordLog, record_log

        self._records = JsonlRecordLog(log_path) if log_path else record_log("answer_log", settings.answer_log_path)

    def _add_pending_notice(self, response: dict, organization_id: int) -> None:
        """Jika jawaban belum lengkap, beri tahu dokumen yang belum diperiksa.

        Isi dokumen baru dipakai chatbot setelah disetujui di Pemeriksaan;
        tanpa pemberitahuan ini pengguna mengira dokumennya tidak terbaca.
        """
        if response["status"] == AnswerStatus.ANSWERED:
            return
        repository = getattr(self.retrieval_service, "source_repository", None)
        if repository is None or not hasattr(repository, "pending_review_titles"):
            return
        try:
            titles, total = repository.pending_review_titles(organization_id)
        except Exception:
            return
        if not total:
            return
        names = ", ".join(f"\"{t}\"" for t in titles)
        more = f" dan {total - len(titles)} lainnya" if total > len(titles) else ""
        response["warnings"].append(
            f"{total} dokumen belum diperiksa ({names}{more}), jadi isinya belum dipakai untuk menjawab. "
            "Setujui dulu di halaman Pemeriksaan, lalu tanyakan lagi."
        )

    @property
    def generator(self):
        # Dibuat saat dibutuhkan: pertanyaan tanpa bukti tidak memerlukan
        # model (dan tidak memerlukan API key).
        if self._generator is None:
            self._generator = GeminiAnswerGenerator()
        return self._generator

    def answer(
        self,
        question: str,
        organization_id: int,
        limit: int | None = None,
        period_id: int | None = None,
        division_id: int | None = None,
        program_id: int | None = None,
        participant_code: str | None = None,
        folder_id: int | None = None,
    ) -> dict:
        question = (question or "").strip()
        if not question:
            raise BusinessRuleError("Pertanyaan tidak boleh kosong.")
        # Konteks log untuk UAT: siapa bertanya dan berapa lama jawabannya.
        self._log_context = {
            "participant_code": (participant_code or "").strip() or None,
            "started": time.monotonic(),
        }

        retrieval = self.retrieval_service.search(
            query=question,
            organization_id=organization_id,
            limit=limit or settings.answer_retrieval_limit,
            period_id=period_id,
            division_id=division_id,
            program_id=program_id,
            **({"folder_id": folder_id} if folder_id is not None else {}),
        )
        results = retrieval["results"]
        retrieved = [self._source_view(number, r) for number, r in enumerate(results, start=1)]

        if not results:
            response = {
                "question": question,
                "status": AnswerStatus.INSUFFICIENT,
                "answer": NO_EVIDENCE_TEXT,
                "missing": question,
                "verify_with": [],
                "warnings": [],
                "citations": [],
                "retrieved": [],
                "model": None,
                "prompt_version": PROMPT_VERSION,
            }
            self._add_pending_notice(response, organization_id)
            self._log(response, organization_id, retrieval.get("filters"))
            return response

        try:
            raw = self.generator.generate(build_prompt(question, results))
        except BusinessRuleError as exc:
            # Hambatan teknis tetap tercatat (Bab 3.6: dibedakan dari kegagalan tugas).
            self._log({
                "question": question, "status": "error", "answer": str(exc), "missing": None,
                "verify_with": [], "warnings": [], "citations": [], "retrieved": retrieved,
                "model": None, "prompt_version": PROMPT_VERSION,
            }, organization_id, retrieval.get("filters"))
            raise
        data = parse_model_output(raw)

        status = data.get("status")
        if status not in AnswerStatus.ALL:
            status = AnswerStatus.PARTIAL

        answer_text = str(data.get("answer") or "").strip()
        missing = str(data.get("missing") or "").strip()
        warnings = []

        cited_numbers = []
        for value in data.get("citations") or []:
            try:
                number = int(value)
            except (TypeError, ValueError):
                continue
            if 1 <= number <= len(results) and number not in cited_numbers:
                cited_numbers.append(number)

        if status == AnswerStatus.INSUFFICIENT:
            if not answer_text:
                answer_text = NO_EVIDENCE_TEXT
        elif not cited_numbers:
            # Klaim tanpa sumber tidak boleh tampil sebagai jawaban pasti.
            status = AnswerStatus.PARTIAL
            warnings.append(UNCITED_WARNING)

        if not answer_text:
            answer_text = NO_EVIDENCE_TEXT
            status = AnswerStatus.INSUFFICIENT

        verify_with = []
        if status != AnswerStatus.ANSWERED:
            verify_with = self._verify_with(data.get("verify_with"), retrieved)

        response = {
            "question": question,
            "status": status,
            "answer": answer_text,
            "missing": missing or None,
            "verify_with": verify_with,
            "warnings": warnings,
            "citations": [retrieved[number - 1] for number in cited_numbers],
            "retrieved": retrieved,
            "model": getattr(self.generator, "last_model", None) or getattr(self.generator, "model", None),
            "prompt_version": PROMPT_VERSION,
        }
        self._add_pending_notice(response, organization_id)
        self._log(response, organization_id, retrieval.get("filters"))
        return response

    @staticmethod
    def _verify_with(items, retrieved: list[dict]) -> list[dict]:
        """Pihak untuk verifikasi, hanya jika namanya benar-benar tertulis
        pada sumber yang dirujuk (DP5: eskalasi tanpa mengarang pihak)."""
        accepted = []
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            who = str(item.get("who") or "").strip()
            try:
                number = int(item.get("source"))
            except (TypeError, ValueError):
                continue
            if not who or not 1 <= number <= len(retrieved):
                continue
            source = retrieved[number - 1]
            if who.lower() not in source["excerpt"].lower():
                continue
            if any(existing["who"].lower() == who.lower() for existing in accepted):
                continue
            accepted.append({
                "who": who,
                "source_number": number,
                "document_title": source["document_title"],
                "locator": source["locator"],
            })
        return accepted[:4]

    @staticmethod
    def _source_view(number: int, result: dict) -> dict:
        source = result["source"]
        return {
            "number": number,
            "document_id": source["document_id"],
            "document_title": source["document_title"],
            "document_type": source.get("document_type"),
            "version_number": source["version_number"],
            "is_latest_version": source.get("is_latest_version", True),
            "period_name": source.get("period_name"),
            "division_name": source.get("division_name"),
            "program_name": source.get("program_name"),
            "locator": result.get("locator"),
            "page_number": result.get("page_number"),
            "score": result.get("score"),
            "excerpt": result.get("content", ""),
        }

    def _log(self, response: dict, organization_id: int, filters) -> None:
        """Simpan setiap tanya-jawab untuk evaluasi (Bab 3.6.2)."""
        if self._records is None:
            return
        context = getattr(self, "_log_context", None) or {}
        started = context.get("started")
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "participant_code": context.get("participant_code"),
            "duration_ms": round((time.monotonic() - started) * 1000) if started else None,
            "organization_id": organization_id,
            "filters": filters,
            "question": response["question"],
            "status": response["status"],
            "answer": response["answer"],
            "missing": response["missing"],
            "verify_with": [v["who"] for v in response.get("verify_with", [])],
            "warnings": response["warnings"],
            "cited": [
                {"number": c["number"], "document_title": c["document_title"], "locator": c["locator"]}
                for c in response["citations"]
            ],
            "retrieved": [
                {"number": r["number"], "document_title": r["document_title"],
                 "locator": r["locator"], "score": r["score"]}
                for r in response["retrieved"]
            ],
            "model": response["model"],
            "prompt_version": response["prompt_version"],
        }
        try:
            self._records.append(record)
        except Exception:
            # Log evaluasi tidak boleh menggagalkan jawaban untuk pengguna.
            logger.warning("Could not write answer log (%s)", self.log_path)
