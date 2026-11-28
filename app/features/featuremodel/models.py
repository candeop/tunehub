"""UVL-specific aliases for the generic dataset/item models.

The concrete tables are now ``data_set``/``dataset_item``/``item_meta_data`` and
are owned by the dataset feature. This module keeps the historical UVL names
importable so existing code and tests do not need to change in lockstep.
"""

from app.features.dataset.models import (
    FMMetrics,
    FeatureModel,
    ItemMetaData,
    UVLDataset,
    UVLModel,
)

# Historical names used throughout the UVL feature.
FMMetaData = ItemMetaData
DataSet = UVLDataset

__all__ = [
    "DataSet",
    "FMMetaData",
    "FMMetrics",
    "FeatureModel",
    "ItemMetaData",
    "UVLDataset",
    "UVLModel",
]
