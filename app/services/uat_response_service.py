"""Penyimpanan jawaban formulir UAT.

Jawaban disimpan sebagai satu baris JSON per pengiriman (JSONL), terpisah dari
basis data sistem supaya tidak ikut dipindahkan saat reset_uat.ps1 dijalankan
sebelum setiap peserta. Isinya hanya memuat kode peserta, bukan nama.
"""

import csv
import io
import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings
from app.core.exceptions import BusinessRuleError

_lock = threading.Lock()


class UatResponseService:
    def __init__(self, path: str | None = None):
        self.path = Path(path if path is not None else settings.uat_response_path)

    def save(self, submission: dict) -> dict:
        record = {
            "id": uuid.uuid4().hex,
            "received_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **submission,
        }
        try:
            with _lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            raise BusinessRuleError("Jawaban gagal disimpan. Mohon hubungi fasilitator.") from exc
        return {"id": record["id"], "received_at": record["received_at"]}

    def list_all(self) -> list[dict]:
        if not self.path.is_file():
            return []
        with _lock:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def to_csv(self) -> str:
        """Satu baris per pengiriman; setiap jawaban menjadi satu kolom."""
        rows = []
        for record in self.list_all():
            row = {k: v for k, v in record.items() if k != "answers"}
            for key, value in (record.get("answers") or {}).items():
                row[key] = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
            rows.append(row)

        columns: list[str] = []
        for row in rows:
            for key in row:
                if key not in columns:
                    columns.append(key)

        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        return buffer.getvalue()
