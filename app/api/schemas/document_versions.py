from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentVersionCreate(BaseModel):
    file_path: str = Field(min_length=1, max_length=500)
    file_hash: str = Field(min_length=1, max_length=64)


class DocumentVersionStatusUpdate(BaseModel):
    processing_status: str = Field(min_length=1, max_length=50)


class DocumentVersionResponse(BaseModel):
    id: int
    document_id: int
    version_number: int
    file_path: str
    file_hash: str
    uploaded_at: datetime
    processing_status: str

    model_config = ConfigDict(from_attributes=True)

class DirectUploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)


class DirectUploadTicket(BaseModel):
    # False: kirim berkas ke /versions/upload seperti biasa (penyimpanan lokal).
    direct: bool
    upload_url: str | None = None
    upload_key: str | None = None


class DirectUploadComplete(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    upload_key: str = Field(min_length=1, max_length=300)


class DocumentVersionUploadResponse(BaseModel):
    version: DocumentVersionResponse
    extracted_content_id: int | None = None
    extraction_method: str | None = None
    extracted_characters: int | None = None
    extraction_error: str | None = None
