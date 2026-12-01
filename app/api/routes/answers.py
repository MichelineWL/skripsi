from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.schemas.answers import AnswerRequest, AnswerResponse
from app.core.dependencies import get_answer_service
from app.core.exceptions import BusinessRuleError
from app.services.answer_service import AnswerService


router = APIRouter(prefix="/answers", tags=["Answers"])

AnswerServiceDep = Annotated[AnswerService, Depends(get_answer_service)]


@router.post("/", response_model=AnswerResponse)
def ask(payload: AnswerRequest, service: AnswerServiceDep):
    try:
        return service.answer(
            question=payload.question,
            organization_id=payload.organization_id,
            limit=payload.limit,
            period_id=payload.period_id,
            division_id=payload.division_id,
            program_id=payload.program_id,
            participant_code=payload.participant_code,
            folder_id=payload.folder_id,
        )
    except BusinessRuleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
