"""MusicXML metadata extraction and manual-override tests."""

import os
from types import SimpleNamespace

import pytest

from app.features.dataset.models import MusicXMLDataset, MusicXMLScore, PublicationType
from app.features.dataset.services import DataSetService
from app.features.musicxml.services import extract_musicxml_metadata
from app.features.musicxml.tests.test_validation import VALID_MUSICXML


@pytest.mark.unit
def test_extractor_reads_work_movement_composer_and_parts(tmp_path):
    score = tmp_path / "score.musicxml"
    score.write_text(VALID_MUSICXML)
    metadata = extract_musicxml_metadata(score)

    assert metadata["work_title"] == "Test Work"
    assert metadata["movement_title"] == "Test Movement"
    assert metadata["title"] == "Test Movement"
    assert metadata["composers"] == ["Jane Doe"]
    assert metadata["parts"] == ["Piano"]
    assert metadata["version"] == "4.0"


class _ItemForm:
    def __init__(self, filename, title="", description="", authors=None):
        self.filename = SimpleNamespace(data=filename)
        self._title = title
        self._description = description
        self._authors = authors or []

    def get_item_metadata(self):
        return {
            "uvl_filename": self.filename.data,
            "title": self._title,
            "description": self._description,
            "publication_type": PublicationType.NONE.name,
            "publication_doi": "",
            "tags": "",
        }

    def get_authors(self):
        return self._authors


class _Form:
    def __init__(self, item_form):
        self.item_form = item_form

    def get_dataset_type(self):
        return "musicxml"

    def get_dsmetadata(self):
        return {
            "title": "MusicXML dataset",
            "description": "description",
            "publication_type": PublicationType.NONE.name,
            "publication_doi": "",
            "dataset_doi": "",
            "tags": "",
        }

    def get_authors(self):
        return []

    def get_item_forms(self, dataset_type):
        return [self.item_form]


@pytest.mark.service
def test_create_from_form_defaults_fields_from_extracted_metadata(test_client):
    from app.features.auth.repositories import UserRepository

    response = test_client.post(
        "/signup/",
        data={"email": "extract@example.com", "password": "secret", "name": "Mia", "surname": "Music"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)

    with test_client.application.app_context():
        user = UserRepository().get_by_email("extract@example.com")
        assert user.profile is not None
        os.makedirs(user.temp_folder(), exist_ok=True)
        with open(os.path.join(user.temp_folder(), "score.musicxml"), "w") as handle:
            handle.write(VALID_MUSICXML)

        dataset = DataSetService().create_from_form(_Form(_ItemForm("score.musicxml")), user)
        item = dataset.items[0]
        metadata = item.item_meta_data

        assert isinstance(dataset, MusicXMLDataset)
        assert isinstance(item, MusicXMLScore)
        assert metadata.title == "Test Movement"
        assert "Piano" in metadata.description
        assert metadata.tags == "musicxml"
        assert metadata.musicxml_metadata["composers"] == ["Jane Doe"]
        assert [author.name for author in metadata.authors] == ["Jane Doe"]


@pytest.mark.service
def test_manual_values_override_extracted_defaults(test_client):
    from app.features.auth.repositories import UserRepository

    response = test_client.post(
        "/signup/",
        data={"email": "override@example.com", "password": "secret", "name": "Mia", "surname": "Music"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)

    with test_client.application.app_context():
        user = UserRepository().get_by_email("override@example.com")
        os.makedirs(user.temp_folder(), exist_ok=True)
        with open(os.path.join(user.temp_folder(), "score.musicxml"), "w") as handle:
            handle.write(VALID_MUSICXML)

        item_form = _ItemForm(
            "score.musicxml",
            title="Manual title",
            authors=[{"name": "Manual Author", "affiliation": "", "orcid": ""}],
        )
        dataset = DataSetService().create_from_form(_Form(item_form), user)
        metadata = dataset.items[0].item_meta_data

        assert metadata.title == "Manual title"
        assert [author.name for author in metadata.authors] == ["Manual Author"]
        assert metadata.musicxml_metadata["composers"] == ["Jane Doe"]
