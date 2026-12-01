import json

import pytest

from app.core.exceptions import BusinessRuleError
from app.services.answer_service import (
    NO_EVIDENCE_TEXT,
    UNCITED_WARNING,
    AnswerService,
    GeminiAnswerGenerator,
    build_prompt,
    parse_model_output,
)


def result(title="D01 Struktur", content="Logistik mengurus venue.", locator="Bagian 2", latest=True):
    return {
        "score": 0.8,
        "content": content,
        "locator": locator,
        "page_number": None,
        "source": {
            "document_id": 1,
            "document_title": title,
            "document_type": "struktur",
            "version_number": 1,
            "is_latest_version": latest,
            "period_name": "2027",
            "division_name": "BPH Inti",
            "program_name": "FKD 2027",
        },
    }


class FakeRetrieval:
    def __init__(self, results):
        self.results = results
        self.calls = []

    def search(self, **kwargs):
        self.calls.append(kwargs)
        return {"results": self.results, "filters": {"program_id": kwargs.get("program_id")}}


class FakeGenerator:
    model = "fake-model"

    def __init__(self, payload):
        self.payload = payload if isinstance(payload, str) else json.dumps(payload)
        self.prompts = []

    def generate(self, prompt):
        self.prompts.append(prompt)
        return self.payload


class ExplodingGenerator:
    model = "never"

    def generate(self, prompt):
        raise AssertionError("model must not be called without evidence")


def service(results, generator, tmp_path=None):
    log = str(tmp_path / "log.jsonl") if tmp_path else ""
    return AnswerService(FakeRetrieval(results), generator=generator, log_path=log or None)


def test_no_evidence_does_not_call_model(tmp_path):
    svc = service([], ExplodingGenerator(), tmp_path)

    out = svc.answer("Siapa vendor sound system?", organization_id=1)

    assert out["status"] == "insufficient_evidence"
    assert out["answer"] == NO_EVIDENCE_TEXT
    assert out["citations"] == []


def test_answered_with_valid_citations(tmp_path):
    gen = FakeGenerator({"status": "answered", "answer": "Venue dan konsumsi.", "citations": [1], "missing": ""})
    svc = service([result()], gen, tmp_path)

    out = svc.answer("Apa tugas Logistik?", organization_id=1, program_id=3)

    assert out["status"] == "answered"
    assert out["answer"] == "Venue dan konsumsi."
    assert [c["document_title"] for c in out["citations"]] == ["D01 Struktur"]
    assert out["citations"][0]["locator"] == "Bagian 2"
    assert out["model"] == "fake-model"
    assert svc.retrieval_service.calls[0]["program_id"] == 3


def test_out_of_range_and_duplicate_citations_are_dropped(tmp_path):
    gen = FakeGenerator({"status": "answered", "answer": "x", "citations": [1, 1, 7, "a"]})
    out = service([result()], gen, tmp_path).answer("q", organization_id=1)

    assert [c["number"] for c in out["citations"]] == [1]


def test_answer_without_citation_is_downgraded(tmp_path):
    gen = FakeGenerator({"status": "answered", "answer": "Pasti H-30.", "citations": []})
    out = service([result()], gen, tmp_path).answer("q", organization_id=1)

    assert out["status"] == "partial"
    assert UNCITED_WARNING in out["warnings"]


def test_conflict_status_is_kept(tmp_path):
    gen = FakeGenerator({"status": "conflict", "answer": "H-45 vs H-60", "citations": [1, 2]})
    out = service([result(), result(title="D04 Evaluasi")], gen, tmp_path).answer("q", organization_id=1)

    assert out["status"] == "conflict"
    assert len(out["citations"]) == 2


