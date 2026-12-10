"""Unit tests for the Fakenodo deposition store.

These tests exercise the in-memory model directly: no Flask app, database or
HTTP server is involved. The DOI/version rules are the important contract.
"""

import pytest

from fakenodo.store import DepositionNotFound, FakenodoStore, InvalidDepositionState

pytestmark = pytest.mark.unit


def _published(store, metadata=None):
    created = store.create_deposition(metadata or {"title": "Sample"})
    return store.publish_deposition(created["id"])


def test_create_returns_a_draft_with_a_concept_family_and_no_version_doi():
    store = FakenodoStore()

    deposition = store.create_deposition({"title": "Sample"})

    assert deposition["state"] == "draft"
    assert deposition["version"] == 0
    assert deposition["doi"] is None
    assert deposition["conceptrecid"] == str(deposition["id"])
    assert deposition["conceptdoi"].startswith("10.5072/zenodo.concept.")
    assert deposition["metadata"] == {"title": "Sample"}


def test_publish_mints_a_version_doi_and_keeps_the_concept_doi():
    store = FakenodoStore()

    published = _published(store)

    assert published["state"] == "published"
    assert published["submitted"] is True
    assert published["doi"] == f"10.5072/zenodo.{published['id']}"
    assert published["conceptdoi"].startswith("10.5072/zenodo.concept.")
    assert published["doi"] != published["conceptdoi"]


def test_metadata_edit_keeps_the_same_version_doi():
    store = FakenodoStore()
    published = _published(store, {"title": "Before"})

    updated = store.update_metadata(published["id"], {"title": "After"})
    fetched = store.get_deposition(published["id"])

    assert updated["metadata"] == {"title": "After"}
    assert updated["doi"] == published["doi"]
    assert fetched["doi"] == published["doi"]
    assert fetched["conceptdoi"] == published["conceptdoi"]


def test_new_version_creates_a_draft_in_the_same_concept_family():
    store = FakenodoStore()
    published = _published(store)

    new_version = store.create_new_version(published["id"])

    assert new_version["id"] != published["id"]
    assert new_version["state"] == "draft"
    assert new_version["doi"] is None
    assert new_version["version"] == published["version"] + 1
    assert new_version["conceptrecid"] == published["conceptrecid"]
    assert new_version["conceptdoi"] == published["conceptdoi"]


def test_adding_a_file_and_publishing_a_new_version_mints_a_new_doi():
    store = FakenodoStore()
    draft = store.create_deposition()
    store.add_file(draft["id"], "model.uvl", size=12)
    first = store.publish_deposition(draft["id"])

    new_version = store.create_new_version(first["id"])
    store.add_file(new_version["id"], "another.uvl", size=8)
    second = store.publish_deposition(new_version["id"])

    assert second["doi"] != first["doi"]
    assert second["conceptdoi"] == first["conceptdoi"]
    assert second["conceptrecid"] == first["conceptrecid"]
    assert {file["filename"] for file in second["files"]} == {"model.uvl", "another.uvl"}
    assert {file["filename"] for file in first["files"]} == {"model.uvl"}


def test_published_depositions_reject_direct_file_changes():
    store = FakenodoStore()
    published = _published(store)

    with pytest.raises(InvalidDepositionState, match="create a new version"):
        store.add_file(published["id"], "late.uvl")


def test_new_version_requires_a_published_source():
    store = FakenodoStore()
    draft = store.create_deposition()

    with pytest.raises(InvalidDepositionState):
        store.create_new_version(draft["id"])


def test_delete_removes_only_the_requested_deposition():
    store = FakenodoStore()
    first = store.create_deposition({"title": "First"})
    second = store.create_deposition({"title": "Second"})

    store.delete_deposition(first["id"])

    assert [item["id"] for item in store.list_depositions()] == [second["id"]]
    with pytest.raises(DepositionNotFound):
        store.get_deposition(first["id"])


def test_snapshots_do_not_expose_internal_state():
    store = FakenodoStore()
    deposition = store.create_deposition({"title": "Initial"})

    deposition["metadata"]["title"] = "Mutated outside the store"
    fetched = store.get_deposition(deposition["id"])

    assert fetched["metadata"]["title"] == "Initial"
