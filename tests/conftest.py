import pytest

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
import app.models


@event.listens_for(Engine, "connect")
def _enforce_foreign_keys(dbapi_connection, _record):
    # Postgres (deploy) menegakkan foreign key; SQLite tes dibuat sama ketatnya.
    if type(dbapi_connection).__module__.startswith("sqlite3"):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")


@pytest.fixture(autouse=True)
def no_real_ocr(monkeypatch):
    # Tes tidak boleh memanggil Gemini; tes OCR memberi OcrService palsu.
    from app.core.config import settings
    monkeypatch.setattr(settings, "ocr_enabled", False)


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()