def test_model_says_insufficient(tmp_path):
    gen = FakeGenerator({"status": "insufficient_evidence", "answer": "", "citations": [], "missing": "nama vendor"})
    out = service([result()], gen, tmp_path).answer("q", organization_id=1)

    assert out["status"] == "insufficient_evidence"
    assert out["answer"] == NO_EVIDENCE_TEXT
    assert out["missing"] == "nama vendor"
    assert out["warnings"] == []


def test_unknown_status_becomes_partial(tmp_path):
    gen = FakeGenerator({"status": "yakin", "answer": "x", "citations": [1]})
    assert service([result()], gen, tmp_path).answer("q", organization_id=1)["status"] == "partial"


def test_unreadable_model_output_raises(tmp_path):
    with pytest.raises(BusinessRuleError):
        service([result()], FakeGenerator("bukan json"), tmp_path).answer("q", organization_id=1)


def test_blank_question_rejected(tmp_path):
    with pytest.raises(BusinessRuleError):
        service([], ExplodingGenerator(), tmp_path).answer("   ", organization_id=1)


def test_every_answer_is_logged(tmp_path):
    gen = FakeGenerator({"status": "answered", "answer": "x", "citations": [1]})
    svc = service([result()], gen, tmp_path)
    svc.answer("satu", organization_id=1)
    service([], ExplodingGenerator(), tmp_path).answer("dua", organization_id=1)

    lines = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()]

    assert [line["question"] for line in lines] == ["satu", "dua"]
    assert lines[0]["cited"][0]["document_title"] == "D01 Struktur"
    assert lines[0]["prompt_version"] == "answer-v3"
    assert lines[1]["status"] == "insufficient_evidence"


def test_prompt_numbers_sources_and_marks_old_versions():
    prompt = build_prompt("Kapan?", [result(), result(title="Timeline", latest=False, locator=None)])

    assert "[1] D01 Struktur (versi 1, terbaru; 2027 / BPH Inti / FKD 2027; bagian: Bagian 2)" in prompt
    assert "[2] Timeline (versi 1, versi lama; 2027 / BPH Inti / FKD 2027)" in prompt
    assert prompt.rstrip().endswith("Kapan?")


@pytest.mark.parametrize("text", [
    '{"status": "answered"}',
    '```json\n{"status": "answered"}\n```',
    'Berikut jawabannya: {"status": "answered"} selesai',
])
def test_parse_model_output_variants(text):
    assert parse_model_output(text)["status"] == "answered"


def test_gemini_generator_sends_system_instruction_and_json_mode():
    class Models:
        def generate_content(self, **kwargs):
            self.kwargs = kwargs
            return type("R", (), {"text": '{"status": "answered"}'})()

    client = type("C", (), {"models": Models()})()
    gen = GeminiAnswerGenerator(client=client, model="m", fallback_models=[])

    assert gen.generate("p") == '{"status": "answered"}'
    sent = client.models.kwargs
    assert sent["model"] == "m"
    assert sent["config"]["response_mime_type"] == "application/json"
    assert sent["config"]["temperature"] == 0
    assert "HANYA" in sent["config"]["system_instruction"]


def test_gemini_failure_is_business_error():
    class Models:
        def generate_content(self, **kwargs):
            raise RuntimeError("429")

    client = type("C", (), {"models": Models()})()
    with pytest.raises(BusinessRuleError):
        GeminiAnswerGenerator(client=client, model="m", fallback_models=[], sleep=lambda s: None).generate("p")


def flaky_client(errors, text='{"status": "answered"}'):
    class Models:
        calls = 0

        def generate_content(self, **kwargs):
            Models.calls += 1
            if errors:
                raise errors.pop(0)
            return type("R", (), {"text": text})()

    return type("C", (), {"models": Models()})(), Models


class FakeApiError(Exception):
    def __init__(self, code):
        super().__init__(f"{code} error")
        self.code = code


def test_gemini_retries_busy_model_then_succeeds():
    client, models = flaky_client([FakeApiError(503), FakeApiError(429)])
    slept = []
    gen = GeminiAnswerGenerator(client=client, model="m", fallback_models=[], sleep=slept.append)

    assert gen.generate("p") == '{"status": "answered"}'
    assert models.calls == 3
    assert slept == [2, 4]


