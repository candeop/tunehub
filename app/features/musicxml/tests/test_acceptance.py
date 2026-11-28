"""End-to-end acceptance: a MusicXML dataset can be uploaded, viewed and previewed."""

import io
import os
import shutil
from unittest.mock import patch

import pytest

from app.features.dataset.models import MusicXMLDataset, MusicXMLScore
from app.features.musicxml.tests.test_validation import VALID_MUSICXML


class _FakeZenodoService:
    def __init__(self, *args, **kwargs):
        pass

    def create_new_deposition(self, dataset):
        return {}

    def upload_file(self, *args, **kwargs):
        return {}

    def publish_deposition(self, *args, **kwargs):
        return {}

    def get_doi(self, *args, **kwargs):
        return None


@pytest.mark.integration
def test_musicxml_dataset_round_trip(test_client):
    response = test_client.post(
        "/signup/",
        data={"email": "acceptance@example.com", "password": "secret", "name": "Ada", "surname": "Lovelace"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)

    # Test DB is reset between runs but uploads survive; start from a clean
    # folder for this user so the upload/move steps are deterministic.
    from app.features.auth.repositories import UserRepository

    with test_client.application.app_context():
        user_id = UserRepository().get_by_email("acceptance@example.com").id
    shutil.rmtree(os.path.join("uploads", "temp", str(user_id)), ignore_errors=True)
    shutil.rmtree(os.path.join("uploads", f"user_{user_id}"), ignore_errors=True)

    uploaded = test_client.post(
        "/dataset/file/upload",
        data={"dataset_type": "musicxml", "file": (io.BytesIO(VALID_MUSICXML.encode()), "acceptance.musicxml")},
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 200
    filename = uploaded.get_json()["filename"]

    form_data = {
        "title": "Accepted MusicXML dataset",
        "desc": "End-to-end description",
        "publication_type": "none",
        "publication_doi": "",
        "tags": "musicxml",
        "dataset_type": "musicxml",
        "feature_models-0-uvl_filename": "unused.uvl",
        "feature_models-0-title": "unused",
        "feature_models-0-desc": "unused",
        "feature_models-0-publication_type": "none",
        "feature_models-0-publication_doi": "",
        "feature_models-0-tags": "",
        "musicxml_scores-0-filename": filename,
        "musicxml_scores-0-title": "",
        "musicxml_scores-0-desc": "",
        "musicxml_scores-0-publication_type": "none",
        "musicxml_scores-0-publication_doi": "",
        "musicxml_scores-0-tags": "",
    }

    with patch("app.features.zenodo.services.ZenodoService", _FakeZenodoService):
        response = test_client.post("/dataset/upload", data=form_data, follow_redirects=False)
    assert response.status_code == 200
    assert response.get_json()["message"] == "Everything works!"

    with test_client.application.app_context():
        from app import db

        dataset = MusicXMLDataset.query.first()
        assert dataset is not None
        assert dataset.ds_meta_data.title == "Accepted MusicXML dataset"
        assert len(dataset.items) == 1
        assert isinstance(dataset.items[0], MusicXMLScore)
        assert dataset.items[0].item_meta_data.musicxml_metadata["composers"] == ["Jane Doe"]
        assert dataset.items[0].item_meta_data.title == "Test Movement"
        file_id = dataset.items[0].files[0].id
        dataset.ds_meta_data.dataset_doi = "10.1234/acceptance"
        db.session.commit()

    landing = test_client.get("/doi/10.1234/acceptance/")
    assert landing.status_code == 200
    assert b"MusicXML scores" in landing.data
    assert f"previewMusicXML('{file_id}')".encode() in landing.data

    preview = test_client.get(f"/musicxml/preview/{file_id}")
    assert preview.status_code == 200
    assert preview.get_json()["metadata"]["work_title"] == "Test Work"
