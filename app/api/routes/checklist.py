from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.schemas.checklist import (
    ChecklistResponse,
    ExclusionCreate,
    ExclusionResponse,
)
from app.core.dependencies import get_checklist_service
from app.core.exceptions import (
    BusinessRuleError,
    DuplicateResourceError,
    ResourceNotFoundError,
)
from app.services.checklist_service import ChecklistService


router = APIRouter(prefix="/checklist", tags=["Checklist"])

ChecklistServiceDep = Annotated[ChecklistService, Depends(get_checklist_service)]


def _handle(call):
    try:
        return call()
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateResourceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except BusinessRuleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/", response_model=ChecklistResponse)
def get_checklist(
    service: ChecklistServiceDep,
    organization_id: Annotated[int, Query()],
    period_id: Annotated[int | None, Query()] = None,
    division_id: Annotated[int | None, Query()] = None,
    program_id: Annotated[int | None, Query()] = None,
):
    return _handle(
        lambda: service.build(
            organization_id=organization_id,
            period_id=period_id,
            division_id=division_id,
            program_id=program_id,
        )
    )


@router.post(
    "/exclusions",
    response_model=ExclusionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_exclusion(payload: ExclusionCreate, service: ChecklistServiceDep):
    return _handle(
        lambda: service.add_exclusion(
            program_id=payload.program_id,
            document_type=payload.document_type,
            reason=payload.reason,
            excluded_by=payload.excluded_by,
            organization_id=payload.organization_id,
        )
    )


@router.delete("/exclusions/{exclusion_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_exclusion(
    exclusion_id: int,
    service: ChecklistServiceDep,
    organization_id: Annotated[int, Query()],
):
    _handle(lambda: service.remove_exclusion(exclusion_id, organization_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
