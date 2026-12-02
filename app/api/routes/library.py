from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse

from app.api.schemas.library import LibraryFile
from app.core.dependencies import get_library_service
from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.core.file_store import is_remote, store_for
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
        stored, name = service.stored_file(document_id, version_id)
        if is_remote(stored):
            # Berkas di Supabase dikirim langsung oleh Supabase lewat tautan
            # sementara (10 menit); server tidak ikut membawa isinya.
            url = store_for(stored).signed_url(stored, filename=name, download=download)
            return RedirectResponse(url, status_code=307)
        path, name = service.file_for_version(document_id, version_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except BusinessRuleError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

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
        stored, name = service.stored_file(document_id, version_id)
        # PDF dan gambar ditampilkan dari tautan berkas; hanya DOCX/XLSX/TXT
        # yang perlu dibaca server untuk dijadikan HTML.
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if is_remote(stored) and extension in ("pdf", "png", "jpg", "jpeg"):
            preview = {"kind": "pdf" if extension == "pdf" else "image", "html": None}
        else:
            path, name = service.file_for_version(document_id, version_id)
            preview = build_preview(path)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except BusinessRuleError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    query = f"?version_id={version_id}" if version_id else ""
    return {
        "file_name": name,
        "kind": preview["kind"],  # pdf | html | unsupported
        "html": preview["html"],
        "file_url": f"/library/{document_id}/file{query}",
        "download_url": f"/library/{document_id}/file{query}{'&' if query else '?'}download=true",
    }
