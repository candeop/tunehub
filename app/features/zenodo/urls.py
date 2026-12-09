"""Configuration-derived URLs for the Zenodo integration.

The API URL is the only switch between real Zenodo and a compatible fake such
as Fakenodo. Record pages are derived from it so templates never hard-code
zenodo.org or its sandbox.
"""

import os
from urllib.parse import urlparse

PRODUCTION_API_URL = "https://zenodo.org/api/deposit/depositions"
SANDBOX_API_URL = "https://sandbox.zenodo.org/api/deposit/depositions"
API_SUFFIX = "/api/deposit/depositions"


def get_zenodo_api_url() -> str:
    """Return the configured API base, defaulting by environment as before."""
    flask_env = os.getenv("FLASK_ENV", "development")
    default_url = PRODUCTION_API_URL if flask_env == "production" else SANDBOX_API_URL
    return os.getenv("ZENODO_API_URL", default_url)


def get_zenodo_record_url(deposition_id: int, api_url: str | None = None) -> str:
    """Build the human-facing record URL for a deposition.

    Official Zenodo and sandbox deployments get their absolute hosts. A custom
    API base such as Fakenodo's ``http://nginx/fakenodo/api/deposit/depositions``
    keeps its path prefix as a same-origin URL, which is what the development
    nginx proxy exposes to browsers. A custom endpoint without a path prefix
    gets its own absolute origin.
    """
    api_url = (api_url or get_zenodo_api_url()).rstrip("/")

    if api_url == PRODUCTION_API_URL:
        return f"https://zenodo.org/records/{deposition_id}"
    if api_url == SANDBOX_API_URL:
        return f"https://sandbox.zenodo.org/records/{deposition_id}"

    base = api_url[: -len(API_SUFFIX)] if api_url.endswith(API_SUFFIX) else api_url
    parsed = urlparse(base)
    path = parsed.path.rstrip("/")
    if path:
        return f"{path}/records/{deposition_id}"
    return f"{parsed.scheme}://{parsed.netloc}/records/{deposition_id}"
