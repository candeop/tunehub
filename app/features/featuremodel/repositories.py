from app.features.dataset.repositories import DatasetItemRepository, ItemMetaDataRepository


class FeatureModelRepository(DatasetItemRepository):
    """UVL-flavoured name for the generic dataset-item repository."""

    def count_feature_models(self) -> int:
        return self.count_items()


class FMMetaDataRepository(ItemMetaDataRepository):
    """UVL-flavoured name for the generic item-metadata repository."""
