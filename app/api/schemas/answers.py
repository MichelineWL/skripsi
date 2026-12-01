from pydantic import BaseModel, Field, field_validator


class AnswerRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    organization_id: int = Field(gt=0)
    limit: int | None = Field(default=None, ge=1, le=10)
    period_id: int | None = Field(default=None, gt=0)
    division_id: int | None = Field(default=None, gt=0)
    program_id: int | None = Field(default=None, gt=0)
    # Batasi pencarian ke satu folder dokumen (opsional).
    folder_id: int | None = Field(default=None, gt=0)
    # Kode peserta UAT (mis. "P07"); hanya dicatat di log, bukan data pribadi.
    participant_code: str | None = Field(default=None, max_length=20, pattern=r"^[A-Za-z0-9_-]*$")

    @field_validator("question")
    @classmethod
    def strip_question(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Question cannot be empty.")
        return value


class AnswerSource(BaseModel):
    number: int
    document_id: int
    document_title: str
    document_type: str | None = None
    version_number: int
    is_latest_version: bool = True
    period_name: str | None = None
    division_name: str | None = None
    program_name: str | None = None
    locator: str | None = None
    page_number: int | None = None
    score: float | None = None
    excerpt: str = ""


class VerifyWith(BaseModel):
    who: str
    source_number: int
    document_title: str
    locator: str | None = None


class AnswerResponse(BaseModel):
    question: str
    # answered | partial | insufficient_evidence | conflict
    status: str
    answer: str
    missing: str | None = None
    # Pihak yang tertulis di sumber untuk memastikan informasi (eskalasi).
    verify_with: list[VerifyWith] = []
    warnings: list[str] = []
    citations: list[AnswerSource]
    retrieved: list[AnswerSource]
    model: str | None = None
    prompt_version: str
