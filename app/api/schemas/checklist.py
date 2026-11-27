from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChecklistDocument(BaseModel):
    document_id: int
    title: str
    approved: bool
    indexed: bool
    has_file: bool


class ChecklistExclusionInfo(BaseModel):
    id: int
    reason: str
    excluded_by: str
    created_at: datetime


class ChecklistItem(BaseModel):
    document_type: str
    label: str
    status: str
    documents: list[ChecklistDocument]
    exclusion: ChecklistExclusionInfo | None


class ChecklistProgram(BaseModel):
    program_id: int
    program_name: str
    program_status: str
    period_id: int
    period_name: str
    division_id: int
    division_name: str
    items: list[ChecklistItem]


class RequiredType(BaseModel):
    document_type: str
    label: str


class UnlabeledDocument(ChecklistDocument):
    document_type: str


class ChecklistResponse(BaseModel):
    required_types: list[RequiredType]
    programs: list[ChecklistProgram]
    summary: dict[str, int]
    unlabeled_documents: list[UnlabeledDocument]


class ExclusionCreate(BaseModel):
    organization_id: int
    program_id: int
    document_type: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=2000)
    excluded_by: str = Field(min_length=1, max_length=100)


class ExclusionResponse(BaseModel):
    id: int
    program_id: int
    document_type: str
    reason: str
    excluded_by: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
