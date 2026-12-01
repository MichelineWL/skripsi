from pydantic import BaseModel, Field


class FolderCreate(BaseModel):
    organization_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=100)


class FolderRename(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class FolderResponse(BaseModel):
    id: int
    organization_id: int
    name: str
    document_count: int = 0


class FolderDeleted(BaseModel):
    # Jumlah dokumen yang kini tanpa folder (dokumennya tidak dihapus).
    moved_documents: int


class DocumentMove(BaseModel):
    # null = keluarkan dari folder.
    folder_id: int | None = Field(default=None, gt=0)
