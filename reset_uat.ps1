# Mengembalikan database UAT ke kondisi awal: hanya 5 dokumen korpus FKD
# (D01-D05), semuanya sudah diperiksa dan siap ditanya.
#
# Data lama TIDAK dihapus: folder uat\ dipindah ke uat_backup\<waktu>\
# (termasuk log jawaban peserta). Jalankan sebelum setiap sesi UAT.
#
#   1. Tutup server UAT dulu (Ctrl+C di jendelanya).
#   2. powershell -ExecutionPolicy Bypass -File .\reset_uat.ps1
#
# Mengisi ulang memakai Gemini untuk embedding (sekitar 7 permintaan).

param(
    [int]$TempPort = 8019,
    # Untuk pengujian skrip saja; biarkan default untuk UAT.
    [string]$DataDir = "",
    [int]$ServerPort = 8010
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

$running = Get-NetTCPConnection -LocalPort $ServerPort -State Listen -ErrorAction SilentlyContinue
if ($running) {
    throw "Server UAT di port $ServerPort masih berjalan. Tekan Ctrl+C di jendela server itu dulu, lalu ulangi."
}
if (-not $DataDir) { $DataDir = Join-Path $root "uat" }
$DataDir = [System.IO.Path]::GetFullPath($DataDir)
$dataUrl = $DataDir -replace "\\", "/"

Push-Location $root
try {
    $uat = $DataDir
    if (Test-Path $uat) {
        $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $backupRoot = Join-Path (Split-Path $uat -Parent) "uat_backup"
        New-Item -ItemType Directory -Force $backupRoot | Out-Null
        $dest = Join-Path $backupRoot $stamp
        Move-Item $uat $dest
        Write-Host "Data UAT lama dipindah ke: $dest"
    }
    New-Item -ItemType Directory -Force $uat | Out-Null

    $env:DATABASE_URL = "sqlite:///$dataUrl/uat.db"
    $env:QDRANT_PATH = Join-Path $uat "qdrant"
    $env:QDRANT_COLLECTION_NAME = "uat_fkd_chunks"
    $env:SOURCE_STORAGE_PATH = Join-Path $uat "sources"
    $env:ANSWER_LOG_PATH = Join-Path $uat "answer_logs.jsonl"
    $env:UAT_RESPONSE_PATH = Join-Path (Split-Path $uat -Parent) "uat_responses/responses.jsonl"
    $env:CHECKLIST_REQUIRED_TYPES = '["struktur_panitia","timeline","alur_kerja","notulensi_evaluasi","catatan_handover","laporan_keuangan","kontak_vendor"]'
    $env:OPENBLAS_NUM_THREADS = "1"

    & $python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Migrasi database UAT gagal." }

    Write-Host "Menyalakan server sementara di port $TempPort untuk mengisi data..."
    $server = Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$TempPort" `
        -WorkingDirectory $root -PassThru -WindowStyle Hidden
    try {
        $ready = $false
        for ($i = 0; $i -lt 60; $i++) {
            Start-Sleep -Seconds 2
            try {
                Invoke-RestMethod "http://127.0.0.1:$TempPort/health" | Out-Null
                $ready = $true
                break
            } catch { }
        }
        if (-not $ready) { throw "Server sementara tidak menyala." }

        & $python evaluation\seed_uat_fkd.py --base-url "http://127.0.0.1:$TempPort"
        if ($LASTEXITCODE -ne 0) { throw "Pengisian korpus FKD gagal. Coba jalankan lagi beberapa menit kemudian." }
    }
    finally {
        Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
    }

    Write-Host ""
    Write-Host "Selesai. Database UAT kembali ke 5 dokumen awal (D01-D05)."
    Write-Host "Jalankan server seperti biasa: powershell -ExecutionPolicy Bypass -File .\run_uat_server.ps1"
}
finally {
    Pop-Location
}
