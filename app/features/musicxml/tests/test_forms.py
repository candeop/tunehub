"""Dataset-type selector and MusicXML item form tests."""

import pytest
from werkzeug.datastructures import MultiDict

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
        assert form.get_item_forms("uvl") == []


@pytest.mark.unit
def test_musicxml_score_form_uses_the_generic_filename_field(test_app):
    with test_app.test_request_context():
        form = MusicXMLScoreForm(data={"filename": "score.musicxml", "title": "My score"})
        assert form.get_item_metadata()["filename"] == "score.musicxml"
        assert form.filename.data == "score.musicxml"


@pytest.mark.unit
def test_musicxml_submission_ignores_errors_from_the_inactive_uvl_list(test_app):
    with test_app.test_request_context():
        form = DataSetForm(
            formdata=MultiDict(
                {
                    "title": "Score",
                    "desc": "Description",
                    "publication_type": "none",
                    "dataset_type": "musicxml",
                    "feature_models-0-uvl_filename": "",
                    "musicxml_scores-0-filename": "score1.musicxml",
                    "musicxml_scores-0-publication_type": "none",
                }
            )
        )
        assert form.validate() is True
        assert form.errors == {}


@pytest.mark.unit
def test_uvl_submission_ignores_errors_from_the_inactive_musicxml_list(test_app):
    with test_app.test_request_context():
        form = DataSetForm(
            formdata=MultiDict(
                {
                    "title": "UVL dataset",
                    "desc": "Description",
                    "publication_type": "none",
                    "dataset_type": "uvl",
                    "feature_models-0-uvl_filename": "model.uvl",
                    "feature_models-0-publication_type": "none",
                    "musicxml_scores-0-filename": "",
                    "musicxml_scores-0-publication_type": "none",
                }
            )
        )
        assert form.validate() is True
        assert form.errors == {}


@pytest.mark.unit
def test_submission_requires_an_item_of_the_selected_type(test_app):
    with test_app.test_request_context():
        form = DataSetForm(
            formdata=MultiDict(
                {
                    "title": "Empty dataset",
                    "desc": "Description",
                    "publication_type": "none",
                    "dataset_type": "musicxml",
                }
            )
        )
        assert form.validate() is False
        assert form.errors["musicxml_scores"] == ["At least one item is required"]


@pytest.mark.unit
def test_musicxml_item_requires_the_filename_field_name(test_app):
    with test_app.test_request_context():
        form = DataSetForm(
            formdata=MultiDict(
                {
                    "title": "Score",
                    "desc": "Description",
                    "publication_type": "none",
                    "dataset_type": "musicxml",
                    "musicxml_scores-0-uvl_filename": "score1.musicxml",
                    "musicxml_scores-0-publication_type": "none",
                }
            )
        )
        assert form.validate() is False
        assert form.errors["musicxml_scores"][0]["filename"] == ["This field is required."]


@pytest.mark.integration
def test_upload_page_exposes_the_dataset_type_selector(test_client):
    response = test_client.post(
        "/signup/",
        data={"email": "form@example.com", "password": "secret", "name": "Mia", "surname": "Music"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)

    response = test_client.get("/dataset/upload")
    assert response.status_code == 200

    body = response.get_data(as_text=True)

    assert 'name="dataset_type"' in body
    assert 'value="uvl"' in body
    assert 'value="musicxml"' in body
    assert 'selected value="musicxml"' in body

    assert "MusicXML scores" in body
    assert "Upload your musical scores in .musicxml format." in body
    assert "Maximum file size: 10 MB per file." in body
