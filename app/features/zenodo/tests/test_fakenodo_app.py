"""Application-level integration: upload a dataset against Fakenodo.

No Zenodo account or access token is involved. The Flask test client drives
the real ``/dataset/upload`` route, the application talks HTTP to a real
Fakenodo server, and the resulting DOI/deposition are read back from the
database.
"""

import os
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from app.features.auth.repositories import UserRepository
from app.features.dataset.models import Author, DatasetMetadataChange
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


@pytest.fixture
def published_score(test_client, fakenodo_server, monkeypatch):
    api_origin, store = fakenodo_server
    monkeypatch.setenv("ZENODO_API_URL", f"{api_origin}/api/deposit/depositions")
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    owner_id = _signup(test_client)
    score = Path(__file__).resolve().parents[2] / "musicxml/examples/score1.musicxml"
    score_bytes = score.read_bytes()
    response = test_client.post(
        "/dataset/file/upload",
        data={"dataset_type": "musicxml", "file": (BytesIO(score_bytes), score.name)},
    )
    assert response.status_code == 200
    filename = response.get_json()["filename"]
    response = test_client.post(
        "/dataset/upload",
        data={
            "dataset_type": "musicxml",
            "title": "Original score",
            "desc": "Original description",
            "publication_type": "none",
            "authors-0-name": "Original Author",
            "musicxml_scores-0-filename": filename,
            "musicxml_scores-0-publication_type": "none",
        },
    )
    assert response.status_code == 200, response.get_json()
    with test_client.application.app_context():
        dataset_id = DataSetRepository().get_synchronized(owner_id)[0].id
    original = store.list_depositions()[0]
    return dataset_id, owner_id, original, store, filename, score_bytes


def _metadata_edit(**overrides):
    data = {
        "version": "1.0",
        "title": "Original score",
        "description": "Original description",
        "publication_type": "none",
        "authors-0-name": "Nodo, Fake",
        "authors-1-name": "Original Author",
    }
    data.update(overrides)
    return data


def test_minor_edit_preserves_doi_and_files_and_records_changed_fields(test_client, published_score):
    dataset_id, owner_id, original, store, filename, score_bytes = published_score
    doi_url = f"/doi/{original['doi']}/"
    edit_url = f"/dataset/{dataset_id}/edit"
    assert b"v1.0" in test_client.get(doi_url).data
    form = test_client.get(edit_url)
    assert form.status_code == 200
    assert b"Original Author" in form.data
    assert b'name="authors-__index__-name"' in form.data

    unrelated = {"identifier": "10.1234/another", "relation": "cites"}
    store.update_metadata(original["id"], {**original["metadata"], "related_identifiers": [unrelated]})
    data = _metadata_edit(
        title="Edited score",
        description="First line\r\nSecond line",
        publication_type="article",
        publication_doi="https://doi.org/10.1234/article",
        tags="piano, solo",
        dataset_doi="10.1234/ignored",
        **{"authors-0-name": "New Author", "authors-2-name": "Second Author", "authors-2-affiliation": "US"},
    )
    data.pop("authors-1-name")
    response = test_client.post(edit_url, data=data)
    assert response.status_code == 303
    assert response.location == doi_url
    assert b"v1.1" in test_client.get(doi_url).data

    with test_client.application.app_context():
        dataset = DataSetRepository().get_synchronized(owner_id)[0]
        assert dataset.version == "1.1"
        assert dataset.ds_meta_data.dataset_doi == original["doi"]
        assert dataset.ds_meta_data.deposition_id == original["id"]
        assert dataset.ds_meta_data.description == "First line\nSecond line"
        assert [author.name for author in dataset.ds_meta_data.authors] == ["New Author", "Second Author"]
        assert Author.query.filter_by(name="Original Author").count() == 0
        change = DatasetMetadataChange.query.one()
        assert (change.dataset_id, change.editor_id, change.major_version, change.minor_version) == (
            dataset_id,
            owner_id,
            1,
            1,
        )
        assert change.changed_at is not None
        assert change.changes["title"] == {"old": "Original score", "new": "Edited score"}
        assert change.changes["authors"]["old"] == [
            {"name": "Nodo, Fake", "affiliation": None, "orcid": None},
            {"name": "Original Author", "affiliation": None, "orcid": None},
        ]
        assert change.changes["authors"]["new"][1]["name"] == "Second Author"
        assert set(change.changes) == {"title", "description", "authors", "tags", "publication_type", "publication_doi"}

    updated = store.list_depositions()
    assert len(updated) == 1
    deposition = updated[0]
    assert deposition["doi"] == original["doi"]
    assert deposition["files"] == original["files"]
    assert deposition["state"] == "published"
    assert deposition["metadata"]["version"] == "1.1"
    assert deposition["metadata"]["keywords"] == ["piano", "solo", "uvlhub", "musicxml"]
    assert deposition["metadata"]["creators"] == [
        {"name": "New Author"},
        {"name": "Second Author", "affiliation": "US"},
    ]
    assert deposition["metadata"]["related_identifiers"] == [
        unrelated,
        {"identifier": data["publication_doi"], "relation": "isSupplementTo"},
    ]
    archive = test_client.get(f"/dataset/download/{dataset_id}")
    with ZipFile(BytesIO(archive.data)) as bundle:
        assert bundle.read(f"dataset_{dataset_id}/{filename}") == score_bytes

    data.update(version="1.1", publication_doi="")
    assert test_client.post(edit_url, data=data).status_code == 303
    assert store.get_deposition(original["id"])["metadata"]["related_identifiers"] == [unrelated]
    with test_client.application.app_context():
        changes = DatasetMetadataChange.query.order_by(DatasetMetadataChange.minor_version).all()
        assert [change.minor_version for change in changes] == [1, 2]
        assert changes[1].changes == {"publication_doi": {"old": "https://doi.org/10.1234/article", "new": None}}


