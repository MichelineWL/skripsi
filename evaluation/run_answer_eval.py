"""Evaluasi teknis jawaban (Bab 3.6.2).

Mengirim setiap kasus ke endpoint /answers/ yang sedang berjalan, lalu
menyimpan:
- <out>.json : keluaran lengkap per kasus (pertanyaan, status, jawaban,
  sumber dikutip dan terambil, model, versi prompt);
- <out>.csv  : lembar penilaian dengan kolom skor yang diisi penilai
  (skor_jawaban 0-2, skor_dukungan 0-2, sitasi_sesuai, catatan).

Kolom otomatis hanya fakta yang bisa dihitung tanpa menilai isi:
status sesuai harapan, dan apakah sumber wajib ikut terambil/dikutip.
Ketepatan isi jawaban tetap dinilai manusia.

PERHATIAN: setiap kasus yang menemukan bukti memanggil model AI (kuota).

Contoh:
  python evaluation/run_answer_eval.py --organization-id 3 --program-id 7 \
      --out evaluation/results/fkd_run1
"""

import argparse
import csv
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def ask(base_url, payload):
    request = urllib.request.Request(
        base_url.rstrip("/") + "/answers/",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            return json.loads(response.read().decode("utf-8")), None
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')}"
    except urllib.error.URLError as exc:
        return None, f"Tidak dapat menghubungi server: {exc.reason}"
    except (TimeoutError, OSError) as exc:
        # Satu kasus gagal tidak boleh menghentikan seluruh run.
        return None, f"Koneksi terputus atau timeout: {exc}"


def source_codes(sources):
    """Kode dokumen (D01, D02, ...) dari judul sumber."""
    codes = []
    for source in sources:
        title = source.get("document_title", "")
        for token in title.replace("_", " ").split():
            if len(token) == 3 and token[0] == "D" and token[1:].isdigit():
                codes.append(token)
                break
    return codes


def evaluate_case(case, result):
    retrieved = set(source_codes(result["retrieved"]))
    cited = set(source_codes(result["citations"]))
    required = set(case["required_sources"])
    return {
        "status_sesuai": result["status"] == case["expected_status"],
        "sumber_wajib_terambil": sorted(required & retrieved),
        "sumber_wajib_terlewat": sorted(required - retrieved),
        "semua_sumber_wajib_terambil": required <= retrieved,
        "sumber_dikutip": sorted(cited),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--cases", default=str(Path(__file__).with_name("fkd_cases.json")))
    parser.add_argument("--organization-id", type=int, required=True)
    parser.add_argument("--period-id", type=int)
    parser.add_argument("--division-id", type=int)
    parser.add_argument("--program-id", type=int)
    parser.add_argument("--only", nargs="*", help="Jalankan kasus tertentu saja, misalnya T1 T8")
    parser.add_argument("--out", required=True, help="Awalan nama berkas keluaran (tanpa ekstensi)")
    args = parser.parse_args(argv)

    spec = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    cases = [c for c in spec["cases"] if not args.only or c["id"] in args.only]
    context = {
        key: value for key, value in {
            "period_id": args.period_id,
            "division_id": args.division_id,
            "program_id": args.program_id,
        }.items() if value is not None
    }

    run = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "corpus": spec.get("corpus"),
        "cases_file": args.cases,
        "organization_id": args.organization_id,
        "context": context,
        "results": [],
    }

    for case in cases:
        payload = {"question": case["question"], "organization_id": args.organization_id, **context}
        result, error = ask(args.base_url, payload)
        entry = {"case": case, "error": error, "response": result}
        if result:
            entry["auto"] = evaluate_case(case, result)
            print(f"{case['id']}: {result['status']} (harapan {case['expected_status']}), "
                  f"terlewat {entry['auto']['sumber_wajib_terlewat'] or '-'}")
        else:
            print(f"{case['id']}: GAGAL - {error}", file=sys.stderr)
        run["results"].append(entry)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")

    with out.with_suffix(".csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "id", "set", "kategori", "pertanyaan", "status_harapan", "status_sistem", "status_sesuai",
            "sumber_wajib", "sumber_terlewat", "sumber_dikutip", "jawaban", "unsur_wajib",
            "skor_jawaban_0_2", "skor_dukungan_0_2", "sitasi_sesuai_jumlah", "sitasi_total",
            "klaim_tanpa_dukungan", "catatan",
        ])
        for entry in run["results"]:
            case, response, auto = entry["case"], entry["response"] or {}, entry.get("auto", {})
            writer.writerow([
                case["id"], case["set"], case["category"], case["question"], case["expected_status"],
                response.get("status", "ERROR"), auto.get("status_sesuai", ""),
                " ".join(case["required_sources"]), " ".join(auto.get("sumber_wajib_terlewat", [])),
                " ".join(auto.get("sumber_dikutip", [])), response.get("answer", entry["error"]),
                "; ".join(case["required_elements"]),
                "", "", "", len(response.get("citations", [])), "", "",
            ])

    print(f"Disimpan: {out.with_suffix('.json')} dan {out.with_suffix('.csv')}")
    return 0 if all(e["response"] for e in run["results"]) else 1


if __name__ == "__main__":
    sys.exit(main())
