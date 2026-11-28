from flask import Flask
from splent_framework.blueprints.base_blueprint import BaseBlueprint

musicxml_bp = BaseBlueprint("musicxml", __name__, template_folder="templates")


def init_feature(app: Flask) -> None:
    """Attach the MusicXML adapters to the dataset type registry."""
    from app.features.dataset.forms import MusicXMLScoreForm
    from app.features.dataset.registry import dataset_type_registry
    from app.features.musicxml.services import (
        MusicXMLValidator,
        build_musicxml_preview,
        extract_musicxml_metadata,
    )

    dataset_type_registry.configure(
        "musicxml",
        form_class=MusicXMLScoreForm,
        validator=MusicXMLValidator(),
        metadata_extractor=extract_musicxml_metadata,
        preview_builder=build_musicxml_preview,
        search_fields=("musicxml_metadata",),
    )
