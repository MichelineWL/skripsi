from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.api.schemas.document_versions import (
    DirectUploadComplete,
    DirectUploadRequest,
    DirectUploadTicket,
    DocumentVersionCreate,
    DocumentVersionStatusUpdate,
    DocumentVersionResponse,
    DocumentVersionUploadResponse,
)
from app.core.dependencies import (
    get_document_version_service,
    get_extraction_service,
    get_upload_service,
)
from app.core.exceptions import (
    BusinessRuleError,
    DuplicateResourceError,
    ResourceNotFoundError,
)
from app.services.document_version_service import DocumentVersionService
from app.services.extraction_service import ExtractionService
from app.services.upload_service import UploadRejectedError, UploadService


router = APIRouter(
    prefix="/documents",
    tags=["Document Versions"],
)


DocumentVersionServiceDep = Annotated[
    DocumentVersionService,
    Depends(get_document_version_service),
]


@router.post(
    "/{document_id}/versions",
    response_model=DocumentVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_document_version(
    document_id: int,
    payload: DocumentVersionCreate,
    service: DocumentVersionServiceDep,
):
    try:
        return service.create(
            document_id=document_id,
            file_path=payload.file_path,
            file_hash=payload.file_hash,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc
    except BusinessRuleError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc


@router.post(
    "/{document_id}/versions/upload",
    response_model=DocumentVersionUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_document_version(
    document_id: int,
    upload_service: Annotated[UploadService, Depends(get_upload_service)],
    extraction_service: Annotated[
        ExtractionService,
        Depends(get_extraction_service),
    ],
    file: UploadFile = File(...),
    extract: bool = True,
):
    try:
        version = upload_service.store_new_version(
            document_id=document_id,
            filename=file.filename,
            stream=file.file,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateResourceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UploadRejectedError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
        ) from exc

    return _extract_after_upload(version, extraction_service, extract)


@router.post(
    "/{document_id}/versions/upload-url",
    response_model=DirectUploadTicket,
)
def request_direct_upload(
    document_id: int,
    payload: DirectUploadRequest,
    upload_service: Annotated[UploadService, Depends(get_upload_service)],
):
    """Saat berkas disimpan di Supabase, browser mengunggah langsung ke
    Supabase lewat tautan sementara (batas ukuran permintaan Vercel 4,5 MB
    tidak berlaku). Di penyimpanan lokal, jawabannya direct=false."""
    try:
        return upload_service.direct_upload_ticket(document_id, payload.filename, payload.size)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UploadRejectedError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except BusinessRuleError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post(
    "/{document_id}/versions/upload-complete",
    response_model=DocumentVersionUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
def complete_direct_upload(
    document_id: int,
    payload: DirectUploadComplete,
    upload_service: Annotated[UploadService, Depends(get_upload_service)],
    extraction_service: Annotated[
        ExtractionService,
        Depends(get_extraction_service),
    ],
    extract: bool = True,
):
    try:
        version = upload_service.complete_direct_upload(
            document_id, payload.filename, payload.upload_key
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateResourceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UploadRejectedError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except BusinessRuleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _extract_after_upload(version, extraction_service, extract)


def _extract_after_upload(version, extraction_service, extract: bool) -> dict:
    response = {"version": version}

    if not extract:
        return response

    # Kegagalan ekstraksi tidak membatalkan unggahan: versi tetap
    # tersimpan dengan status "failed" dan alasannya dilaporkan.
    try:
        extracted = extraction_service.extract(version.id)
    except BusinessRuleError as exc:
        response["extraction_error"] = str(exc)
    else:
        response["extracted_content_id"] = extracted.id
        response["extraction_method"] = extracted.extraction_method
        response["extracted_characters"] = len(extracted.content)

    response["version"] = extraction_service.document_version_repository.get_by_id(
        version.id
    )

    return response


@router.get(
    "/{document_id}/versions",
    response_model=list[DocumentVersionResponse],
)
def get_document_versions(
    document_id: int,
    service: DocumentVersionServiceDep,
):
    try:
        return service.get_all(document_id=document_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.get(
    "/{document_id}/versions/latest",
    response_model=DocumentVersionResponse,
)
def get_latest_document_version(
    document_id: int,
    service: DocumentVersionServiceDep,
):
    try:
        version = service.get_latest(document_id)

        if version is None:
            raise HTTPException(
                status_code=404,
                detail="Document version not found.",
            )

        return version
    except ResourceNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.get(
    "/{document_id}/versions/{version_id}",
    response_model=DocumentVersionResponse,
)
def get_document_version(
    document_id: int,
    version_id: int,
    service: DocumentVersionServiceDep,
):
    try:
        version = service.get_by_id(version_id)

        if version.document_id != document_id:
            raise HTTPException(
                status_code=404,
                detail="Document version not found.",
            )

        return version
    except ResourceNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.put(
    "/{document_id}/versions/{version_id}/status",
    response_model=DocumentVersionResponse,
)
def update_document_version_status(
    document_id: int,
    version_id: int,
    payload: DocumentVersionStatusUpdate,
    service: DocumentVersionServiceDep,
):
    try:
        version = service.get_by_id(version_id)

        if version.document_id != document_id:
            raise HTTPException(
                status_code=404,
                detail="Document version not found.",
            )

        return service.update_processing_status(
            document_version_id=version_id,
            processing_status=payload.processing_status,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc
    except BusinessRuleError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc


@router.delete(
    "/{document_id}/versions/{version_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_document_version(
    document_id: int,
    version_id: int,
    service: DocumentVersionServiceDep,
):
    try:
        version = service.get_by_id(version_id)

        if version.document_id != document_id:
            raise HTTPException(
                status_code=404,
                detail="Document version not found.",
            )

        service.delete(version_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc