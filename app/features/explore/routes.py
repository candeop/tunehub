from flask import jsonify, render_template, request

from app.features.dataset.models import PublicationType
from app.features.explore import explore_bp
from app.features.explore.forms import ExploreForm
from app.features.explore.services import ExploreService

explore_service = ExploreService()


def _filters_from_request():
    """Read the shareable filter state from the URL, falling back to defaults."""
    publication_types = {member.value for member in PublicationType}
    publication_type = request.args.get("publication_type", "any")
    if publication_type != "any" and publication_type not in publication_types:
        publication_type = "any"

    sorting = request.args.get("sorting", "newest")
    if sorting not in ("newest", "oldest"):
        sorting = "newest"

    return {
        "query": request.args.get("query", ""),
        "publication_type": publication_type,
        "sorting": sorting,
        "author": request.args.get("author", ""),
        "tags": request.args.get("tags", ""),
        "date_from": request.args.get("date_from", ""),
        "date_to": request.args.get("date_to", ""),
        "min_models": request.args.get("min_models", ""),
        "max_models": request.args.get("max_models", ""),
        "min_features": request.args.get("min_features", ""),
        "max_features": request.args.get("max_features", ""),
    }


@explore_bp.route("/explore", methods=["GET"])
def index():
    filters = _filters_from_request()
    return render_template(
        "explore/index.html",
        form=ExploreForm(),
        filters=filters,
        query=filters["query"],
        publication_types=list(PublicationType),
    )


@explore_bp.route("/explore", methods=["POST"])
def search():
    datasets = explore_service.filter(**(request.get_json(silent=True) or {}))
    return jsonify([dataset.to_dict() for dataset in datasets])
