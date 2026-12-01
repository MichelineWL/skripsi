from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas.documents import DocumentResponse
from app.api.schemas.titles import DocumentRename, TitleSuggestion
from app.core.database import get_db
from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.services.title_service import TitleService


router = APIRouter(prefix="/documents", tags=["Documents"])


def get_title_service(db: Annotated[Session, Depends(get_db)]) -> TitleService:
    return TitleService(db)


TitleServiceDep = Annotated[TitleService, Depends(get_title_service)]


def _handle(call):
    try:
        return call()
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except BusinessRuleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{document_id}/title-suggestion", response_model=TitleSuggestion)
def suggest_title(document_id: int, service: TitleServiceDep):
    return _handle(lambda: service.suggest(document_id))


@router.put("/{document_id}/title", response_model=DocumentResponse)
def rename_document(document_id: int, payload: DocumentRename, service: TitleServiceDep):
    return _handle(lambda: service.rename(document_id, payload.title))
