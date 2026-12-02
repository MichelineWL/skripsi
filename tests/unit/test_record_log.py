from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (mendaftarkan tabel)
from app.core.config import settings
from app.core.database import Base
from app.core.record_log import DatabaseRecordLog, JsonlRecordLog, record_log
from app.services.uat_response_service import UatResponseService


def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def test_database_log_keeps_order_and_separates_kinds():
    factory = session_factory()
    answers = DatabaseRecordLog("answer_log", factory)
    other = DatabaseRecordLog("uat_response", factory)

    answers.append({"q": "satu"})
    other.append({"x": 1})
    answers.append({"q": "dua", "teks": "é"})

    assert answers.read() == [{"q": "satu"}, {"q": "dua", "teks": "é"}]
    assert other.read() == [{"x": 1}]


def test_jsonl_log_roundtrip(tmp_path):
    log = JsonlRecordLog(tmp_path / "a" / "log.jsonl")
    assert log.read() == []
    log.append({"a": 1})
    assert log.read() == [{"a": 1}]


def test_record_log_picks_database_for_postgres(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_url", "sqlite:///x.db")
    assert isinstance(record_log("answer_log", tmp_path / "l.jsonl"), JsonlRecordLog)
    assert record_log("answer_log", "") is None

    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://u:p@h/db")
    assert isinstance(record_log("answer_log", tmp_path / "l.jsonl"), DatabaseRecordLog)


def test_uat_service_uses_database_when_postgres(monkeypatch):
    factory = session_factory()
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://u:p@h/db")
    monkeypatch.setattr("app.core.database.SessionLocal", factory)

    service = UatResponseService()
    first = service.register_participant("Dewi")
    second = service.register_participant("Budi")
    service.save({"participant_code": "P01", "answers": {"q1": 5}})

    assert (first["participant_code"], second["participant_code"]) == ("P01", "P02")
    assert service.find_participant("dewi")["participant_code"] == "P01"
    assert service.list_all()[0]["answers"] == {"q1": 5}
