from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_index_is_served():
    response = client.get("/")

    assert response.status_code == 200
    assert "Document Continuity Assistant" in response.text


def test_frontend_assets_are_served():
    for path in ("/app.js", "/format.js", "/styles.css"):
        assert client.get(path).status_code == 200


def test_api_routes_take_precedence_over_static_mount():
    assert client.get("/health").json() == {"status": "healthy"}


def test_index_has_two_main_pages_and_hidden_review():
    html = client.get("/").text

    assert 'id="tab-ask"' in html and 'id="tab-docs"' in html
    assert 'id="ask-form"' in html
    # Review hanya muncul di mode peneliti.
    assert 'id="tab-review"' in html and "researcher-only" in html
    assert 'id="tab-search"' not in html


def test_layout_has_sidebar_and_no_context_panel():
    html = client.get("/").text

    assert 'class="sidebar"' in html and 'id="new-chat"' in html
    assert "context-panel" not in html
    # Label periode/divisi/program hanya ada di formulir unggah.
    upload_form = html[html.index('id="upload-form"'):html.index("</form>", html.index('id="upload-form"'))]
    assert 'id="period-select"' in upload_form
