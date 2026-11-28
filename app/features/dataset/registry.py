"""Registry of dataset types supported by the hub.

The hub is meant to grow by adding new dataset/item types without touching the
core dataset, file or author tables. Each type registers:

* the SQLAlchemy model used for its datasets (a ``BaseDataset`` subclass),
* the model used for its items (a ``BaseDatasetItem`` subclass),
* the metadata model shared by its items,
* the file extensions it accepts and a human-readable label.

Phase 1 only registers the existing UVL type plus a MusicXML placeholder. The
registry is intentionally small: form classes, validators, previews and search
adapters will be added here as the new type is implemented.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DatasetType:
    name: str
    dataset_model: type
    item_model: type
    item_metadata_model: type
    label: str = ""
    file_extensions: tuple[str, ...] = field(default_factory=tuple)


class DatasetTypeRegistry:
    def __init__(self) -> None:
        self._types: dict[str, DatasetType] = {}

    def register(
        self,
        name: str,
        *,
        dataset_model: type,
        item_model: type,
        item_metadata_model: type,
        label: str = "",
        file_extensions: tuple[str, ...] = (),
    ) -> DatasetType:
        if name in self._types:
            raise ValueError(f"Dataset type {name!r} is already registered")
        entry = DatasetType(
            name=name,
            dataset_model=dataset_model,
            item_model=item_model,
            item_metadata_model=item_metadata_model,
            label=label or name,
            file_extensions=tuple(file_extensions),
        )
        self._types[name] = entry
        return entry

    def get(self, name: str) -> DatasetType:
        try:
            return self._types[name]
        except KeyError as exc:
            known = ", ".join(sorted(self._types)) or "none"
            raise ValueError(f"Unknown dataset type {name!r} (known: {known})") from exc

    def dataset_model(self, name: str) -> type:
        return self.get(name).dataset_model

    def item_model(self, name: str) -> type:
        return self.get(name).item_model

    def item_metadata_model(self, name: str) -> type:
        return self.get(name).item_metadata_model

    def all(self) -> tuple[DatasetType, ...]:
        return tuple(self._types.values())

    def names(self) -> tuple[str, ...]:
        return tuple(self._types)

    def __contains__(self, name: object) -> bool:
        return name in self._types


dataset_type_registry = DatasetTypeRegistry()
