import os
from contextlib import contextmanager

from flask import has_app_context

from app import create_app


@contextmanager
def rosemary_app_context():
    """Reuse the active Flask app or create one for the configured environment."""
    if has_app_context():
        yield
    else:
        app = create_app(os.getenv("FLASK_ENV", "development"))
        with app.app_context():
            yield
