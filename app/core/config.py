import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Document Continuity Assistant"
    app_env: str = "development"
    debug: bool = True

    # Database. Default tetap dca.db; UAT memakai file terpisah lewat
    # variabel lingkungan DATABASE_URL.
    database_url: str = "sqlite:///./dca.db"

    # Gemini
    gemini_api_key: str = ""
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_http_client: str = "httpx"
    # Model untuk menyusun jawaban chat (Gemini, disetujui 2026-11-27).
    gemini_answer_model: str = "gemini-3.8-flash"
    # Dipakai berurutan jika model utama penuh (503) atau kuotanya habis.
    gemini_answer_fallback_models: list[str] = ["gemini-3.5-flash-lite"]
    # OCR Gemini untuk gambar dan halaman PDF hasil foto/scan.
    ocr_enabled: bool = True

    # Jawaban chat
    answer_retrieval_limit: int = 6
    answer_retry_max_attempts: int = 4
    # Log JSONL setiap tanya-jawab untuk evaluasi teknis. Kosongkan
    # untuk mematikan.
    answer_log_path: str = "storage/answer_logs.jsonl"

    # Formulir UAT (/uat/): jawaban peserta disimpan sebagai JSONL di luar
    # folder data UAT agar tidak ikut dipindahkan saat reset.
    uat_response_path: str = "storage/uat_responses.jsonl"
    # Token untuk mengunduh jawaban (GET /uat/responses?token=...). Kosong
    # berarti unduhan dimatikan.
    uat_export_token: str = ""
    # Organisasi korpus FKD yang disalin menjadi ruang kerja tiap peserta.
    uat_template_organization: str = "Himpunan Mahasiswa Teknologi (fiktif)"

    # Embedding rate control
    embedding_batch_size: int = 4
    embedding_tokens_per_minute: int = 24000
    embedding_retry_max_attempts: int = 5

    # Supabase Storage untuk berkas asli (deploy). Kosong = folder lokal.
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_bucket: str = "sources"

    # Qdrant. Jika QDRANT_URL terisi (Qdrant Cloud), qdrant_path diabaikan.
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    qdrant_path: str = "storage/qdrant"
    qdrant_collection_name: str = "dca_chunks"
    qdrant_vector_size: int = 3072

    # Unggahan sumber
    source_storage_path: str = "storage/sources"
    max_upload_size_mb: int = 25

    # Jenis dokumen wajib per program (checklist, FR08). Dicocokkan
    # dengan document_type tanpa membedakan huruf besar/kecil.
    checklist_required_types: list[str] = ["proposal", "sop"]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


def sqlalchemy_url(url: str) -> str:
    """Connection string Supabase ("postgresql://..." atau "postgres://...")
    diarahkan ke driver psycopg 3 yang terpasang."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


settings = Settings()

# Configure Gemini SDK transport before creating its client.
os.environ.setdefault(
    "GOOGLE_GENAI_HTTP_CLIENT",
    settings.gemini_http_client,
)