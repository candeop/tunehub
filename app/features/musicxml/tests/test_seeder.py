"""Seed data includes a usable MusicXML dataset."""

import pytest

from app.features.dataset.models import MusicXMLDataset, MusicXMLScore


@pytest.mark.repository
def test_seeder_creates_a_musicxml_dataset_with_scores_and_files(test_app, clean_database):
    from app.features.auth.repositories import UserRepository
    from app.features.dataset.seeders import DataSetSeeder

    with test_app.app_context():
        UserRepository().create(email="user1@example.com", password="secret")
        UserRepository().create(email="user2@example.com", password="secret")
        DataSetSeeder().run()

        dataset = MusicXMLDataset.query.first()
        assert dataset is not None
        assert dataset.ds_meta_data.title == "Sample MusicXML dataset"
        assert dataset.type == "musicxml"
        assert dataset.items and all(isinstance(item, MusicXMLScore) for item in dataset.items)
        assert len(dataset.files()) == 2
        assert sorted(file.name for file in dataset.files()) == ["score1.musicxml", "score2.musicxml"]
        assert all(item.item_meta_data.musicxml_metadata for item in dataset.items)
