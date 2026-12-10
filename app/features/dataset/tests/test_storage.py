from pathlib import Path

import pytest

from app import create_app
from app.storage import dataset_folder, uploads_root, user_temp_folder

pytestmark = pytest.mark.unit


def test_development_uses_configured_upload_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setenv("UPLOADS_DIR", "uploads")

    app = create_app("development")

    with app.app_context():
        assert Path(uploads_root()) == tmp_path / "uploads"


def test_testing_storage_is_independent_from_development(monkeypatch, tmp_path):
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "development"))

    development_app = create_app("development")
    testing_app = create_app("testing")

    try:
        development_root = Path(development_app.config["UPLOADS_ROOT"])
        testing_root = Path(testing_app.config["UPLOADS_ROOT"])

        assert development_root != testing_root
        assert testing_root.is_dir()
        assert development_root not in testing_root.parents
    finally:
        testing_app.extensions["temporary_upload_storage"].cleanup()


def test_testing_applications_have_independent_storage():
    first_app = create_app("testing")
    second_app = create_app("testing")

    try:
        assert first_app.config["UPLOADS_ROOT"] != second_app.config["UPLOADS_ROOT"]
    finally:
        first_app.extensions["temporary_upload_storage"].cleanup()
        second_app.extensions["temporary_upload_storage"].cleanup()


def test_upload_paths_are_scoped_to_the_active_application(monkeypatch, tmp_path):
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "development"))

    development_app = create_app("development")
    testing_app = create_app("testing")

    try:
        with development_app.app_context():
            development_temp = user_temp_folder(1)
            development_dataset = dataset_folder(1, 1)

            with testing_app.app_context():
                assert user_temp_folder(1) != development_temp
                assert dataset_folder(1, 1) != development_dataset

            assert user_temp_folder(1) == development_temp
            assert dataset_folder(1, 1) == development_dataset
    finally:
        testing_app.extensions["temporary_upload_storage"].cleanup()


def test_testing_cleanup_preserves_development_files(monkeypatch, tmp_path):
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "development"))

    development_app = create_app("development")
    testing_app = create_app("testing")

    try:
        with development_app.app_context():
            development_file = Path(dataset_folder(1, 1)) / "model.uvl"
            development_file.parent.mkdir(parents=True)
            development_file.write_text("Original development content")

        with testing_app.app_context():
            testing_file = Path(dataset_folder(1, 1)) / "model.uvl"
            testing_file.parent.mkdir(parents=True)
            testing_file.write_text("Testing content")

        testing_root = Path(testing_app.config["UPLOADS_ROOT"])
    finally:
        testing_app.extensions["temporary_upload_storage"].cleanup()

    assert not testing_root.exists()
    assert development_file.exists()
    assert development_file.read_text() == "Original development content"


def test_storage_helpers_build_expected_paths(test_app):
    with test_app.app_context():
        root = Path(uploads_root())

        assert Path(user_temp_folder(7)) == root / "temp" / "7"
        assert Path(dataset_folder(7, 12)) == root / "user_7" / "dataset_12"
