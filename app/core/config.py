import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Document Continuity Assistant"
    app_env: str = "development"
    debug: bool = True

    # Gemini
    gemini_api_key: str = ""
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_http_client: str = "httpx"
    # Model untuk menyusun jawaban chat. Belum final: perlu dikonfirmasi
    # (lihat Rencana UAT, "Pertanyaan yang perlu dijawab").
    gemini_answer_model: str = "gemini-2.5-flash"

    # Jawaban chat
    answer_retrieval_limit: int = 6
    # Log JSONL setiap tanya-jawab untuk evaluasi teknis. Kosongkan
    # untuk mematikan.
    answer_log_path: str = "storage/answer_logs.jsonl"

    # Embedding rate control
    embedding_batch_size: int = 4
    embedding_tokens_per_minute: int = 24000
    embedding_retry_max_attempts: int = 5

    # Qdrant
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


settings = Settings()

# Configure Gemini SDK transport before creating its client.
os.environ.setdefault(
    "GOOGLE_GENAI_HTTP_CLIENT",
    settings.gemini_http_client,
)