def test_only_authenticated_owner_can_edit_a_published_dataset(test_client, published_score):
    dataset_id, _, original, store, _, _ = published_score
    url = f"/dataset/{dataset_id}/edit"
    anonymous = test_client.application.test_client()
    with anonymous.application.app_context():
        assert anonymous.get(url).status_code in (302, 401)
        assert anonymous.post(url, data=_metadata_edit(title="Anonymous")).status_code in (302, 401)

    with anonymous.application.app_context():
        _signup(anonymous, "other@example.com")
    with anonymous.application.app_context():
        assert anonymous.get(url).status_code == 403
        assert anonymous.post(url, data=_metadata_edit(title="Other account")).status_code == 403
        assert b"Edit metadata" not in anonymous.get(f"/doi/{original['doi']}/").data
    assert store.get_deposition(original["id"]) == original


@pytest.mark.parametrize(
    ("data", "status"),
    [
        (_metadata_edit(), 303),
        (_metadata_edit(version="1.9", title="Stale title"), 409),
        (_metadata_edit(title="x" * 121), 400),
        (_metadata_edit(publication_doi="invalid"), 400),
        (_metadata_edit(publication_doi="ftp://example.com/data"), 400),
        (_metadata_edit(**{"authors-0-name": "  "}), 400),
    ],
)
def test_unchanged_invalid_or_stale_edits_do_not_create_versions(test_client, published_score, data, status):
    dataset_id, owner_id, original, store, _, _ = published_score
    assert test_client.post(f"/dataset/{dataset_id}/edit", data=data).status_code == status
    assert store.get_deposition(original["id"]) == original
    with test_client.application.app_context():
        assert DataSetRepository().get_synchronized(owner_id)[0].version == "1.0"
        assert DatasetMetadataChange.query.count() == 0


def test_file_submission_and_missing_csrf_are_rejected(test_client, published_score, monkeypatch):
    dataset_id, _, original, store, _, score_bytes = published_score
    url = f"/dataset/{dataset_id}/edit"
    assert test_client.post(url, data=_metadata_edit(file=(BytesIO(score_bytes), "other.musicxml"))).status_code == 400
    monkeypatch.setitem(test_client.application.config, "WTF_CSRF_ENABLED", True)
    response = test_client.post(url, data=_metadata_edit(title="Missing CSRF"))
    assert response.status_code == 400
    assert store.get_deposition(original["id"]) == original


def test_failed_republication_rolls_back_local_edit_and_can_be_retried(test_client, published_score, monkeypatch):
    dataset_id, owner_id, original, store, _, _ = published_score
    url = f"/dataset/{dataset_id}/edit"

    def fail_publish(_):
        raise RuntimeError("Simulated outage")

    with monkeypatch.context() as patch:
        patch.setattr(store, "publish_deposition", fail_publish)
        assert test_client.post(url, data=_metadata_edit(title="Recoverable title")).status_code == 502

    assert store.get_deposition(original["id"])["state"] == "published"
    assert store.get_deposition(original["id"])["metadata"] == original["metadata"]
    with test_client.application.app_context():
        dataset = DataSetRepository().get_synchronized(owner_id)[0]
        assert dataset.version == "1.0"
        assert dataset.ds_meta_data.title == "Original score"
        assert DatasetMetadataChange.query.count() == 0

    assert test_client.post(url, data=_metadata_edit(title="Recoverable title")).status_code == 303
    assert store.get_deposition(original["id"])["metadata"]["title"] == "Recoverable title"
    with test_client.application.app_context():
        assert DatasetMetadataChange.query.one().minor_version == 1
