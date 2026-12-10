from pathlib import Path

import pytest
from click.testing import CliRunner

from app import create_app
from rosemary.commands.clear_uploads import clear_uploads
from rosemary.commands.db_reset import db_reset

pytestmark = pytest.mark.integration


def test_clear_uploads_only_clears_testing_storage(monkeypatch, tmp_path):
    development_root = tmp_path / "development"
    development_root.mkdir()

    development_file = development_root / "important.uvl"
    development_file.write_text("Development content")

    monkeypatch.setenv("UPLOADS_DIR", str(development_root))

    app = create_app("testing")
    testing_root = Path(app.config["UPLOADS_ROOT"])

    try:
        testing_file = testing_root / "test.musicxml"
        testing_file.write_text("Testing content")

        with app.app_context():
            result = CliRunner().invoke(clear_uploads)

        assert result.exit_code == 0, result.output
        assert testing_root.is_dir()
        assert list(testing_root.iterdir()) == []
        assert development_file.read_text() == "Development content"
    finally:
        app.extensions["temporary_upload_storage"].cleanup()


def test_db_reset_is_blocked_in_testing():
    app = create_app("testing")

    try:
        with app.app_context():
            result = CliRunner().invoke(db_reset, ["--yes"])

        assert result.exit_code != 0
        assert "Database reset is not allowed" in result.output
    finally:
        app.extensions["temporary_upload_storage"].cleanup()
