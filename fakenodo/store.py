"""In-memory domain model for the fake Zenodo service.

The store deliberately contains no HTTP code. It models the deposition and
version rules independently so they can be tested quickly and reused by the
HTTP layer, the development container and pytest fixtures.
"""

import copy
from datetime import datetime, timezone
from threading import RLock


class FakenodoError(Exception):
    """Base class for errors raised by the fake service."""


class DepositionNotFound(FakenodoError):
    """Raised when a deposition id does not exist."""


class InvalidDepositionState(FakenodoError):
    """Raised when an operation is not valid for the deposition's state."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class FakenodoStore:
    """A small, thread-safe store of fake Zenodo depositions.

    Depositions are grouped by ``conceptrecid``. Publishing a draft mints a
    version DOI; creating a new version copies the concept identifiers but not
    the DOI, so the next publish mints a different version DOI.
    """

    def __init__(self) -> None:
        self._lock = RLock()
        self._next_id = 1
        self._depositions: dict[int, dict] = {}

    def reset(self) -> None:
        """Drop every deposition. Used by tests and container restarts."""
        with self._lock:
            self._depositions.clear()
            self._next_id = 1

    def create_deposition(self, metadata: dict | None = None) -> dict:
        """Create a draft deposition and return its JSON representation."""
        with self._lock:
            deposition_id = self._next_id
            self._next_id += 1

            conceptrecid = deposition_id
            deposition = {
                "id": deposition_id,
                "conceptrecid": str(conceptrecid),
                "conceptdoi": f"10.5072/zenodo.concept.{conceptrecid}",
                "doi": None,
                "version": 0,
                "state": "draft",
                "submitted": False,
                "metadata": copy.deepcopy(metadata or {}),
                "files": [],
                "created": _now(),
                "modified": _now(),
            }
            self._depositions[deposition_id] = deposition
            return self._snapshot(deposition)

    def list_depositions(self) -> list[dict]:
        """Return every deposition, oldest first."""
        with self._lock:
            return [self._snapshot(self._depositions[key]) for key in sorted(self._depositions)]

    def get_deposition(self, deposition_id: int, *, published: bool = False) -> dict:
        with self._lock:
            return self._snapshot(self._require(deposition_id), published=published)

    def edit_deposition(self, deposition_id: int) -> dict:
        with self._lock:
            deposition = self._require(deposition_id)
            if deposition["state"] != "published":
                raise InvalidDepositionState("Only a published deposition can be edited")
            deposition["_pending_metadata"] = copy.deepcopy(deposition["metadata"])
            deposition["state"] = "inprogress"
            return self._snapshot(deposition)

    def discard_edit(self, deposition_id: int) -> dict:
        with self._lock:
            deposition = self._require(deposition_id)
            if deposition["state"] != "inprogress":
                raise InvalidDepositionState("The deposition has no metadata edit to discard")
            del deposition["_pending_metadata"]
            deposition["state"] = "published"
            return self._snapshot(deposition)

    def update_metadata(self, deposition_id: int, metadata: dict) -> dict:
        """Replace the metadata in place.

        The DOI is intentionally untouched: metadata edits do not create a new
        version or a new DOI.
        """
        with self._lock:
            deposition = self._require(deposition_id)
            target = "_pending_metadata" if deposition["state"] == "inprogress" else "metadata"
            deposition[target] = copy.deepcopy(metadata)
            deposition["modified"] = _now()
            return self._snapshot(deposition)

    def add_file(
        self,
        deposition_id: int,
        filename: str,
        size: int = 0,
        checksum: str | None = None,
    ) -> dict:
        """Record a file on a draft deposition.

        A published deposition is immutable in Zenodo terms; callers must
        create a new version before changing its files.
        """
        with self._lock:
            deposition = self._require(deposition_id)
            if deposition["submitted"]:
                raise InvalidDepositionState(
                    "Cannot upload files to a published deposition; create a new version first"
                )

            file = {
                "id": f"file-{deposition_id}-{len(deposition['files']) + 1}",
                "filename": filename,
                "filesize": size,
                "checksum": checksum,
                "links": {"self": f"/api/deposit/depositions/{deposition_id}/files/{filename}"},
            }
            deposition["files"].append(file)
            deposition["modified"] = _now()
            return copy.deepcopy(file)

    def publish_deposition(self, deposition_id: int) -> dict:
        """Publish a draft and mint its version DOI.

        Publishing an already published deposition is idempotent: the existing
        DOI is returned unchanged.
        """
        with self._lock:
            deposition = self._require(deposition_id)
            if deposition["state"] == "published":
                return self._snapshot(deposition)

            if deposition["state"] == "inprogress":
                deposition["metadata"] = deposition.pop("_pending_metadata")
            if deposition["version"] == 0:
                deposition["version"] = 1

            deposition["doi"] = f"10.5072/zenodo.{deposition_id}"
            deposition["state"] = "published"
            deposition["submitted"] = True
            deposition["modified"] = _now()
            return self._snapshot(deposition)

    def create_new_version(self, deposition_id: int) -> dict:
        """Create a new draft version of a published deposition.

        The new draft keeps the concept identifiers and metadata, and starts
        with a copy of the previous files. It has no version DOI until it is
        published.
        """
        with self._lock:
            source = self._require(deposition_id)
            if source["state"] != "published":
                raise InvalidDepositionState("Only a published deposition can be versioned")

            new_id = self._next_id
            self._next_id += 1

            new_version = {
                "id": new_id,
                "conceptrecid": source["conceptrecid"],
                "conceptdoi": source["conceptdoi"],
                "doi": None,
                "version": source["version"] + 1,
                "state": "draft",
                "submitted": False,
                "metadata": copy.deepcopy(source["metadata"]),
                "files": copy.deepcopy(source["files"]),
                "created": _now(),
                "modified": _now(),
            }
            self._depositions[new_id] = new_version
            return self._snapshot(new_version)

    def delete_deposition(self, deposition_id: int) -> None:
        with self._lock:
            self._require(deposition_id)
            del self._depositions[deposition_id]

    def _require(self, deposition_id: int) -> dict:
        try:
            return self._depositions[deposition_id]
        except KeyError as exc:
            raise DepositionNotFound(f"Deposition {deposition_id} not found") from exc

    @staticmethod
    def _snapshot(deposition: dict, *, published: bool = False) -> dict:
        """Return a copy with the links the Zenodo client may read."""
        snapshot = copy.deepcopy(deposition)
        pending = snapshot.pop("_pending_metadata", None)
        if pending is not None:
            if published:
                snapshot["state"] = "published"
            else:
                snapshot["metadata"] = pending
        deposition_id = snapshot["id"]
        snapshot["links"] = {
            "self": f"/api/deposit/depositions/{deposition_id}",
            "html": f"/records/{deposition_id}",
            "files": f"/api/deposit/depositions/{deposition_id}/files",
            "publish": f"/api/deposit/depositions/{deposition_id}/actions/publish",
            "newversion": f"/api/deposit/depositions/{deposition_id}/actions/newversion",
        }
        return snapshot
