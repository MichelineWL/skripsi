from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.schemas.reviews import (
    ApproveRequest,
    CompleteRequest,
    CompleteResponse,
    InterviewView,
    RejectRequest,
    ReviewDetail,
    ReviewSummary,
)
from app.core.dependencies import get_interview_service, get_review_service
from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.services.interview_service import InterviewService
from app.services.review_service import ReviewService


router = APIRouter(
    prefix="/reviews",
    tags=["Extraction Review"],
)

ReviewServiceDep = Annotated[ReviewService, Depends(get_review_service)]
InterviewServiceDep = Annotated[InterviewService, Depends(get_interview_service)]


def _handle(call):
    try:
        return call()
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except BusinessRuleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/", response_model=list[ReviewSummary])
def list_reviews(
    service: ReviewServiceDep,
    organization_id: Annotated[int, Query()],
    status: Annotated[str | None, Query()] = None,
):
    return _handle(lambda: service.list_queue(organization_id, status))


@router.get("/{extracted_content_id}", response_model=ReviewDetail)
def get_review(extracted_content_id: int, service: ReviewServiceDep):
    return _handle(lambda: service.get_detail(extracted_content_id))


@router.post("/{extracted_content_id}/approve", response_model=ReviewDetail)
def approve(
    extracted_content_id: int,
    payload: ApproveRequest,
    service: ReviewServiceDep,
):
    return _handle(
        lambda: service.approve(
            extracted_content_id,
            reviewer=payload.reviewer,
            note=payload.note,
            corrected_content=payload.corrected_content,
        )
    )


@router.post("/{extracted_content_id}/reject", response_model=ReviewDetail)
def reject(
    extracted_content_id: int,
    payload: RejectRequest,
    service: ReviewServiceDep,
):
    return _handle(
        lambda: service.reject(
            extracted_content_id,
            reviewer=payload.reviewer,
            note=payload.note,
        )
    )


@router.post("/{extracted_content_id}/interview", response_model=InterviewView)
def start_interview(extracted_content_id: int, service: InterviewServiceDep):
    """Membuka pemeriksaan; pertanyaan AI dibuat lewat endpoint questions."""
    return _handle(lambda: service.start(extracted_content_id))


@router.post("/{extracted_content_id}/interview/questions", response_model=InterviewView)
def generate_interview_questions(
    extracted_content_id: int,
    service: InterviewServiceDep,
    regenerate: Annotated[bool, Query()] = False,
):
    """Minta AI menyusun tiga pertanyaan tentang hal yang belum tertulis."""
    return _handle(lambda: service.generate_questions(extracted_content_id, regenerate=regenerate))


@router.post("/{extracted_content_id}/complete", response_model=CompleteResponse)
def complete_review(
    extracted_content_id: int,
    payload: CompleteRequest,
    service: InterviewServiceDep,
):
    """Simpan jawaban, setujui dokumen, lalu masukkan ke pencarian."""
    return _handle(
        lambda: service.complete(
            extracted_content_id,
            reviewer=payload.reviewer,
            answers={a.question_id: a.answer for a in payload.answers},
            extra_info=payload.extra_info,
        )
    )
