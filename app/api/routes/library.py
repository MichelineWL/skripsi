from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from app.api.schemas.library import LibraryFile
from app.core.dependencies import get_library_service
from app.core.exceptions import ResourceNotFoundError
from app.services.library_service import LibraryService
from app.services.preview_service import build_preview


router = APIRouter(prefix="/library", tags=["Library"])

LibraryServiceDep = Annotated[LibraryService, Depends(get_library_service)]


@router.get("/", response_model=list[LibraryFile])
def list_files(service: LibraryServiceDep, organization_id: Annotated[int, Query(gt=0)]):
    return service.list_files(organization_id)


@router.get("/{document_id}/file")
def download_file(
    document_id: int,
    service: LibraryServiceDep,
    version_id: Annotated[int | None, Query(gt=0)] = None,
    download: bool = False,
):
    try:
        path, name = service.file_for_version(document_id, version_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    # PDF/TXT dibuka di tab browser; DOCX/XLSX selalu diunduh oleh browser.
    return FileResponse(
        path,
        filename=name,
        content_disposition_type="attachment" if download else "inline",
    )


@router.get("/{document_id}/preview")
def preview_file(
    document_id: int,
    service: LibraryServiceDep,
    version_id: Annotated[int | None, Query(gt=0)] = None,
):
    try:
        path, name = service.file_for_version(document_id, version_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    preview = build_preview(path)
    query = f"?version_id={version_id}" if version_id else ""
    return {
        "file_name": name,
        "kind": preview["kind"],  # pdf | html | unsupported
        "html": preview["html"],
        "file_url": f"/library/{document_id}/file{query}",
        "download_url": f"/library/{document_id}/file{query}{'&' if query else '?'}download=true",
    }
