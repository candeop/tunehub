"""HTTP-level tests for Fakenodo.

Each test starts a real threaded server on an ephemeral loopback port, so the
client contract is exercised without Docker, Flask or MariaDB.
"""

from threading import Thread

import pytest
import requests

from fakenodo.server import create_server
from fakenodo.store import FakenodoStore

pytestmark = pytest.mark.integration


@pytest.fixture
def fakenodo():
    store = FakenodoStore()
    server = create_server("127.0.0.1", 0, store)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", store
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _create(base, title="Sample dataset"):
    response = requests.post(
        f"{base}/api/deposit/depositions",
        json={"metadata": {"title": title, "description": "A fake deposition"}},
        timeout=5,
    )
    assert response.status_code == 201
    return response.json()


def _upload(base, deposition_id, filename="model.uvl"):
    response = requests.post(
        f"{base}/api/deposit/depositions/{deposition_id}/files",
        data={"name": filename},
        files={"file": (filename, b"features\n\tRoot\n")},
        timeout=5,
    )
    assert response.status_code == 201
    return response.json()


def _publish(base, deposition_id):
    response = requests.post(
        f"{base}/api/deposit/depositions/{deposition_id}/actions/publish",
        timeout=5,
    )
    assert response.status_code == 202
    return response.json()


def test_create_list_get_and_delete_use_the_expected_status_codes(fakenodo):
    base, _store = fakenodo

    assert requests.get(f"{base}/api/deposit/depositions", timeout=5).status_code == 200

    created = _create(base)
    assert created["id"] == 1
    assert created["conceptrecid"]
    assert created["state"] == "draft"
    assert created["doi"] is None

    listed = requests.get(f"{base}/api/deposit/depositions", timeout=5)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [created["id"]]

    fetched = requests.get(f"{base}/api/deposit/depositions/{created['id']}", timeout=5)
    assert fetched.status_code == 200
    assert fetched.json()["metadata"]["title"] == "Sample dataset"

    deleted = requests.delete(f"{base}/api/deposit/depositions/{created['id']}", timeout=5)
    assert deleted.status_code == 204
    assert requests.get(f"{base}/api/deposit/depositions/{created['id']}", timeout=5).status_code == 404


def test_upload_and_publish_mint_a_doi_without_an_access_token(fakenodo):
    base, _store = fakenodo
    created = _create(base)

    uploaded = _upload(base, created["id"], "model.uvl")
    assert uploaded["filename"] == "model.uvl"

    published = _publish(base, created["id"])
    assert published["doi"] == f"10.5072/zenodo.{created['id']}"
    assert published["conceptdoi"] == created["conceptdoi"]

    fetched = requests.get(f"{base}/api/deposit/depositions/{created['id']}", timeout=5).json()
    assert fetched["doi"] == published["doi"]


def test_metadata_edits_keep_the_same_doi_over_http(fakenodo):
    base, _store = fakenodo
    created = _create(base)
    _upload(base, created["id"])
    published = _publish(base, created["id"])

    updated = requests.put(
        f"{base}/api/deposit/depositions/{created['id']}",
        json={"metadata": {"title": "Edited title"}},
        timeout=5,
    )

    assert updated.status_code == 200
    assert updated.json()["doi"] == published["doi"]
    assert updated.json()["metadata"]["title"] == "Edited title"


def test_new_version_with_a_file_changes_the_doi_and_keeps_the_concept(fakenodo):
    base, _store = fakenodo
    created = _create(base)
    _upload(base, created["id"], "model.uvl")
    first = _publish(base, created["id"])

    response = requests.post(
        f"{base}/api/deposit/depositions/{created['id']}/actions/newversion",
        timeout=5,
    )
    assert response.status_code == 201
    new_version = response.json()
    assert new_version["id"] != created["id"]
    assert new_version["state"] == "draft"
    assert new_version["doi"] is None
    assert new_version["conceptrecid"] == first["conceptrecid"]
    assert new_version["conceptdoi"] == first["conceptdoi"]

    _upload(base, new_version["id"], "another.uvl")
    second = _publish(base, new_version["id"])

    assert second["doi"] != first["doi"]
    assert second["conceptdoi"] == first["conceptdoi"]
    assert {file["filename"] for file in second["files"]} == {"model.uvl", "another.uvl"}


def test_published_depositions_reject_direct_file_uploads(fakenodo):
    base, _store = fakenodo
    created = _create(base)
    _publish(base, created["id"])

    response = requests.post(
        f"{base}/api/deposit/depositions/{created['id']}/files",
        data={"name": "late.uvl"},
        files={"file": ("late.uvl", b"data")},
        timeout=5,
    )

    assert response.status_code == 400
    assert "new version" in response.json()["message"]


def test_record_page_renders_the_deposition(fakenodo):
    base, _store = fakenodo
    created = _create(base, "A visible record")
    _publish(base, created["id"])

    response = requests.get(f"{base}/records/{created['id']}", timeout=5)

    assert response.status_code == 200
    assert "A visible record" in response.text
    assert f"10.5072/zenodo.{created['id']}" in response.text


def test_health_and_unknown_routes(fakenodo):
    base, _store = fakenodo

    assert requests.get(f"{base}/health", timeout=5).json()["status"] == "ok"
    assert requests.get(f"{base}/api/deposit/depositions/999", timeout=5).status_code == 404
    assert requests.get(f"{base}/not-a-route", timeout=5).status_code == 404
