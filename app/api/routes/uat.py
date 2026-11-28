import json
import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import BusinessRuleError
from app.services.uat_response_service import DuplicateNicknameError, UatResponseService
from app.services.uat_workspace_service import UatWorkspaceService

router = APIRouter(prefix="/uat", tags=["UAT"])

MAX_ANSWERS_BYTES = 200_000


class UatSubmission(BaseModel):
    participant_code: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    group: int = Field(ge=1, le=4)
    consent: bool
    form_version: str = Field(max_length=40)
    started_at: str | None = Field(default=None, max_length=40)
    submitted_at: str | None = Field(default=None, max_length=40)
    answers: dict[str, Any]

    @field_validator("participant_code")
    @classmethod
    def upper_code(cls, value):
        return value.upper()

    @field_validator("consent")
    @classmethod
    def must_consent(cls, value):
        if not value:
            raise ValueError("Persetujuan partisipasi wajib diberikan.")
        return value

    @field_validator("answers")
    @classmethod
    def limit_size(cls, value):
        if len(json.dumps(value, ensure_ascii=False).encode("utf-8")) > MAX_ANSWERS_BYTES:
            raise ValueError("Jawaban terlalu panjang.")
        return value


class ParticipantRegistration(BaseModel):
    nickname: str = Field(min_length=1, max_length=40)

    @field_validator("nickname")
    @classmethod
    def clean_nickname(cls, value):
        value = " ".join(value.split())
        if not value:
            raise ValueError("Isi inisial atau nama panggilan.")
        return value


class WorkspaceRequest(BaseModel):
    # Kosong untuk tamu (misalnya demo peneliti): memakai korpus templat.
    participant_code: str | None = Field(default=None, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")


def get_uat_response_service():
    return UatResponseService()


ServiceDep = Annotated[UatResponseService, Depends(get_uat_response_service)]


def get_uat_workspace_service(db: Annotated[Session, Depends(get_db)]):
    return UatWorkspaceService(db)


WorkspaceDep = Annotated[UatWorkspaceService, Depends(get_uat_workspace_service)]


def _require_token(token: str | None) -> None:
    # Unduhan jawaban hanya untuk peneliti. Tanpa token yang diatur di
    # server, unduhan dimatikan sama sekali.
    expected = settings.uat_export_token
    if not expected or not token or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=404, detail="Not Found")


@router.post("/participants", status_code=201)
def register(payload: ParticipantRegistration, service: ServiceDep):
    try:
        return service.register_participant(payload.nickname)
    except DuplicateNicknameError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except BusinessRuleError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/participants/lookup")
def lookup_participant(service: ServiceDep, nickname: Annotated[str, Query(min_length=1, max_length=40)]):
    """Dipakai prototipe untuk mengenali peserta dari nama panggilannya."""
    found = service.find_participant(nickname)
    if found is None:
        raise HTTPException(status_code=404, detail="Nama ini belum terdaftar di formulir UAT.")
    return found


@router.post("/workspaces")
def open_workspace(payload: WorkspaceRequest, service: ServiceDep, workspaces: WorkspaceDep):
    """Ruang kerja prototipe untuk peserta: salinan korpus FKD milik peserta itu."""
    try:
        if not payload.participant_code:
            return {"organization_id": workspaces.template().id, "created": False}
        found = service.find_by_code(payload.participant_code)
        if found is None:
            raise HTTPException(status_code=404, detail="Kode peserta belum terdaftar di formulir UAT.")
        return workspaces.ensure(found["participant_code"])
    except BusinessRuleError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/participants")
def export_participants(service: ServiceDep, token: Annotated[str | None, Query()] = None):
    _require_token(token)
    return service.list_participants()


@router.post("/responses", status_code=201)
def submit(payload: UatSubmission, service: ServiceDep):
    try:
        return service.save(payload.model_dump())
    except BusinessRuleError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/responses")
def export_json(service: ServiceDep, token: Annotated[str | None, Query()] = None):
    _require_token(token)
    return service.list_all()


@router.get("/responses.csv", response_class=PlainTextResponse)
def export_csv(service: ServiceDep, token: Annotated[str | None, Query()] = None):
    _require_token(token)
    return PlainTextResponse(
        service.to_csv(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="uat_responses.csv"'},
    )
