import re
from datetime import datetime, time, timedelta

import unidecode
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import Integer, String, cast, func, or_

from app.features.dataset.models import (
    Author,
    BaseDataset,
    BaseDatasetItem,
    DSMetaData,
    DSMetrics,
    ItemMetaData,
    PublicationType,
)
from app.features.dataset.registry import dataset_type_registry
from app.features.explore.filters import normalize_tags, parse_iso_date, parse_optional_int


class ExploreRepository(BaseRepository):
    def __init__(self):
        super().__init__(BaseDataset)

    def filter(
        self,
        query="",
        sorting="newest",
        publication_type="any",
        tags=None,
        author="",
        date_from=None,
        date_to=None,
        min_models=None,
        max_models=None,
        min_features=None,
        max_features=None,
        **kwargs,
    ):
        """Search datasets with free text and advanced filters.

        Filter categories combine with AND. Words inside ``query`` and the
        values inside ``tags`` combine with OR. Dates are inclusive at both
        ends. Model ranges count the dataset items, so they always agree with
        the models listed on the dataset page. Feature ranges use the numeric
        value stored in ``DSMetrics`` because features are not stored per item.
        """
        # Normalize and remove unwanted characters
        normalized_query = unidecode.unidecode(query).lower()
        cleaned_query = re.sub(r'[,.":\'()\[\]^;!¡¿?]', "", normalized_query)

        filters = []
        for word in cleaned_query.split():
            filters.append(DSMetaData.title.ilike(f"%{word}%"))
            filters.append(DSMetaData.description.ilike(f"%{word}%"))
            filters.append(Author.name.ilike(f"%{word}%"))
            filters.append(Author.affiliation.ilike(f"%{word}%"))
            filters.append(Author.orcid.ilike(f"%{word}%"))
            filters.append(ItemMetaData.filename.ilike(f"%{word}%"))
            filters.append(ItemMetaData.title.ilike(f"%{word}%"))
            filters.append(ItemMetaData.description.ilike(f"%{word}%"))
            filters.append(ItemMetaData.publication_doi.ilike(f"%{word}%"))
            filters.append(ItemMetaData.tags.ilike(f"%{word}%"))
            filters.append(DSMetaData.tags.ilike(f"%{word}%"))
            if "musicxml_metadata" in dataset_type_registry.search_fields("musicxml"):
                filters.append(cast(ItemMetaData.musicxml_metadata, String).ilike(f"%{word}%"))

        datasets = (
            self.model.query.join(BaseDataset.ds_meta_data)
            .join(DSMetaData.authors)
            .join(BaseDataset.items)
            .join(BaseDatasetItem.item_meta_data)
            .filter(DSMetaData.dataset_doi.isnot(None))  # Exclude datasets with empty dataset_doi
        )

        if filters:
            datasets = datasets.filter(or_(*filters))

        if publication_type != "any":
            matching_type = None
            for member in PublicationType:
                if member.value.lower() == publication_type:
                    matching_type = member
                    break

            if matching_type is not None:
                datasets = datasets.filter(DSMetaData.publication_type == matching_type.name)

        normalized_tags = normalize_tags(tags)
        if normalized_tags:
            datasets = datasets.filter(or_(*(DSMetaData.tags.ilike(f"%{tag}%") for tag in normalized_tags)))

        author = str(author).strip() if author else ""
        if author:
            datasets = datasets.filter(
                or_(
                    Author.name.ilike(f"%{author}%"),
                    Author.affiliation.ilike(f"%{author}%"),
                    Author.orcid.ilike(f"%{author}%"),
                )
            )

        start_date = parse_iso_date(date_from)
        if start_date is not None:
            datasets = datasets.filter(self.model.created_at >= datetime.combine(start_date, time.min))

        end_date = parse_iso_date(date_to)
        if end_date is not None:
            datasets = datasets.filter(self.model.created_at < datetime.combine(end_date + timedelta(days=1), time.min))

        minimum_models = parse_optional_int(min_models)
        maximum_models = parse_optional_int(max_models)
        minimum_features = parse_optional_int(min_features)
        maximum_features = parse_optional_int(max_features)

        if minimum_models is not None or maximum_models is not None:
            item_counts = (
                BaseDatasetItem.query.with_entities(
                    BaseDatasetItem.data_set_id.label("data_set_id"),
                    func.count(BaseDatasetItem.id).label("item_count"),
                )
                .group_by(BaseDatasetItem.data_set_id)
                .subquery()
            )
            datasets = datasets.join(item_counts, item_counts.c.data_set_id == self.model.id)

            if minimum_models is not None:
                datasets = datasets.filter(item_counts.c.item_count >= minimum_models)
            if maximum_models is not None:
                datasets = datasets.filter(item_counts.c.item_count <= maximum_models)

        if minimum_features is not None or maximum_features is not None:
            datasets = datasets.join(DSMetrics, DSMetaData.ds_metrics_id == DSMetrics.id)
            datasets = datasets.filter(DSMetrics.number_of_features.isnot(None), DSMetrics.number_of_features != "")

            if minimum_features is not None:
                datasets = datasets.filter(cast(DSMetrics.number_of_features, Integer) >= minimum_features)
            if maximum_features is not None:
                datasets = datasets.filter(cast(DSMetrics.number_of_features, Integer) <= maximum_features)

        # Order by created_at
        if sorting == "oldest":
            datasets = datasets.order_by(self.model.created_at.asc())
        else:
            datasets = datasets.order_by(self.model.created_at.desc())

        return datasets.all()
