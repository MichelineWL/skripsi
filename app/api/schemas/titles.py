from pydantic import BaseModel, Field


class TitleSuggestion(BaseModel):
    document_id: int
    current_title: str
    # True jika nama sekarang tidak menjelaskan isi (mis. "WhatsApp Image ...").
    generic: bool
    suggestion: str


class DocumentRename(BaseModel):
    title: str = Field(min_length=1, max_length=255)