def test_gemini_gives_up_after_max_attempts_with_clear_message():
    client, models = flaky_client([FakeApiError(503)] * 10)
    gen = GeminiAnswerGenerator(client=client, model="m", fallback_models=[], sleep=lambda s: None)

    with pytest.raises(BusinessRuleError, match="sibuk"):
        gen.generate("p")
    assert models.calls == gen.max_attempts


def test_gemini_does_not_retry_not_found():
    client, models = flaky_client([FakeApiError(404)])
    gen = GeminiAnswerGenerator(client=client, model="m", fallback_models=[], sleep=lambda s: None)

    with pytest.raises(BusinessRuleError, match="Gagal menghubungi"):
        gen.generate("p")
    assert models.calls == 1


def test_verify_with_keeps_only_parties_written_in_the_source(tmp_path):
    source = result(content="Vendor tidak tercatat. Bagian sarana kampus dihubungi melalui Sekretaris.")
    gen = FakeGenerator({
        "status": "insufficient_evidence", "answer": "Tidak tercatat.", "citations": [1],
        "verify_with": [
            {"who": "Sekretaris", "source": 1},
            {"who": "sekretaris", "source": 1},      # duplikat
            {"who": "Pak Budi", "source": 1},        # tidak tertulis: dibuang
            {"who": "Ketua", "source": 9},           # sumber di luar jangkauan
            "Finance",                               # format salah
        ],
    })
    out = service([source], gen, tmp_path).answer("Siapa vendor?", organization_id=1)

    assert [v["who"] for v in out["verify_with"]] == ["Sekretaris"]
    assert out["verify_with"][0]["source_number"] == 1
    assert out["verify_with"][0]["document_title"] == "D01 Struktur"


def test_verify_with_is_ignored_for_answered(tmp_path):
    gen = FakeGenerator({"status": "answered", "answer": "x", "citations": [1],
                         "verify_with": [{"who": "Logistik", "source": 1}]})
    out = service([result()], gen, tmp_path).answer("q", organization_id=1)

    assert out["verify_with"] == []


def test_no_evidence_has_empty_verify_with(tmp_path):
    out = service([], ExplodingGenerator(), tmp_path).answer("q", organization_id=1)
    assert out["verify_with"] == []


def test_gemini_daily_quota_is_not_retried_and_says_so():
    class DailyQuota(Exception):
        code = 429

    calls = []

    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            raise DailyQuota("429 RESOURCE_EXHAUSTED quotaId GenerateRequestsPerDayPerProjectPerModel-FreeTier")

    class Client:
        models = Models()

    gen = GeminiAnswerGenerator(client=Client(), model="m", fallback_models=[], sleep=lambda s: None)
    with pytest.raises(BusinessRuleError, match="Kuota harian"):
        gen.generate("p")
    assert len(calls) == 1


def recording_client(behaviour):
    """behaviour: model -> list of errors to raise before succeeding."""
    calls = []

    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs["model"])
            queue = behaviour.get(kwargs["model"], [])
            if queue:
                raise queue.pop(0)
            return type("R", (), {"text": f'{{"by": "{kwargs["model"]}"}}'})()

    return type("C", (), {"models": Models()})(), calls


def test_busy_primary_switches_to_fallback_quickly():
    client, calls = recording_client({"utama": [FakeApiError(503)] * 9})
    gen = GeminiAnswerGenerator(client=client, model="utama", fallback_models=["cadangan"], sleep=lambda s: None)

    assert gen.generate("p") == '{"by": "cadangan"}'
    assert calls == ["utama", "utama", "cadangan"]  # dua kali coba, lalu pindah
    assert gen.last_model == "cadangan"


