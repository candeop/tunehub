"""Tests for the generic dataset/item model layer introduced with MusicXML.

Phase 1 does not implement MusicXML upload yet; these tests pin the type
registry and the polymorphic model/repository behaviour that the new type will
build on, while making sure the UVL aliases keep working.
"""

import pytest

from app.features.dataset.models import (
    BaseDataset,
    BaseDatasetItem,
    DataSet,
    FeatureModel,
    ItemMetaData,
    MusicXMLDataset,
    MusicXMLScore,
    UVLDataset,
    UVLModel,
)
from app.features.dataset.registry import DatasetTypeRegistry, dataset_type_registry
from app.features.featuremodel.models import FMMetaData


@pytest.mark.unit
def test_registry_knows_uvl_and_the_musicxml_placeholder():
    assert set(dataset_type_registry.names()) == {"uvl", "musicxml"}

    uvl = dataset_type_registry.get("uvl")
    assert uvl.dataset_model is UVLDataset
    assert uvl.item_model is UVLModel
    assert uvl.item_metadata_model is ItemMetaData
    assert uvl.file_extensions == (".uvl",)

    musicxml = dataset_type_registry.get("musicxml")
    assert musicxml.dataset_model is MusicXMLDataset
    assert musicxml.item_model is MusicXMLScore
    assert musicxml.item_metadata_model is ItemMetaData
    assert musicxml.file_extensions == (".musicxml",)


@pytest.mark.unit
def test_registry_rejects_an_unregistered_type():
    with pytest.raises(ValueError, match="Unknown dataset type"):
        dataset_type_registry.dataset_model("pdf")


@pytest.mark.unit
def test_legacy_names_are_aliases_of_the_typed_models():
    assert DataSet is UVLDataset
    assert FeatureModel is UVLModel
    assert FMMetaData is ItemMetaData


@pytest.mark.unit
def test_uvl_column_names_remain_usable_as_synonyms():
    metadata = ItemMetaData(uvl_filename="model.uvl", title="Model")
    assert metadata.filename == "model.uvl"

    item = UVLModel(fm_meta_data_id=7)
    assert item.item_meta_data_id == 7


@pytest.mark.unit
def test_model_constructors_default_to_type_appropriate_discriminators():
    assert UVLDataset().type == "uvl"
    assert UVLModel().type == "uvl"
    assert MusicXMLDataset().type == "musicxml"
    assert MusicXMLScore().type == "musicxml"


@pytest.mark.unit
def test_registry_can_be_configured_with_type_adapters():
    registry = DatasetTypeRegistry()
    registry.register(
        "example",
        dataset_model=UVLDataset,
        item_model=UVLModel,
        item_metadata_model=ItemMetaData,
        file_extensions=(".uvl",),
    )
    updated = registry.configure(
        "example",
        label="Example",
        form_class=object,
        validator=lambda _: [],
        preview_builder=lambda _: {},
        search_fields=("filename", "title"),
    )
    assert updated is registry.get("example")
    assert updated.label == "Example"
    assert updated.form_class is object
    assert registry.search_fields("example") == ("filename", "title")


@pytest.mark.unit
def test_registry_resolves_a_file_extension_to_its_type():
    assert dataset_type_registry.type_for_extension(".uvl") == "uvl"
    assert dataset_type_registry.type_for_extension(".musicxml") == "musicxml"
    assert dataset_type_registry.type_for_extension(".UVL") == "uvl"
    assert dataset_type_registry.type_for_extension(".pdf") is None


@pytest.mark.repository
def test_repositories_create_and_load_typed_datasets_and_items(test_app, clean_database):
    from app.features.auth.repositories import UserRepository
    from app.features.dataset.models import PublicationType
    from app.features.dataset.repositories import (
        DataSetRepository,
        DatasetItemRepository,
        DSMetaDataRepository,
        ItemMetaDataRepository,
    )

    user = UserRepository().create(email="types@example.com", password="secret")
    ds_meta = DSMetaDataRepository().create(
        title="Typed dataset",
        description="description",
        publication_type=PublicationType.NONE,
    )
    item_meta = ItemMetaDataRepository().create(
        filename="score.musicxml",
        title="Score",
        description="description",
        publication_type=PublicationType.NONE,
    )

    datasets = DataSetRepository()
    items = DatasetItemRepository()
    uvl_ds = datasets.create(user_id=user.id, ds_meta_data_id=ds_meta.id)
    musicxml_ds = datasets.create(
        dataset_type="musicxml", user_id=user.id, ds_meta_data_id=ds_meta.id
    )
    uvl_item = items.create(data_set_id=uvl_ds.id, item_meta_data_id=item_meta.id)
    score = items.create(
        item_type="musicxml", data_set_id=musicxml_ds.id, item_meta_data_id=item_meta.id
    )

    assert isinstance(uvl_ds, UVLDataset)
    assert isinstance(musicxml_ds, MusicXMLDataset)
    assert isinstance(uvl_item, UVLModel)
    assert isinstance(score, MusicXMLScore)

    assert BaseDataset.query.count() == 2
    assert UVLDataset.query.count() == 1
    assert MusicXMLDataset.query.count() == 1
    assert BaseDatasetItem.query.count() == 2
    assert UVLModel.query.count() == 1
    assert MusicXMLScore.query.count() == 1
