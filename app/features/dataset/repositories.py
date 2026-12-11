import logging
from datetime import datetime, timezone
from typing import Optional

from flask_login import current_user
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import desc, func
from sqlalchemy.orm import joinedload

from app.features.dataset.models import (
    Author,
    BaseDataset,
    BaseDatasetItem,
    DOIMapping,
    DSDownloadRecord,
    DSMetaData,
    DSViewRecord,
    ItemMetaData,
)
from app.features.dataset.registry import dataset_type_registry

logger = logging.getLogger(__name__)


class AuthorRepository(BaseRepository):
    def __init__(self):
        super().__init__(Author)


class DSDownloadRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSDownloadRecord)

    def total_dataset_downloads(self) -> int:
        return self.model.query.count()

    def find_by_user_dataset_cookie(self, user_id, dataset_id: int, cookie: str):
        return self.model.query.filter_by(user_id=user_id, dataset_id=dataset_id, download_cookie=cookie).first()


class DSMetaDataRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSMetaData)

    def filter_by_doi(self, doi: str) -> Optional[DSMetaData]:
        return self.model.query.filter_by(dataset_doi=doi).first()


class DSViewRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSViewRecord)

    def total_dataset_views(self) -> int:
        return self.model.query.count()

    def the_record_exists(self, dataset: BaseDataset, user_cookie: str):
        return self.model.query.filter_by(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_cookie=user_cookie,
        ).first()

    def create_new_record(self, dataset: BaseDataset, user_cookie: str) -> DSViewRecord:
        return self.create(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_date=datetime.now(timezone.utc),
            view_cookie=user_cookie,
        )


class DataSetRepository(BaseRepository):
    """Repository for every dataset type, not just UVL."""

    def __init__(self):
        super().__init__(BaseDataset)

    def create(self, commit: bool = True, dataset_type: str = "uvl", **kwargs) -> BaseDataset:
        model = dataset_type_registry.dataset_model(dataset_type)
        instance = model(**kwargs)
        self.session.add(instance)
        if commit:
            self.session.commit()
        else:
            self.session.flush()
        return instance

    def get_for_metadata_edit(self, dataset_id: int, lock: bool) -> Optional[BaseDataset]:
        query = self.model.query.filter_by(id=dataset_id)
        if lock:
            query = query.options(joinedload(BaseDataset.ds_meta_data).joinedload(DSMetaData.authors)).with_for_update()
        return query.one_or_none()

    def get_synchronized(self, current_user_id: int) -> list[BaseDataset]:
        return (
            self.model.query.join(DSMetaData)
            .filter(self.model.user_id == current_user_id, DSMetaData.dataset_doi.isnot(None))
            .order_by(self.model.created_at.desc())
            .all()
        )

    def get_unsynchronized(self, current_user_id: int) -> list[BaseDataset]:
        return (
            self.model.query.join(DSMetaData)
            .filter(self.model.user_id == current_user_id, DSMetaData.dataset_doi.is_(None))
            .order_by(self.model.created_at.desc())
            .all()
        )

    def get_unsynchronized_dataset(self, current_user_id: int, dataset_id: int) -> Optional[BaseDataset]:
        return (
            self.model.query.join(DSMetaData)
            .filter(
                self.model.user_id == current_user_id,
                self.model.id == dataset_id,
                DSMetaData.dataset_doi.is_(None),
            )
            .first()
        )

    def count_synchronized_datasets(self):
        return self.model.query.join(DSMetaData).filter(DSMetaData.dataset_doi.isnot(None)).count()

    def count_unsynchronized_datasets(self):
        return self.model.query.join(DSMetaData).filter(DSMetaData.dataset_doi.is_(None)).count()

    def paginate_for_user(self, user_id: int, page: int, per_page: int):
        return (
            self.model.query.filter(self.model.user_id == user_id)
            .order_by(self.model.created_at.desc())
            .paginate(page=page, per_page=per_page, error_out=False)
        )

    def count_for_user(self, user_id: int) -> int:
        return self.model.query.filter(self.model.user_id == user_id).count()

    def latest_synchronized(self):
        return (
            self.model.query.join(DSMetaData)
            .filter(DSMetaData.dataset_doi.isnot(None))
            .order_by(desc(self.model.id))
            .limit(5)
            .all()
        )


class DatasetItemRepository(BaseRepository):
    """Repository for every item type (UVL models, MusicXML scores, ...)."""

    def __init__(self):
        super().__init__(BaseDatasetItem)

    def create(self, commit: bool = True, item_type: str = "uvl", **kwargs) -> BaseDatasetItem:
        model = dataset_type_registry.item_model(item_type)
        instance = model(**kwargs)
        self.session.add(instance)
        if commit:
            self.session.commit()
        else:
            self.session.flush()
        return instance

    def count_items(self) -> int:
        return self.model.query.with_entities(func.count(self.model.id)).scalar() or 0


class ItemMetaDataRepository(BaseRepository):
    def __init__(self):
        super().__init__(ItemMetaData)


class DOIMappingRepository(BaseRepository):
    def __init__(self):
        super().__init__(DOIMapping)

    def get_new_doi(self, old_doi: str) -> str:
        return self.model.query.filter_by(dataset_doi_old=old_doi).first()
