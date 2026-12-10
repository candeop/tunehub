from flask import Flask
from splent_framework.assets.asset_registry import register_asset
from splent_framework.blueprints.base_blueprint import BaseBlueprint

from app.features.zenodo.urls import get_zenodo_record_url

zenodo_bp = BaseBlueprint("zenodo", __name__, template_folder="templates")


def init_feature(app: Flask) -> None:
    """Declare this feature's javascript and the record-link helper."""
    register_asset("js", "zenodo.assets", subfolder="js", filename="scripts.js")
    app.add_template_global(get_zenodo_record_url, name="zenodo_record_url")
