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


GROUP_COUNT = 4


class DuplicateNicknameError(BusinessRuleError):
    pass


def _same_name(a: str | None, b: str | None) -> bool:
    norm = lambda v: " ".join((v or "").split()).casefold()
    return bool(norm(a)) and norm(a) == norm(b)


class UatResponseService:
    def __init__(self, path: str | None = None, participant_path: str | None = None):
        self.path = Path(path if path is not None else settings.uat_response_path)
        # Daftar nama panggilan -> kode peserta disimpan terpisah dari jawaban.
        self.participant_path = (
            Path(participant_path)
            if participant_path is not None
            else self.path.with_name("participants.jsonl")
        )

    def register_participant(self, nickname: str) -> dict:
        """Memberi kode peserta berurutan (P01, P02, ...) dan kelompok 1-4
        secara bergiliran agar jumlah peserta per kelompok seimbang.
        Nama panggilan harus unik karena dipakai untuk masuk ke prototipe."""
        try:
            with _lock:
                registry = self._read_participants()
                if any(_same_name(r.get("nickname"), nickname) for r in registry):
                    raise DuplicateNicknameError(
                        "Nama panggilan ini sudah dipakai peserta lain. "
                        "Tambahkan huruf atau angka, misalnya Dewi2."
                    )
                existing = len(registry)
                number = existing + 1
                record = {
                    "participant_code": f"P{number:02d}",
                    "group": (existing % GROUP_COUNT) + 1,
                    "nickname": nickname,
                    "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                }
                self.participant_path.parent.mkdir(parents=True, exist_ok=True)
                with self.participant_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            raise BusinessRuleError("Pendaftaran peserta gagal. Mohon hubungi peneliti.") from exc
        return {"participant_code": record["participant_code"], "group": record["group"]}

    def list_participants(self) -> list[dict]:
        with _lock:
            return self._read_participants()

    def find_participant(self, nickname: str) -> dict | None:
        """Mencari kode peserta dari nama panggilan (tanpa membedakan huruf
        besar/kecil dan spasi berlebih)."""
        for record in reversed(self.list_participants()):
            if _same_name(record.get("nickname"), nickname):
                return {"participant_code": record["participant_code"], "nickname": record["nickname"]}
        return None

    def find_by_code(self, participant_code: str) -> dict | None:
        code = (participant_code or "").strip().upper()
        for record in self.list_participants():
            if record.get("participant_code") == code:
                return {"participant_code": record["participant_code"], "nickname": record["nickname"]}
        return None

    def _read_participants(self) -> list[dict]:
        if not self.participant_path.is_file():
            return []
        lines = self.participant_path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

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
