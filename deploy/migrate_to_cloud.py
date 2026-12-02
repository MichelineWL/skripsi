"""Memindahkan data lokal ke layanan cloud, sekali jalan sebelum deploy.

Yang dipindahkan:
1. isi database SQLite -> Postgres Supabase (id tetap sama);
2. berkas asli -> Supabase Storage (file_path diubah ke supabase://...);
3. vektor Qdrant lokal -> Qdrant Cloud (tidak perlu embedding ulang);
4. log JSONL (tanya-jawab, peserta, jawaban UAT) -> tabel research_records.

Syarat: database tujuan sudah dimigrasi (alembic upgrade head) dan masih
kosong. Data lokal tidak diubah sama sekali.

Contoh (PowerShell), dari folder proyek:
    $env:DATABASE_URL = "postgresql://..."      # tujuan
    $env:SUPABASE_URL = "https://xxxx.supabase.co"
    $env:SUPABASE_SERVICE_KEY = "..."
    $env:QDRANT_URL = "https://xxxx.cloud.qdrant.io:6333"
    $env:QDRANT_API_KEY = "..."
    .\\.venv\\Scripts\\python.exe deploy\\migrate_to_cloud.py --source-db uat/uat.db `
        --source-qdrant uat/qdrant --source-collection uat_fkd_chunks --source-files uat/sources `
        --answer-log uat/answer_logs.jsonl --uat-responses uat_responses/responses.jsonl
"""

import argparse
import json
import mimetypes
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine, func, select, text  # noqa: E402

from app.core.config import settings, sqlalchemy_url  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.core.file_store import SupabaseFileStore, is_remote  # noqa: E402
import app.models  # noqa: E402,F401

BATCH = 500


def log(message: str) -> None:
    print(message, flush=True)


def copy_tables(source_engine, target_engine) -> None:
    tables = [t for t in Base.metadata.sorted_tables]
    with target_engine.connect() as target:
        for table in tables:
            count = target.execute(select(func.count()).select_from(table)).scalar()
            if count:
                raise SystemExit(f"Tabel tujuan {table.name} sudah berisi {count} baris. Gunakan database kosong.")

    from sqlalchemy import inspect

    # Database lokal bisa tertinggal migrasi (mis. belum punya file_size):
    # hanya tabel dan kolom yang ada di sumber yang disalin.
    source_inspector = inspect(source_engine)
    source_tables = set(source_inspector.get_table_names())

    copied_ids: dict[str, set] = {}
    with source_engine.connect() as source, target_engine.begin() as target:
        for table in tables:
            rows, skipped, nulled = [], 0, 0
            if table.name not in source_tables:
                log(f"  {table.name}: tidak ada di sumber, dilewati")
                continue
            present = {c["name"] for c in source_inspector.get_columns(table.name)}
            columns = [c for c in table.c if c.name in present]
            for record in source.execute(select(*columns)):
                row = dict(record._mapping)
                # SQLite tidak menegakkan foreign key, jadi bisa ada baris yatim
                # (induknya sudah terhapus). Postgres menolaknya: kolom yang
                # boleh kosong dikosongkan, selain itu barisnya dilewati.
                keep = True
                for column in table.c:
                    for fk in column.foreign_keys:
                        value = row.get(column.name)
                        if value is None or value in copied_ids.get(fk.column.table.name, set()):
                            continue
                        if column.nullable:
                            row[column.name] = None
                            nulled += 1
                        else:
                            keep = False
                if keep:
                    rows.append(row)
                else:
                    skipped += 1
            for start in range(0, len(rows), BATCH):
                target.execute(table.insert(), rows[start:start + BATCH])
            if "id" in table.c:
                copied_ids[table.name] = {row["id"] for row in rows}
            # Lanjutkan penomoran id setelah id terbesar yang disalin.
            if rows and "id" in table.c and target.dialect.name == "postgresql":
                target.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                    f"(SELECT MAX(id) FROM {table.name}))"
                ))
            note = f" ({skipped} baris yatim dilewati, {nulled} rujukan yatim dikosongkan)" if skipped or nulled else ""
            log(f"  {table.name}: {len(rows)} baris{note}")


