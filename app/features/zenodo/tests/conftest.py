"""Shared fixtures for the fake Zenodo test suite.

The HTTP and application-level tests both need a real listening socket. The
fixture deliberately starts the same server the development container runs,
so the tests exercise the HTTP boundary instead of an in-process shortcut.
"""

from threading import Thread

import pytest

from fakenodo.server import create_server
from fakenodo.store import FakenodoStore


@pytest.fixture
def fakenodo_server():
    """Run Fakenodo on an ephemeral loopback port and expose its store."""
    store = FakenodoStore()
    server = create_server("127.0.0.1", 0, store)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", store
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
