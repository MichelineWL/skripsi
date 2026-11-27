from pydantic import BaseModel, Field, field_validator


class RetrievalRequest(BaseModel):
    query: str = Field(
        min_length=1,
        max_length=1000,
    )

    organization_id: int = Field(
        gt=0,
    )

    limit: int = Field(
        default=3,
        ge=1,
        le=10,
    )

    # Filter konteks opsional (DP1). Dokumen tanpa nilai konteks
    # tersebut tidak ikut ketika filter diisi.
    period_id: int | None = Field(default=None, gt=0)
    division_id: int | None = Field(default=None, gt=0)
    program_id: int | None = Field(default=None, gt=0)
    latest_versions_only: bool = False

    @field_validator("query")
    @classmethod
    def validate_query(cls, value):
        value = value.strip()

        if not value:
            raise ValueError("Query cannot be empty.")

        return value


class SourceMetadata(BaseModel):
    document_id: int
    document_title: str
    document_type: str
    version_number: int
    is_latest_version: bool
    period_id: int | None = None
    period_name: str | None = None
    division_id: int | None = None
    division_name: str | None = None
    program_id: int | None = None
    program_name: str | None = None


class RetrievalResult(BaseModel):
    score: float
    content: str
    extracted_content_id: int | None = None
    document_version_id: int | None = None
    chunk_index: int | None = None
    locator: str | None = None
    page_number: int | None = None
    source: SourceMetadata


class RetrievalFilters(BaseModel):
    period_id: int | None = None
    division_id: int | None = None
    program_id: int | None = None
    latest_versions_only: bool = False


class RetrievalResponse(BaseModel):
    query: str
    result_count: int
    filters: RetrievalFilters = RetrievalFilters()
    # Hasil vektor yang tidak ditampilkan karena sumbernya tidak
    # dapat dilacak (versi terhapus) atau di luar organisasi.
    excluded_count: int = 0
    results: list[RetrievalResult]