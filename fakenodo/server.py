"""HTTP layer for the fake Zenodo service.

The routes mirror the paths the application already uses, under
``/api/deposit/depositions``, plus a small record page under ``/records``. The
server keeps no state of its own: every request goes through ``FakenodoStore``.
"""

import html
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from fakenodo.store import DepositionNotFound, FakenodoStore, InvalidDepositionState

_DEPOSITIONS = re.compile(r"^/api/deposit/depositions$")
_DEPOSITION = re.compile(r"^/api/deposit/depositions/(\d+)$")
_FILES = re.compile(r"^/api/deposit/depositions/(\d+)/files$")
_PUBLISH = re.compile(r"^/api/deposit/depositions/(\d+)/actions/publish$")
_EDIT = re.compile(r"^/api/deposit/depositions/(\d+)/actions/edit$")
_DISCARD = re.compile(r"^/api/deposit/depositions/(\d+)/actions/discard$")
_NEW_VERSION = re.compile(r"^/api/deposit/depositions/(\d+)/actions/newversion$")
_RECORD = re.compile(r"^/records/(\d+)$")
_FILENAME = re.compile(rb'filename="([^"]*)"')


def _normalise_path(raw_path: str) -> str:
    """Accept the development nginx prefix as well as the canonical paths."""
    path = urlsplit(raw_path).path
    if path == "/fakenodo":
        return "/"
    if path.startswith("/fakenodo/"):
        return path[len("/fakenodo") :]
    return path


class FakenodoRequestHandler(BaseHTTPRequestHandler):
    """Request handler attached to a store by ``create_server``."""

    store: FakenodoStore
    server_version = "Fakenodo/1.0"

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = _normalise_path(self.path)
        try:
            if path in ("/", "/health"):
                self._send_json(200, {"service": "fakenodo", "status": "ok"})
                return

            if _DEPOSITIONS.match(path):
                self._send_json(200, self.store.list_depositions())
                return

            match = _DEPOSITION.match(path)
            if match:
                self._send_json(200, self.store.get_deposition(int(match.group(1))))
                return

            match = _RECORD.match(path)
            if match:
                self._send_record(int(match.group(1)))
                return

            self._send_json(404, {"message": "Not found"})
        except DepositionNotFound as exc:
            self._send_json(404, {"message": str(exc)})
        except Exception as exc:  # pragma: no cover - defensive HTTP boundary
            self._send_json(500, {"message": str(exc)})

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = _normalise_path(self.path)
        try:
            if _DEPOSITIONS.match(path):
                payload = self._read_json()
                metadata = payload.get("metadata") if isinstance(payload, dict) else None
                if metadata is None:
                    metadata = {}
                if not isinstance(metadata, dict):
                    self._send_json(400, {"message": "metadata must be an object"})
                    return
                self._send_json(201, self.store.create_deposition(metadata))
                return

            match = _FILES.match(path)
            if match:
                body = self._read_body()
                filename = self._filename(body)
                self._send_json(
                    201,
                    self.store.add_file(int(match.group(1)), filename=filename, size=len(body)),
                )
                return

            match = _PUBLISH.match(path)
            if match:
                self._send_json(202, self.store.publish_deposition(int(match.group(1))))
                return

            match = _EDIT.match(path)
            if match:
                self._send_json(201, self.store.edit_deposition(int(match.group(1))))
                return

            match = _DISCARD.match(path)
            if match:
                self._send_json(201, self.store.discard_edit(int(match.group(1))))
                return

            match = _NEW_VERSION.match(path)
            if match:
                self._send_json(201, self.store.create_new_version(int(match.group(1))))
                return

            self._send_json(404, {"message": "Not found"})
        except DepositionNotFound as exc:
            self._send_json(404, {"message": str(exc)})
        except InvalidDepositionState as exc:
            self._send_json(400, {"message": str(exc)})
        except json.JSONDecodeError:
            self._send_json(400, {"message": "Invalid JSON"})
        except Exception as exc:  # pragma: no cover - defensive HTTP boundary
            self._send_json(500, {"message": str(exc)})

    def do_PUT(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = _normalise_path(self.path)
        try:
            match = _DEPOSITION.match(path)
            if match:
                payload = self._read_json()
                metadata = payload.get("metadata") if isinstance(payload, dict) else None
                if not isinstance(metadata, dict):
                    self._send_json(400, {"message": "metadata must be an object"})
                    return
                self._send_json(200, self.store.update_metadata(int(match.group(1)), metadata))
                return

            self._send_json(404, {"message": "Not found"})
        except DepositionNotFound as exc:
            self._send_json(404, {"message": str(exc)})
        except json.JSONDecodeError:
            self._send_json(400, {"message": "Invalid JSON"})
        except Exception as exc:  # pragma: no cover - defensive HTTP boundary
            self._send_json(500, {"message": str(exc)})

    def do_DELETE(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = _normalise_path(self.path)
        try:
            match = _DEPOSITION.match(path)
            if match:
                self.store.delete_deposition(int(match.group(1)))
                self.send_response(204)
                self.end_headers()
                return

            self._send_json(404, {"message": "Not found"})
        except DepositionNotFound as exc:
            self._send_json(404, {"message": str(exc)})
        except Exception as exc:  # pragma: no cover - defensive HTTP boundary
            self._send_json(500, {"message": str(exc)})

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _read_json(self) -> dict:
        body = self._read_body()
        if not body:
            return {}
        parsed = json.loads(body)
        return parsed if isinstance(parsed, dict) else {}

    @staticmethod
    def _filename(body: bytes) -> str:
        match = _FILENAME.search(body)
        if match:
            return match.group(1).decode("utf-8", errors="replace")
        return "upload.bin"

    def _send_json(self, status: int, payload) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_record(self, deposition_id: int) -> None:
        deposition = self.store.get_deposition(deposition_id, published=True)
        metadata = deposition.get("metadata") or {}
        title = html.escape(str(metadata.get("title") or f"Deposition {deposition_id}"))
        doi = html.escape(str(deposition.get("doi") or "Not published"))
        concept_doi = html.escape(str(deposition.get("conceptdoi") or ""))
        files = "".join(f"<li>{html.escape(str(file['filename']))}</li>" for file in deposition.get("files", []))
        body = f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>{title}</title></head>
<body>
<h1>{title}</h1>
<p><strong>Deposition:</strong> {deposition_id}</p>
<p><strong>State:</strong> {html.escape(str(deposition.get("state")))}</p>
<p><strong>Version:</strong> {deposition.get("version")}</p>
<p><strong>DOI:</strong> {doi}</p>
<p><strong>Concept DOI:</strong> {concept_doi}</p>
<p><strong>Files:</strong></p>
<ul>{files}</ul>
</body>
</html>
""".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    store: FakenodoStore | None = None,
) -> ThreadingHTTPServer:
    """Build an HTTP server with the handler bound to *store*."""
    handler = type("BoundFakenodoHandler", (FakenodoRequestHandler,), {"store": store or FakenodoStore()})
    return ThreadingHTTPServer((host, port), handler)
