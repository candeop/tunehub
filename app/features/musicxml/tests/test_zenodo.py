"""Zenodo deposition/download behaviour for MusicXML datasets."""

import os
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from app.features.dataset.models import (
    Author,
    DSMetaData,
    ItemMetaData,
    MusicXMLDataset,
    MusicXMLScore,
    PublicationType,
)
from app.features.hubfile.models import Hubfile


def _response(status_code, payload=None):
    from unittest.mock import MagicMock

    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = {} if payload is None else payload
    response.content = b""
    return response


def _make_score_graph():
    from app import db
    from app.features.auth.models import User

    user = User(email="zenodo-musicxml@example.com", password="secret")
    db.session.add(user)
    db.session.flush()

    ds_meta = DSMetaData(
        title="MusicXML deposition",
        description="description",
        publication_type=PublicationType.NONE,
    )
    db.session.add(ds_meta)
    db.session.flush()
    db.session.add(Author(name="Jane Doe", ds_meta_data_id=ds_meta.id))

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
    return dataset, item, hubfile


@pytest.mark.service
def test_deposition_keywords_include_the_dataset_type(test_app, clean_database):
    from app.features.zenodo.services import ZenodoService

    with test_app.app_context():
        dataset, _item, _hubfile = _make_score_graph()
        with patch("app.features.zenodo.services.requests") as requests_mock:
            requests_mock.post.return_value = _response(201, {"id": 42})
            ZenodoService().create_new_deposition(dataset)

        metadata = requests_mock.post.call_args[1]["json"]["metadata"]
        assert metadata["keywords"] == ["uvlhub", "musicxml"]


@pytest.mark.service
def test_upload_file_uses_the_score_filename(test_app, clean_database):
    from app.features.zenodo.services import ZenodoService

    with test_app.app_context():
        dataset, item, hubfile = _make_score_graph()
        path = hubfile.get_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write("<score-partwise/>")

        with patch("app.features.zenodo.services.requests") as requests_mock:
            requests_mock.post.return_value = _response(201, {"id": 1})
            ZenodoService().upload_file(dataset, 42, item, user=dataset.user)

        assert requests_mock.post.call_args[1]["data"] == {"name": "score.musicxml"}
        assert requests_mock.post.call_args[1]["files"]["file"].name.endswith("score.musicxml")


@pytest.mark.service
def test_download_archive_contains_the_musicxml_file(test_app, clean_database):
    from app.features.dataset.services import DataSetService

    with test_app.app_context():
        dataset, _item, hubfile = _make_score_graph()
        path = hubfile.get_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write("<score-partwise/>")

        tmp_dir, zip_name = DataSetService().build_download_archive(dataset)
        with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
            assert any(name.endswith("score.musicxml") for name in archive.namelist())
