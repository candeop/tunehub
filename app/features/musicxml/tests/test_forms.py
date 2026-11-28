"""Dataset-type selector and MusicXML item form tests."""

import pytest

from app.features.dataset.forms import DataSetForm, MusicXMLScoreForm
from app.features.dataset.registry import dataset_type_registry


@pytest.mark.unit
def test_registry_has_a_form_class_for_each_type():
    from app.features.dataset.forms import FeatureModelForm

    assert dataset_type_registry.form_class("uvl") is FeatureModelForm
    assert dataset_type_registry.form_class("musicxml") is MusicXMLScoreForm


@pytest.mark.unit
def test_dataset_form_offers_both_types_and_defaults_to_uvl(test_app):
    with test_app.test_request_context():
        form = DataSetForm()
        choices = dict(form.dataset_type.choices)
        assert choices["uvl"] == "UVL"
        assert choices["musicxml"] == "MusicXML"
        assert form.get_dataset_type() == "uvl"
        assert len(form.get_item_forms("uvl")) == 1


@pytest.mark.unit
def test_musicxml_score_form_uses_the_generic_filename_field(test_app):
    with test_app.test_request_context():
        form = MusicXMLScoreForm(data={"filename": "score.musicxml", "title": "My score"})
        assert form.get_item_metadata()["filename"] == "score.musicxml"
        assert form.filename.data == "score.musicxml"


@pytest.mark.integration
def test_upload_page_exposes_the_dataset_type_selector(test_client):
    response = test_client.post(
        "/signup/",
        data={"email": "form@example.com", "password": "secret", "name": "Mia", "surname": "Music"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    body = test_client.get("/dataset/upload").get_data(as_text=True)
    assert 'name="dataset_type"' in body
    assert 'value="musicxml"' in body