def upload_files(target_engine, store: SupabaseFileStore, source_root: Path) -> None:
    from app.models.document_version import DocumentVersion

    source_root = source_root.resolve()
    with target_engine.begin() as conn:
        versions = conn.execute(select(DocumentVersion.id, DocumentVersion.document_id, DocumentVersion.file_path)).all()
        uploaded: dict[str, str] = {}
        missing = 0
        for version_id, document_id, raw in versions:
            if is_remote(raw):
                continue
            if raw not in uploaded:
                path = Path(raw)
                if not path.is_absolute():
                    path = ROOT / path
                path = path.resolve()
                if not path.is_file():
                    missing += 1
                    log(f"  PERINGATAN: berkas versi {version_id} tidak ada: {raw}")
                    continue
                try:
                    key = path.relative_to(source_root).as_posix()
                except ValueError:
                    key = f"{document_id}/{path.name}"
                data = path.read_bytes()
                content_type = mimetypes.guess_type(path.name)[0]
                uploaded[raw] = (store.save(key, data, content_type), len(data))
            stored, size = uploaded[raw]
            conn.execute(
                DocumentVersion.__table__.update()
                .where(DocumentVersion.id == version_id)
                .values(file_path=stored, file_size=size)
            )
        log(f"  {len(uploaded)} berkas diunggah, {missing} tidak ditemukan")


def copy_vectors(source_path: Path, collection: str, cloud=None) -> None:
    from qdrant_client import QdrantClient
    from qdrant_client.models import PointStruct

    from app.services.qdrant_service import QdrantService

    # Folder Qdrant lokal dikunci oleh server yang sedang jalan; salin dulu.
    work = Path(tempfile.mkdtemp(prefix="qdrant-copy-"))
    shutil.copytree(source_path, work / "q", ignore=shutil.ignore_patterns(".lock"))
    local = QdrantClient(path=str(work / "q"))
    cloud = cloud or QdrantService()  # QDRANT_URL/QDRANT_API_KEY; membuat koleksi + indeks
    try:
        offset = None
        total = 0
        while True:
            points, offset = local.scroll(collection, limit=128, offset=offset, with_vectors=True, with_payload=True)
            if points:
                cloud.client.upsert(
                    collection_name=cloud.collection_name,
                    points=[PointStruct(id=p.id, vector=p.vector, payload=p.payload) for p in points],
                )
                total += len(points)
            if offset is None:
                break
        log(f"  {total} vektor disalin")
    finally:
        local.close()
        shutil.rmtree(work, ignore_errors=True)


def copy_logs(target_engine, kind_paths: dict[str, Path | None]) -> None:
    from app.models.research_record import ResearchRecord

    with target_engine.begin() as conn:
        for kind, path in kind_paths.items():
            if path is None or not path.is_file():
                continue
            lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            rows = [{"kind": kind, "payload": json.dumps(json.loads(line), ensure_ascii=False)} for line in lines]
            if rows:
                from datetime import datetime, timezone

                now = datetime.now(timezone.utc)
                conn.execute(ResearchRecord.__table__.insert(), [{**r, "created_at": now} for r in rows])
            log(f"  {kind}: {len(rows)} catatan")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source-db", required=True)
    parser.add_argument("--source-files", required=True)
    parser.add_argument("--source-qdrant", required=True)
    parser.add_argument("--source-collection", default="uat_fkd_chunks",
                        help="nama koleksi Qdrant lokal (UAT: uat_fkd_chunks)")
    parser.add_argument("--skip-db", action="store_true",
                        help="database sudah tersalin; lanjutkan dari unggah berkas")
    parser.add_argument("--answer-log")
    parser.add_argument("--uat-responses")
    args = parser.parse_args()

    target_url = sqlalchemy_url(settings.database_url)
    if target_url.startswith("sqlite"):
        raise SystemExit("DATABASE_URL tujuan harus Postgres (Supabase).")
    if not (settings.supabase_url and settings.supabase_service_key and settings.qdrant_url):
        raise SystemExit("Isi SUPABASE_URL, SUPABASE_SERVICE_KEY, dan QDRANT_URL terlebih dahulu.")

    source_engine = create_engine(f"sqlite:///{Path(args.source_db).resolve().as_posix()}")
    target_engine = create_engine(target_url, connect_args={"prepare_threshold": None})

    store = SupabaseFileStore()
    log(f"Supabase: {store.url}")
    if args.skip_db:
        log("1/4 Database dilewati (--skip-db).")
    else:
        log("1/4 Menyalin database...")
        copy_tables(source_engine, target_engine)
    log("2/4 Mengunggah berkas ke Supabase Storage...")
    upload_files(target_engine, store, Path(args.source_files))
    log("3/4 Menyalin vektor ke Qdrant Cloud...")
    copy_vectors(Path(args.source_qdrant), args.source_collection)
    log("4/4 Menyalin log penelitian...")
    responses = Path(args.uat_responses) if args.uat_responses else None
    copy_logs(target_engine, {
        "answer_log": Path(args.answer_log) if args.answer_log else None,
        "uat_response": responses,
        "uat_participant": responses.with_name("participants.jsonl") if responses else None,
    })
    log("Selesai.")


if __name__ == "__main__":
    main()
