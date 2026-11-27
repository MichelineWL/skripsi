from datetime import datetime

from pydantic import BaseModel, Field


class ReviewHistoryItem(BaseModel):
    action: str
    reviewer: str
    note: str | None
    created_at: datetime


class ReviewSummary(BaseModel):
    id: int
    document_id: int
    document_title: str
    document_type: str
    document_version_id: int
    version_number: int
    extraction_method: str
    created_at: datetime
    review_status: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None
    has_correction: bool
    character_count: int
    chunk_count: int


class ReviewDetail(ReviewSummary):
    content: str
    reviewed_content: str | None
    warnings: list[str]
    history: list[ReviewHistoryItem]
    cleanup_warning: str | None = None


class ApproveRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=2000)
    # Diisi hanya jika reviewer mengoreksi teks.
    corrected_content: str | None = None


class RejectRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=100)
    note: str = Field(min_length=1, max_length=2000)
