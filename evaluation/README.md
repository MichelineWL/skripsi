# Evaluasi teknis jawaban (Bab 3.6.2)

`fkd_cases.json` berisi kasus T1–T10 untuk korpus dummy FKD
(`Template-UI/data/dummy-event-fkd`), lengkap dengan status yang diharapkan,
unsur wajib, dan sumber wajib. Kasus ini **dibekukan** untuk evaluasi akhir.
Jangan dipakai untuk memperbaiki prompt. Pakai pertanyaan lain sebagai kasus
pengembangan.

## Menjalankan

1. Masukkan kelima dokumen FKD, setujui teksnya, dan indeks. Judul dokumen
   diawali kodenya (misalnya `D01 Struktur Panitia dan Tugas Divisi`) supaya
   script bisa mencocokkan sumber wajib.
2. Jalankan server (`uvicorn app.main:app`).
3. Jalankan:

```powershell
.venv\Scripts\python.exe evaluation\run_answer_eval.py --organization-id <id> --program-id <id> --out evaluation\results\fkd_run1
```

Setiap kasus yang menemukan bukti memanggil model AI, jadi kuota Gemini
terpakai.

## Hasil

- `fkd_run1.json`: keluaran lengkap, termasuk sumber yang terambil dan dikutip.
- `fkd_run1.csv`: lembar penilaian. Kolom otomatis berisi status sesuai
  harapan dan sumber wajib yang terlewat. Kolom `skor_jawaban_0_2`,
  `skor_dukungan_0_2`, `sitasi_sesuai_jumlah`, dan `klaim_tanpa_dukungan`
  diisi oleh penilai.

Semua tanya-jawab dari halaman Tanya juga tercatat di
`storage/answer_logs.jsonl`.
