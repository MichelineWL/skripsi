"""OCR dengan Gemini Vision untuk gambar dan PDF hasil foto/scan.

Halaman PDF yang tidak memiliki lapisan teks (hasil foto atau scan) dan
berkas gambar dikirim ke Gemini untuk ditranskripsikan. Hasilnya diberi
metode ekstraksi tersendiri dan, seperti hasil ekstraksi lain, harus
diperiksa manusia sebelum dapat dicari chatbot.
"""

from app.core.exceptions import BusinessRuleError

PROMPT_VERSION = "ocr-v2"

OCR_INSTRUCTION = """Kamu adalah mesin OCR untuk dokumen organisasi mahasiswa.
Salin SEMUA teks yang terlihat pada dokumen apa adanya, dalam bahasa aslinya.

Aturan:
1. Jangan meringkas, menerjemahkan, membetulkan, atau menambah isi.
2. Pertahankan urutan baca dari atas ke bawah. Judul tulis di baris sendiri.
3. Tabel: tulis satu baris tabel per baris teks, sel dipisah " | ".
   Baris pertama tabel adalah judul kolom jika ada.
4. Teks yang tidak terbaca tulis sebagai [tidak terbaca]. Jangan menebak
   angka, nama, atau tanggal yang tidak jelas.
5. Teks yang dicoret (garis coret) tulis sebagai [dicoret: teks], misalnya
   "jam [dicoret: 12.00] 17.00". Jangan hilangkan dan jangan gabungkan
   dengan teks penggantinya.
6. Abaikan elemen dekoratif tanpa teks.

Balas HANYA dengan JSON: {"pages": ["teks halaman 1", "teks halaman 2", ...]}
dengan tepat satu elemen untuk setiap halaman, sesuai urutan."""

IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


class OcrService:
    METHOD = "gemini-ocr-paged"

    def __init__(self, generator=None):
        self._generator = generator

    @property
    def generator(self):
        if self._generator is None:
            from app.services.answer_service import GeminiAnswerGenerator

            self._generator = GeminiAnswerGenerator(
                system_instruction=OCR_INSTRUCTION, max_attempts=3, thinking_level="low"
            )
        return self._generator

    @property
    def model(self) -> str | None:
        return getattr(self._generator, "last_model", None)

    def read(self, data: bytes, mime_type: str, page_count: int = 1) -> list[str]:
        """Mengembalikan teks per halaman (panjang list = page_count)."""
        from google.genai import types

        from app.services.answer_service import parse_model_output

        instruction = (
            f"Dokumen ini memiliki {page_count} halaman. "
            f"Kembalikan tepat {page_count} elemen pada \"pages\"."
        )
        raw = self.generator.generate(
            [types.Part.from_bytes(data=data, mime_type=mime_type), instruction]
        )
        pages = parse_model_output(raw).get("pages")
        if not isinstance(pages, list) or not all(isinstance(p, str) for p in pages):
            raise BusinessRuleError("Hasil OCR tidak dapat dibaca.")
        if len(pages) != page_count:
            raise BusinessRuleError(
                f"Hasil OCR berisi {len(pages)} halaman, padahal dokumen {page_count} halaman."
            )
        return [page.strip() for page in pages]
