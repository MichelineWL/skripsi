"""Mengisi database UAT (terpisah dari dca.db) dengan korpus dummy FKD.

Semua langkah lewat API yang sama dengan antarmuka: buat konteks, buat
dokumen, unggah berkas, setujui teks hasil ekstraksi, lalu indeks (memakai
kuota embedding Gemini). Jalankan terhadap server UAT yang baru dan kosong
(lihat run_uat_server.ps1).

    python evaluation/seed_uat_fkd.py --base-url http://127.0.0.1:8010
"""

import argparse
import json
import mimetypes
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

DEFAULT_CORPUS = Path(__file__).resolve().parents[3] / "data" / "dummy-event-fkd"

ORGANIZATION = "Himpunan Mahasiswa Teknologi (fiktif)"
PERIOD = "2027"
DIVISION = "BPH Inti"
PROGRAM = "Festival Karya Digital 2027"

DOCUMENTS = [
    ("D01 Struktur Panitia dan Tugas Divisi FKD 2027", "struktur_panitia", "FKD_D01_Struktur_Panitia_dan_Tugas_Divisi.docx"),
    ("D02 Timeline FKD 2027", "timeline", "FKD_D02_Timeline_FKD_2027.xlsx"),
    ("D03 Alur Kerja Antar Divisi FKD", "alur_kerja", "FKD_D03_Alur_Kerja_Antar_Divisi.docx"),
    ("D04 Notulensi Rapat Evaluasi FKD 2026", "notulensi_evaluasi", "FKD_D04_Notulensi_Evaluasi_FKD_2026.docx"),
    ("D05 Catatan Handover Ketua FKD 2026", "catatan_handover", "FKD_D05_Catatan_Handover_Ketua.docx"),
]

REVIEWER = "Peneliti (seed korpus sintetis)"
REVIEW_NOTE = (
    "Korpus sintetis buatan peneliti. Teks hasil ekstraksi diterima tanpa "
    "koreksi setelah dicocokkan dengan berkas sumber."
)


class Api:
    def __init__(self, base_url):
        self.base = base_url.rstrip("/")

    def _send(self, method, path, body=None, headers=None):
        request = urllib.request.Request(self.base + path, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"{method} {path} gagal: HTTP {exc.code} {exc.read().decode('utf-8', 'replace')}")

    def get(self, path):
        return self._send("GET", path)

    def post(self, path, payload):
        return self._send("POST", path, json.dumps(payload).encode("utf-8"), {"Content-Type": "application/json"})

    def upload(self, path, file_path):
        boundary = uuid.uuid4().hex
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{file_path.name}\"\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8") + file_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
        return self._send("POST", path, body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:8010")
    parser.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    parser.add_argument("--skip-ingest", action="store_true", help="Jangan indeks (tidak memakai kuota)")
    args = parser.parse_args(argv)

    api = Api(args.base_url)
    corpus = Path(args.corpus)
    missing = [name for _, _, name in DOCUMENTS if not (corpus / name).is_file()]
    if missing:
        raise SystemExit(f"Berkas korpus tidak ditemukan di {corpus}: {missing}")

    if any(org["name"] == ORGANIZATION for org in api.get("/organizations/")):
        raise SystemExit("Organisasi FKD sudah ada di database ini. Seed hanya untuk database UAT yang kosong.")

    org = api.post("/organizations/", {"name": ORGANIZATION})
    period = api.post("/periods/", {"organization_id": org["id"], "name": PERIOD})
    division = api.post("/divisions/", {"organization_id": org["id"], "period_id": period["id"], "name": DIVISION})
    program = api.post("/programs/", {
        "organization_id": org["id"], "period_id": period["id"], "division_id": division["id"],
        "name": PROGRAM, "status": "planned",
    })
    context = {"period_id": period["id"], "division_id": division["id"], "program_id": program["id"]}
    print(f"Konteks: organization_id={org['id']} " + " ".join(f"{k}={v}" for k, v in context.items()))

    for title, document_type, file_name in DOCUMENTS:
        document = api.post("/documents/", {
            "organization_id": org["id"], "title": title, "document_type": document_type, **context,
        })
        uploaded = api.upload(f"/documents/{document['id']}/versions/upload?extract=true", corpus / file_name)
        content_id = uploaded["extracted_content_id"]
        if content_id is None:
            raise SystemExit(f"Ekstraksi gagal untuk {file_name}: {uploaded.get('extraction_error')}")

        api.post(f"/reviews/{content_id}/approve", {"reviewer": REVIEWER, "note": REVIEW_NOTE})
        line = f"{title}: {uploaded['extracted_characters']} karakter ({uploaded['extraction_method']}), disetujui"

        if not args.skip_ingest:
            version_id = uploaded["version"]["id"]
            ingested = api.post(
                f"/documents/{document['id']}/versions/{version_id}/extracted-contents/{content_id}/ingest", {}
            )
            line += f", {ingested['chunk_count']} potongan diindeks"
        print(line)

    print(json.dumps({"organization_id": org["id"], **context}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
