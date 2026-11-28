"""Registry of dataset types supported by the hub.

The hub grows by adding new dataset/item types without touching the core
dataset, file or author tables. Each type registers its SQLAlchemy models and
can additionally provide the UI/validation/search adapters that the generic
flows dispatch through:

* ``form_class`` — WTForms form for an item of this type,
* ``validator`` — callable validating an uploaded file,
* ``preview_builder`` — callable producing a preview payload for a stored file,
* ``search_fields`` — extra metadata attributes included in explore search.

UVL and a MusicXML placeholder are registered in ``dataset.models``; the
``musicxml`` feature configures its adapters on import.
"""

from dataclasses import dataclass, field, replace


@dataclass
class DatasetType:
    name: str
    dataset_model: type
    item_model: type
    item_metadata_model: type
    label: str = ""
    file_extensions: tuple[str, ...] = field(default_factory=tuple)
    form_class: type | None = None
    validator: object | None = None
    metadata_extractor: object | None = None
    preview_builder: object | None = None
    search_fields: tuple[str, ...] = field(default_factory=tuple)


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
        form_class: type | None = None,
        validator: object | None = None,
        metadata_extractor: object | None = None,
        preview_builder: object | None = None,
        search_fields: tuple[str, ...] = (),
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
            form_class=form_class,
            validator=validator,
            metadata_extractor=metadata_extractor,
            preview_builder=preview_builder,
            search_fields=tuple(search_fields),
        )
        self._types[name] = entry
        return entry

    def configure(self, name: str, **fields) -> DatasetType:
        """Attach or replace adapters on an already registered type."""
        known = {
            "label",
            "file_extensions",
            "form_class",
            "validator",
            "metadata_extractor",
            "preview_builder",
            "search_fields",
        }
        unknown = set(fields) - known
        if unknown:
            raise ValueError(f"Unknown dataset type fields: {', '.join(sorted(unknown))}")
        entry = self.get(name)
        if "file_extensions" in fields:
            fields["file_extensions"] = tuple(fields["file_extensions"])
        if "search_fields" in fields:
            fields["search_fields"] = tuple(fields["search_fields"])
        updated = replace(entry, **fields)
        self._types[name] = updated
        return updated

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

    def form_class(self, name: str) -> type | None:
        return self.get(name).form_class

    def validator(self, name: str):
        return self.get(name).validator

    def metadata_extractor(self, name: str):
        return self.get(name).metadata_extractor

    def preview_builder(self, name: str):
        return self.get(name).preview_builder

    def search_fields(self, name: str) -> tuple[str, ...]:
        return self.get(name).search_fields

    def type_for_extension(self, extension: str) -> str | None:
        extension = extension.lower()
        for entry in self._types.values():
            if extension in entry.file_extensions:
                return entry.name
        return None

    def all(self) -> tuple[DatasetType, ...]:
        return tuple(self._types.values())

    def names(self) -> tuple[str, ...]:
        return tuple(self._types)

    def __contains__(self, name: object) -> bool:
        return name in self._types


dataset_type_registry = DatasetTypeRegistry()
