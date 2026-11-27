from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.organization_service import OrganizationService
from app.services.period_service import PeriodService
from app.services.division_service import DivisionService
from app.services.program_service import ProgramService
from app.services.document_service import DocumentService
from app.services.document_version_service import DocumentVersionService
from app.services.extraction_service import ExtractionService
from app.services.ingestion_service import IngestionService
from app.services.checklist_service import ChecklistService
from app.services.retrieval_service import RetrievalService
from app.services.review_service import ReviewService
from app.services.upload_service import UploadService

def get_organization_service(
    db: Annotated[Session, Depends(get_db)],
) -> OrganizationService:
    return OrganizationService(db)

def get_period_service(
    db: Annotated[Session, Depends(get_db)],
) -> PeriodService:
    return PeriodService(db)

def get_division_service(
    db: Annotated[Session, Depends(get_db)],
) -> DivisionService:
    return DivisionService(db)

def get_program_service(
    db: Annotated[Session, Depends(get_db)],
) -> ProgramService:
    return ProgramService(db)

def get_document_service(
    db: Annotated[Session, Depends(get_db)],
) -> DocumentService:
    return DocumentService(db)

def get_document_version_service(
    db: Annotated[Session, Depends(get_db)],
) -> DocumentVersionService:
    return DocumentVersionService(db)

def get_extraction_service(
    db: Annotated[Session, Depends(get_db)],
) -> ExtractionService:
    return ExtractionService(db)

def get_ingestion_service(
    db: Annotated[Session, Depends(get_db)],
):
    service = IngestionService(db)

    try:
        yield service
    finally:
        service.qdrant_service.close()

def get_retrieval_service(
    db: Annotated[Session, Depends(get_db)],
):
    service = RetrievalService(db=db)

    try:
        yield service
    finally:
        service.qdrant_service.close()

def get_upload_service(
    db: Annotated[Session, Depends(get_db)],
) -> UploadService:
    return UploadService(db)


def get_review_service(
    db: Annotated[Session, Depends(get_db)],
):
    service = ReviewService(db)

    try:
        yield service
    finally:
        service.close()


def get_checklist_service(
    db: Annotated[Session, Depends(get_db)],
) -> ChecklistService:
    return ChecklistService(db)


def get_answer_service(
    db: Annotated[Session, Depends(get_db)],
):
    from app.services.answer_service import AnswerService

    retrieval = RetrievalService(db=db)

    try:
        yield AnswerService(retrieval_service=retrieval)
    finally:
        retrieval.qdrant_service.close()


def get_library_service(
    db: Annotated[Session, Depends(get_db)],
):
    from app.services.library_service import LibraryService

    return LibraryService(db)


def get_interview_service(
    db: Annotated[Session, Depends(get_db)],
):
    from app.services.interview_service import InterviewService

    service = InterviewService(db)
    try:
        yield service
    finally:
        service.close()
