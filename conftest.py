"""Top-level pytest configuration for Tune Hub."""

import os
from tempfile import TemporaryDirectory

import pytest

os.environ.setdefault("SPLENT_APP", "app")

from splent_framework.fixtures.fixtures import (  # noqa: E402, F401
    clean_database,
    test_app,
    test_client,
    test_client_module,
)


@pytest.fixture(autouse=True)
def isolated_test_storage(request, monkeypatch):
    """Provide isolated storage for tests using the Flask test application."""
    if "test_app" not in request.fixturenames:
        yield
        return

    app = request.getfixturevalue("test_app")

    if "test_client_module" in request.fixturenames:
        yield
        return

    with TemporaryDirectory(prefix="tunehub-test-") as directory:
        monkeypatch.setitem(app.config, "UPLOADS_ROOT", directory)
        yield
