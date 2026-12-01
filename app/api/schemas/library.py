from datetime import datetime

from pydantic import BaseModel


class LibraryVersion(BaseModel):
    id: int
    version_number: int
    file_name: str
    extension: str
    size_bytes: int | None = None
    uploaded_at: datetime


class LibraryFile(BaseModel):
    document_id: int
    title: str
    document_type: str
    folder_id: int | None = None
    # Nama bawaan ponsel/pemindai: tampilkan ajakan memberi nama yang jelas.
    generic_title: bool = False
    version_count: int
    latest_version: LibraryVersion | None = None
    # Terbaru lebih dulu.
    versions: list[LibraryVersion] = []
    # ready | not_indexed | needs_review | rejected | failed | no_file
    status: str
