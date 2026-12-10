import os
from tempfile import TemporaryDirectory

from flask import Flask, current_app
from splent_framework.configuration.configuration import uploads_folder_name


def configure_storage(app: Flask, config_name: str) -> None:
    """Configure upload storage independently for each application."""
    if config_name == "testing":
        storage = TemporaryDirectory(prefix="tunehub-testing-")
        app.extensions["temporary_upload_storage"] = storage
        app.config["UPLOADS_ROOT"] = storage.name
    else:
        app.config["UPLOADS_ROOT"] = os.path.abspath(
            os.path.join(
                os.getenv("WORKING_DIR", ""),
                uploads_folder_name(),
            )
        )


def uploads_root() -> str:
    """Return the upload storage root of the current application."""
    return current_app.config["UPLOADS_ROOT"]


def user_temp_folder(user_id: int) -> str:
    """Return the temporary upload directory of a user."""
    return os.path.join(uploads_root(), "temp", str(user_id))


def dataset_folder(user_id: int, dataset_id: int) -> str:
    """Return the storage directory of a dataset."""
    return os.path.join(
        uploads_root(),
        f"user_{user_id}",
        f"dataset_{dataset_id}",
    )
