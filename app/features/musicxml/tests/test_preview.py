"""MusicXML preview payload and endpoint tests."""

import os

import pytest

from app.features.dataset.models import MusicXMLDataset, MusicXMLScore, PublicationType
from app.features.musicxml.services import build_musicxml_preview
from app.features.musicxml.tests.test_validation import VALID_MUSICXML


@pytest.mark.unit
def test_preview_builder_returns_metadata_tree_and_xml(tmp_path):
    score = tmp_path / "score.musicxml"
    score.write_text(VALID_MUSICXML)
    preview = build_musicxml_preview(score)

    assert preview["metadata"]["movement_title"] == "Test Movement"
    assert preview["tree"]["tag"] == "score-partwise"
    assert any(child["tag"] == "part-list" for child in preview["tree"]["children"])
    assert "<score-partwise" in preview["xml"]


@pytest.mark.integration
def test_preview_endpoint_returns_the_payload(test_client):
    from app import db
    from app.features.auth.models import User
    from app.features.dataset.models import DSMetaData, ItemMetaData
    from app.features.hubfile.models import Hubfile

    with test_client.application.app_context():
        user = User(email="preview@example.com")
        user.set_password("secret")
        db.session.add(user)
        db.session.flush()

        ds_meta = DSMetaData(
            title="Preview dataset",
            description="description",
            publication_type=PublicationType.NONE,
        )
        db.session.add(ds_meta)
        db.session.flush()

        dataset = MusicXMLDataset(user_id=user.id, ds_meta_data_id=ds_meta.id)
        db.session.add(dataset)
        db.session.flush()

        item_meta = ItemMetaData(
            filename="score.musicxml",
            title="Score",
            description="description",
            publication_type=PublicationType.NONE,
        )
        db.session.add(item_meta)
        db.session.flush()

        item = MusicXMLScore(data_set_id=dataset.id, item_meta_data_id=item_meta.id)
        db.session.add(item)
        db.session.flush()

        hubfile = Hubfile(name="score.musicxml", checksum="abc", size=10, item_id=item.id)
        db.session.add(hubfile)
        db.session.commit()

        path = hubfile.get_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(VALID_MUSICXML)

        file_id = hubfile.id

    response = test_client.get(f"/musicxml/preview/{file_id}")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["metadata"]["composers"] == ["Jane Doe"]
    assert payload["tree"]["tag"] == "score-partwise"
