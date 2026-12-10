import os

from flask import jsonify

from app.features.dataset.registry import dataset_type_registry
from app.features.hubfile.services import HubfileService
from app.features.musicxml import musicxml_bp

hubfile_service = HubfileService()


@musicxml_bp.route("/musicxml/preview/<int:file_id>", methods=["GET"])
def preview(file_id):
    """Return metadata + XML tree/text for a stored MusicXML score."""
    hubfile = hubfile_service.get_by_id(file_id)
    if hubfile is None:
        return jsonify({"error": f"No hubfile with id {file_id}"}), 404

    path = hubfile.get_path()
    if not os.path.exists(path):
        return jsonify({"error": "The MusicXML file is missing from disk"}), 404

    builder = dataset_type_registry.preview_builder("musicxml")
    return jsonify(builder(path))
