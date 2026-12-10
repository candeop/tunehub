"""Application-level integration: upload a dataset against Fakenodo.

No Zenodo account or access token is involved. The Flask test client drives
the real ``/dataset/upload`` route, the application talks HTTP to a real
Fakenodo server, and the resulting DOI/deposition are read back from the
database.
"""

import os

import pytest

from app.features.auth.repositories import UserRepository
from app.features.dataset.repositories import DataSetRepository, DSMetaDataRepository

pytestmark = pytest.mark.integration


def _signup(test_client, email="fakenodo@example.com"):
    response = test_client.post(
        "/signup/",
        data={"email": email, "password": "fakenodo-pass", "name": "Fake", "surname": "Nodo"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        return UserRepository().get_by_email(email).id


def _upload_payload(filename):
    """Form fields posted by the upload page for a single UVL item."""
    return {
        "title": "A dataset uploaded to Fakenodo",
        "desc": "Published without a Zenodo access token.",
        "publication_type": "datamanagementplan",
        "publication_doi": "",
        "dataset_doi": "",
        "tags": "fake, zenodo",
        "dataset_type": "uvl",
        "feature_models-0-uvl_filename": filename,
        "feature_models-0-title": "Sample model",
        "feature_models-0-desc": "A small feature model.",
        "feature_models-0-publication_type": "none",
        "feature_models-0-publication_doi": "",
        "feature_models-0-tags": "model",
        "feature_models-0-version": "1.0.0",
    }


def test_dataset_upload_publishes_to_fakenodo_without_a_token(test_client, fakenodo_server, monkeypatch, tmp_path):
    api_origin, store = fakenodo_server
    monkeypatch.setenv("ZENODO_API_URL", f"{api_origin}/api/deposit/depositions")
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    # Keep every upload artifact inside the test's temporary directory.
    monkeypatch.setitem(test_client.application.config, "UPLOADS_ROOT", str(tmp_path / "uploads"))
    monkeypatch.setitem(test_client.application.config, "UPLOADS_ROOT", str(tmp_path / "uploads"))

    user_id = _signup(test_client)
    temp_dir = tmp_path / "uploads" / "temp" / str(user_id)
    temp_dir.mkdir(parents=True)
    (temp_dir / "model.uvl").write_text("features\n\tRoot\n")

    response = test_client.post("/dataset/upload", data=_upload_payload("model.uvl"))

    assert response.status_code == 200
    assert response.get_json()["message"] == "Everything works!"

    depositions = store.list_depositions()
    assert len(depositions) == 1
    deposition = depositions[0]
    assert deposition["state"] == "published"
    assert deposition["metadata"]["title"] == "A dataset uploaded to Fakenodo"
    assert [file["filename"] for file in deposition["files"]] == ["model.uvl"]

    with test_client.application.app_context():
        meta = DSMetaDataRepository().filter_by_doi(f"10.5072/zenodo.{deposition['id']}")
        assert meta is not None
        assert meta.deposition_id == deposition["id"]
        assert meta.dataset_doi == deposition["doi"]

        dataset = DataSetRepository().get_synchronized(user_id)[0]
        assert dataset.ds_meta_data.dataset_doi == deposition["doi"]
        # The record link follows the configured API origin.
        assert dataset.get_zenodo_url() == f"{api_origin}/records/{deposition['id']}"

    # The successful upload clears the user's temporary files.
    assert not os.path.isdir(temp_dir)
