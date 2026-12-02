from types import SimpleNamespace

from app.services.retrieval_service import RetrievalService
from app.services.title_match import named_documents

TITLES = {
    1: "D01 Struktur Panitia dan Tugas Divisi FKD 2027",
    2: "D02 Timeline FKD 2027",
    4: "D04 Notulensi Rapat Evaluasi FKD 2026",
    5: "D05 Catatan Handover Ketua FKD 2026",
    6: "FKD D06 Rundown Hari H FKD 2027",
    16: "Notulensi Logistik",
    20: "TO DO - 1 Des",
}


def names(question):
    return [TITLES[i] for i in named_documents(question, TITLES)]


def test_named_title_is_found():
    assert names("isi to do nya apa aja") == ["TO DO - 1 Des"]
    assert names("isi todo apa") == ["TO DO - 1 Des"]
    assert names("apa isi notulensi logistik") == ["Notulensi Logistik"]
    assert names("rundown hari h jam berapa mulai") == ["FKD D06 Rundown Hari H FKD 2027"]
    assert names("catatan handover ketua") == ["D05 Catatan Handover Ketua FKD 2026"]
    assert names("apa isi D04") == ["D04 Notulensi Rapat Evaluasi FKD 2026"]


def test_common_words_do_not_count_as_a_title():
    assert names("kapan FKD 2027 dimulai") == []
    assert names("Apakah ada notulensi terbaru? dari divisi apa?") == []
    assert names("apa saja yang harus dilakukan") == []
    assert names("") == []


def point(pid, version, locator, score=0.5):
    return SimpleNamespace(id=pid, score=score, payload={
        "content": f"isi {pid}", "extracted_content_id": version * 10,
        "document_version_id": version, "chunk_index": 0, "locator": locator,
    })


class Qdrant:
    def __init__(self):
        self.calls = []

    def search(self, query_vector, limit, organization_id, document_version_ids=None):
        self.calls.append(document_version_ids)
        if document_version_ids == [200]:
            return [point("n1", 200, "Catatan pemeriksa, pertanyaan 1", 0.9),
                    point("c1", 200, "page:1", 0.4), point("c2", 200, "page:2", 0.3)]
        return [point("n1", 200, "Catatan pemeriksa, pertanyaan 1", 0.9),
                point("o1", 100, "blok 1", 0.6), point("o2", 100, "blok 2", 0.5)]


class Sources:
    def latest_versions_by_title(self, organization_id, allowed):
        return {10: "Catatan Handover", 20: "TO DO - 1 Des"}, {10: 100, 20: 200}

    def get_by_version_ids(self, ids):
        return {v: {"organization_id": 1, "document_title": "x"} for v in ids}

    def get_unapproved_content_ids(self, ids):
        list(ids)
        return set()


def service(qdrant):
    return RetrievalService(
        embedding_service=SimpleNamespace(embed_text=lambda text: [0.1]),
        qdrant_service=qdrant, source_repository=Sources(),
    )


def test_content_of_named_document_is_added_before_other_results():
    qdrant = Qdrant()
    result = service(qdrant).search("isi to do nya apa aja", organization_id=1, limit=3)

    locators = [r["locator"] for r in result["results"]]
    assert qdrant.calls == [None, [200]]
    # Isi dokumen yang disebut didahulukan, catatan pemeriksa tidak dobel.
    assert locators == ["page:1", "page:2", "Catatan pemeriksa, pertanyaan 1"]


def test_no_extra_search_without_named_title():
    qdrant = Qdrant()
    result = service(qdrant).search("kapan rapat perdana", organization_id=1, limit=3)

    assert qdrant.calls == [None]
    assert len(result["results"]) == 3
