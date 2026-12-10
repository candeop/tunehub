"""Explore search over extracted MusicXML metadata."""

import pytest

from app.features.dataset.models import (
    Author,
    DSMetaData,
    ItemMetaData,
    MusicXMLDataset,
    MusicXMLScore,
    PublicationType,
)
from app.features.explore.repositories import ExploreRepository


@pytest.mark.repository
def test_search_finds_a_score_by_extracted_composer(test_app, clean_database):
    from app import db
    from app.features.auth.models import User

    with test_app.app_context():
        user = User(email="search@example.com")
        user.set_password("secret")
        db.session.add(user)
        db.session.flush()

        ds_meta = DSMetaData(
            title="A published score",
            description="description",
            publication_type=PublicationType.NONE,
            dataset_doi="10.1234/musicxml",
        )
        db.session.add(ds_meta)
        db.session.flush()
        db.session.add(Author(name="Dataset Author", ds_meta_data_id=ds_meta.id))
        db.session.flush()

        dataset = MusicXMLDataset(user_id=user.id, ds_meta_data_id=ds_meta.id)
        db.session.add(dataset)
        db.session.flush()

        item_meta = ItemMetaData(
            filename="score.musicxml",
            title="Score",
            description="description",
            publication_type=PublicationType.NONE,
            musicxml_metadata={"composers": ["Jane Doe"], "parts": ["Piano"]},
        )
        db.session.add(item_meta)
        db.session.flush()

        db.session.add(MusicXMLScore(data_set_id=dataset.id, item_meta_data_id=item_meta.id))
        db.session.commit()

        assert [item.ds_meta_data.title for item in ExploreRepository().filter("Jane")] == ["A published score"]
        assert [item.ds_meta_data.title for item in ExploreRepository().filter("Piano")] == ["A published score"]
        assert ExploreRepository().filter("nobody with this name") == []
