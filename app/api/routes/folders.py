from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.schemas.documents import DocumentResponse
from app.api.schemas.folders import (
    DocumentMove,
    FolderCreate,
    FolderDeleted,
    FolderRename,
    FolderResponse,
)
from app.core.database import get_db
from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.services.folder_service import FolderService


router = APIRouter(tags=["Folders"])


def get_folder_service(db: Annotated[Session, Depends(get_db)]) -> FolderService:
    return FolderService(db)


FolderServiceDep = Annotated[FolderService, Depends(get_folder_service)]


def _handle(call):
    try:
        return call()
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except BusinessRuleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/folders/", response_model=list[FolderResponse])
def list_folders(service: FolderServiceDep, organization_id: Annotated[int, Query(gt=0)]):
    return _handle(lambda: service.list(organization_id))


@router.post("/folders/", response_model=FolderResponse, status_code=status.HTTP_201_CREATED)
def create_folder(payload: FolderCreate, service: FolderServiceDep):
    return _handle(lambda: service.create(payload.organization_id, payload.name))


@router.put("/folders/{folder_id}", response_model=FolderResponse)
def rename_folder(folder_id: int, payload: FolderRename, service: FolderServiceDep):
    return _handle(lambda: service.rename(folder_id, payload.name))


@router.delete("/folders/{folder_id}", response_model=FolderDeleted)
def delete_folder(folder_id: int, service: FolderServiceDep):
    return {"moved_documents": _handle(lambda: service.delete(folder_id))}


@router.put("/documents/{document_id}/folder", response_model=DocumentResponse)
def move_document(document_id: int, payload: DocumentMove, service: FolderServiceDep):
    return _handle(lambda: service.move_document(document_id, payload.folder_id))
