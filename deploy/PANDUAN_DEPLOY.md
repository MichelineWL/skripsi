# Panduan deploy ke Vercel + Supabase + Qdrant Cloud

Aplikasi tetap bisa jalan lokal seperti biasa (`run_uat_server.ps1`).
Mode cloud aktif hanya jika variabel di bawah diisi.

| Bagian | Lokal | Cloud |
|---|---|---|
| Database | SQLite `uat/uat.db` | Supabase Postgres (`DATABASE_URL`) |
| Berkas asli | folder `uat/sources` | Supabase Storage, bucket privat `sources` |
| Indeks pencarian | Qdrant lokal `uat/qdrant` | Qdrant Cloud (`QDRANT_URL`) |
| Log tanya-jawab, peserta, jawaban UAT | berkas `.jsonl` | tabel `research_records` |

Unggahan di cloud dikirim langsung dari browser ke Supabase (tautan
sementara), jadi batas 4,5 MB Vercel tidak berlaku; batas aplikasi tetap 25 MB.

## 1. Siapkan akun (sekali)

1. **Supabase** (supabase.com), buat project, region Northeast Asia (Tokyo); Vercel ikut di Tokyo (hnd1) di vercel.json.
   - Storage > New bucket > nama `sources`, **jangan** dicentang Public.
   - Connect > **Session pooler** > salin connection string (port 5432),
     ganti `[YOUR-PASSWORD]` dengan password database.
   - Project Settings > API: salin **Project URL** dan **service_role key**
     (rahasia, jangan dibagikan atau di-commit).
2. **Qdrant Cloud** (cloud.qdrant.io), buat Free cluster, region terdekat.
   Salin **Endpoint** (berakhiran `:6333`) dan buat **API key**.
3. **Vercel** (vercel.com), login dengan GitHub.

## 2. Isi database cloud dan pindahkan data (di laptop, PowerShell)

Jalankan `reset_uat.ps1` dulu jika ingin data UAT yang bersih. Lalu:

```powershell
$env:DATABASE_URL = "postgresql://postgres.xxxx:PASSWORD@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres"
$env:SUPABASE_URL = "https://xxxx.supabase.co"
$env:SUPABASE_SERVICE_KEY = "..."
$env:QDRANT_URL = "https://xxxx.cloud.qdrant.io:6333"
$env:QDRANT_API_KEY = "..."
$env:QDRANT_COLLECTION_NAME = "uat_fkd_chunks"

.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe deploy\migrate_to_cloud.py --source-db uat/uat.db `
    --source-files uat/sources --source-qdrant uat/qdrant --source-collection uat_fkd_chunks `
    --answer-log uat/answer_logs.jsonl --uat-responses uat_responses/responses.jsonl
```

Skrip hanya membaca data lokal; tidak ada yang diubah di laptop. Tutup
jendela PowerShell setelahnya agar variabel di atas hilang.

## 3. Deploy di Vercel

1. Add New > Project > pilih repo GitHub > Import.
2. Environment Variables, isi:

| Nama | Nilai |
|---|---|
| `DATABASE_URL` | connection string Session pooler |
| `SUPABASE_URL` | Project URL |
| `SUPABASE_SERVICE_KEY` | service_role key |
| `QDRANT_URL`, `QDRANT_API_KEY` | dari Qdrant Cloud |
| `QDRANT_COLLECTION_NAME` | `uat_fkd_chunks` |
| `GEMINI_API_KEY` | sama dengan di `.env` |
| `CHECKLIST_REQUIRED_TYPES` | salin dari `run_uat_server.ps1` |
| `UAT_EXPORT_TOKEN` | token rahasia untuk unduh jawaban UAT |
| `DEBUG` | `false` |

3. Deploy. Buka `https://<nama-project>.vercel.app/health`, harus
   `{"status":"healthy"}`.

Setiap `git push` ke `main` akan men-deploy ulang otomatis. Jika ada
migrasi database baru, jalankan lagi `alembic upgrade head` dengan
`DATABASE_URL` cloud (langkah 2, baris alembic saja).

## Catatan

- Fungsi Vercel dibatasi 300 detik per permintaan (`vercel.json`). PDF
  hasil scan yang sangat panjang bisa melewati batas OCR ini.
- Free tier Supabase berhenti sementara jika 7 hari tidak dipakai; buka
  dashboard Supabase untuk mengaktifkannya lagi sebelum sesi UAT.
