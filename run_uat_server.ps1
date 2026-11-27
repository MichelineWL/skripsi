# Menjalankan server khusus UAT dengan database, indeks, dan berkas yang
# terpisah dari dca.db. Data UAT ada di folder uat\ (tidak di-commit).
#
#   .\run_uat_server.ps1            # server di http://127.0.0.1:8010
#   .\run_uat_server.ps1 -Port 8020

param([int]$Port = 8010)

$root = $PSScriptRoot
New-Item -ItemType Directory -Force (Join-Path $root "uat") | Out-Null

$env:DATABASE_URL = "sqlite:///./uat/uat.db"
$env:QDRANT_PATH = "uat/qdrant"
$env:QDRANT_COLLECTION_NAME = "uat_fkd_chunks"
$env:SOURCE_STORAGE_PATH = "uat/sources"
$env:ANSWER_LOG_PATH = "uat/answer_logs.jsonl"
$env:UAT_RESPONSE_PATH = "uat_responses/responses.jsonl"
# Daftar acuan checklist untuk korpus FKD.
$env:CHECKLIST_REQUIRED_TYPES = '["struktur_panitia","timeline","alur_kerja","notulensi_evaluasi","catatan_handover","laporan_keuangan","kontak_vendor"]'
$env:OPENBLAS_NUM_THREADS = "1"

Push-Location $root
try {
    & .\.venv\Scripts\python.exe -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Migrasi database UAT gagal." }
    & .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port $Port
}
finally {
    Pop-Location
}
