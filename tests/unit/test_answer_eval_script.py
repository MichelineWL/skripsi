import json
from pathlib import Path

from evaluation.run_answer_eval import evaluate_case, source_codes

CASES = Path(__file__).resolve().parents[2] / "evaluation" / "fkd_cases.json"


def test_source_codes_from_titles():
    sources = [{"document_title": "D01 Struktur Panitia"}, {"document_title": "FKD_D04_Notulensi"}, {"document_title": "Lain"}]
    assert source_codes(sources) == ["D01", "D04"]


def test_evaluate_case_flags_missing_required_sources():
    case = {"expected_status": "answered", "required_sources": ["D03", "D04"]}
    result = {"status": "answered",
              "retrieved": [{"document_title": "D03 Alur"}, {"document_title": "D01 Struktur"}],
              "citations": [{"document_title": "D03 Alur"}]}

    auto = evaluate_case(case, result)

    assert auto["status_sesuai"] is True
    assert auto["sumber_wajib_terlewat"] == ["D04"]
    assert auto["semua_sumber_wajib_terambil"] is False
    assert auto["sumber_dikutip"] == ["D03"]


def test_case_file_is_balanced_between_sets():
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    assert [c["id"] for c in cases] == [f"T{i}" for i in range(1, 11)]
    assert sum(c["set"] == "A" for c in cases) == sum(c["set"] == "B" for c in cases) == 5
    assert {c["expected_status"] for c in cases} <= {"answered", "partial", "insufficient_evidence", "conflict"}


def test_timeout_is_recorded_not_raised(monkeypatch):
    import evaluation.run_answer_eval as runner

    def boom(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(runner.urllib.request, "urlopen", boom)

    result, error = runner.ask("http://x", {"question": "q"})

    assert result is None
    assert "timeout" in error