def test_daily_quota_on_primary_goes_straight_to_fallback():
    quota = FakeApiError(429)
    quota.args = ("429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel-FreeTier",)
    client, calls = recording_client({"utama": [quota]})
    gen = GeminiAnswerGenerator(client=client, model="utama", fallback_models=["cadangan"], sleep=lambda s: None)

    assert gen.generate("p") == '{"by": "cadangan"}'
    assert calls == ["utama", "cadangan"]


def test_primary_used_when_healthy():
    client, calls = recording_client({})
    gen = GeminiAnswerGenerator(client=client, model="utama", fallback_models=["cadangan"])

    gen.generate("p")
    assert calls == ["utama"] and gen.last_model == "utama"


def test_all_models_busy_gives_clear_message():
    client, calls = recording_client({"utama": [FakeApiError(503)] * 9, "cadangan": [FakeApiError(503)] * 9})
    gen = GeminiAnswerGenerator(client=client, model="utama", fallback_models=["cadangan"],
                                sleep=lambda s: None, max_attempts=3)

    with pytest.raises(BusinessRuleError, match="sibuk"):
        gen.generate("p")
    assert calls == ["utama", "utama", "cadangan", "cadangan", "cadangan"]


def test_answer_reports_model_that_actually_answered(tmp_path):
    class Gen:
        model = "utama"
        last_model = "cadangan"

        def generate(self, prompt):
            return '{"status": "answered", "answer": "x", "citations": [1]}'

    out = service([result()], Gen(), tmp_path).answer("q", organization_id=1)
    assert out["model"] == "cadangan"


def test_log_records_participant_and_duration(tmp_path):
    gen = FakeGenerator({"status": "answered", "answer": "x", "citations": [1]})
    service([result()], gen, tmp_path).answer("q", organization_id=1, participant_code="P07")

    line = json.loads((tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert line["participant_code"] == "P07"
    assert isinstance(line["duration_ms"], int) and line["duration_ms"] >= 0


def test_model_failure_is_logged_as_error_then_raised(tmp_path):
    class Broken:
        model = "m"

        def generate(self, prompt):
            raise BusinessRuleError("Model AI sedang sibuk.")

    with pytest.raises(BusinessRuleError):
        service([result()], Broken(), tmp_path).answer("q", organization_id=1, participant_code="P02")

    line = json.loads((tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert line["status"] == "error" and line["participant_code"] == "P02"
    assert "sibuk" in line["answer"]


def test_depleted_prepaid_credits_stop_without_fallback():
    client, calls = recording_client({"utama": [FakeApiError(402)]})
    gen = GeminiAnswerGenerator(client=client, model="utama", fallback_models=["cadangan"], sleep=lambda s: None)

    with pytest.raises(BusinessRuleError, match="Saldo kredit Gemini habis"):
        gen.generate("p")
    assert calls == ["utama"]


class FakePendingRepository:
    def __init__(self, titles, total):
        self.result = (titles, total)

    def pending_review_titles(self, organization_id):
        return self.result


def test_unfinished_answer_mentions_documents_waiting_for_review():
    retrieval = FakeRetrieval([])
    retrieval.source_repository = FakePendingRepository(["Foto notulensi"], 1)
    service = AnswerService(retrieval, generator=None, log_path=None)

    response = service.answer("Berapa porsi konsumsi?", organization_id=1)

    assert response["status"] == "insufficient_evidence"
    assert any("Foto notulensi" in w and "Pemeriksaan" in w for w in response["warnings"])


def test_answered_question_has_no_pending_notice():
    retrieval = FakeRetrieval([result()])
    retrieval.source_repository = FakePendingRepository(["Foto notulensi"], 1)
    gen = FakeGenerator({"status": "answered", "answer": "Venue.", "citations": [1]})
    service = AnswerService(retrieval, generator=gen, log_path=None)

    assert service.answer("Apa tugas Logistik?", organization_id=1)["warnings"] == []
