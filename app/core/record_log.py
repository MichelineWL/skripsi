"""Catatan tambah-saja (append-only) untuk data penelitian.

Dipakai untuk log tanya-jawab chatbot, daftar peserta UAT, dan jawaban
formulir UAT.

- Lokal (SQLite): satu berkas JSONL per jenis catatan, seperti sebelumnya,
  sehingga reset_uat.ps1 tidak ikut menghapusnya.
- Deploy (Postgres/Supabase): tabel research_records, karena server tanpa
  disk permanen (Vercel) kehilangan berkas setiap kali dimulai ulang.
"""

import json
import threading
from pathlib import Path

from app.core.config import settings

_lock = threading.Lock()


def uses_database() -> bool:
    return not settings.database_url.startswith("sqlite")


class JsonlRecordLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def append(self, record: dict) -> None:
        with _lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def read(self) -> list[dict]:
        with _lock:
            if not self.path.is_file():
                return []
            lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]


class DatabaseRecordLog:
    def __init__(self, kind: str, session_factory=None):
        self.kind = kind
        if session_factory is None:
            from app.core.database import SessionLocal

            session_factory = SessionLocal
        self.session_factory = session_factory

    def append(self, record: dict) -> None:
        from app.models.research_record import ResearchRecord

        with self.session_factory() as db:
            db.add(ResearchRecord(kind=self.kind, payload=json.dumps(record, ensure_ascii=False)))
            db.commit()

    def read(self) -> list[dict]:
        from sqlalchemy import select

        from app.models.research_record import ResearchRecord

        with self.session_factory() as db:
            rows = db.scalars(
                select(ResearchRecord.payload)
                .where(ResearchRecord.kind == self.kind)
                .order_by(ResearchRecord.id)
            ).all()
        return [json.loads(row) for row in rows]


def record_log(kind: str, path: str | Path | None):
    """Catatan untuk satu jenis data; None jika berkas lokal tidak dikonfigurasi."""
    if uses_database():
        return DatabaseRecordLog(kind)
    return JsonlRecordLog(path) if path else None
