import hashlib
import logging
import os
import shutil
import uuid
from typing import Optional

from flask import request
from splent_framework.services.BaseService import BaseService

from app.features.auth.services import AuthenticationService
from app.features.dataset.models import (
    Author,
    BaseDataset,
    DatasetMetadataChange,
    DSMetaData,
    DSViewRecord,
    PublicationType,
)
from app.features.dataset.registry import dataset_type_registry
from app.features.dataset.repositories import (
    AuthorRepository,
    DatasetItemRepository,
    DataSetRepository,
    DOIMappingRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
    ItemMetaDataRepository,
)
from app.features.hubfile.repositories import (
    HubfileDownloadRecordRepository,
    HubfileRepository,
    HubfileViewRecordRepository,
)
from app.storage import dataset_folder

logger = logging.getLogger(__name__)


def calculate_checksum_and_size(file_path):
    file_size = os.path.getsize(file_path)
    with open(file_path, "rb") as file:
        content = file.read()
        hash_md5 = hashlib.md5(content).hexdigest()
        return hash_md5, file_size


class DataSetService(BaseService):
    def __init__(self):
        super().__init__(DataSetRepository())
        self.item_repository = DatasetItemRepository()
        self.author_repository = AuthorRepository()
        self.dsmetadata_repository = DSMetaDataRepository()
        self.item_metadata_repository = ItemMetaDataRepository()
        self.dsdownloadrecord_repository = DSDownloadRecordRepository()
        self.hubfiledownloadrecord_repository = HubfileDownloadRecordRepository()
        self.hubfilerepository = HubfileRepository()
        self.dsviewrecord_repostory = DSViewRecordRepository()
        self.hubfileviewrecord_repository = HubfileViewRecordRepository()

        # Backwards-compatible aliases for the UVL-only names.
        self.feature_model_repository = self.item_repository
        self.fmmetadata_repository = self.item_metadata_repository

    def get_for_metadata_edit(self, dataset_id: int, lock: bool = False) -> BaseDataset | None:
        return self.repository.get_for_metadata_edit(dataset_id, lock)

    @staticmethod
    def editable_metadata(dataset: BaseDataset) -> dict:
        metadata = dataset.ds_meta_data
        return {
            "title": metadata.title,
            "description": metadata.description.replace("\r\n", "\n"),
            "publication_type": metadata.publication_type.value,
            "publication_doi": metadata.publication_doi or None,
            "tags": metadata.tags or None,
            "authors": [
                {"name": author.name, "affiliation": author.affiliation or None, "orcid": author.orcid or None}
                for author in metadata.authors
            ],
        }

    def edit_metadata(self, dataset: BaseDataset, editor_id: int, submitted: dict) -> bool:
        from app.features.zenodo.services import ZenodoService

        previous = self.editable_metadata(dataset)
        changes = {
            field: {"old": old, "new": submitted[field]} for field, old in previous.items() if old != submitted[field]
        }
        if not changes:
            return False

        session = self.repository.session
        metadata = dataset.ds_meta_data
        try:
            for field in changes:
                if field == "authors":
                    for author in metadata.authors:
                        session.delete(author)
                    metadata.authors = [Author(**values) for values in submitted["authors"]]
                elif field == "publication_type":
                    metadata.publication_type = PublicationType(submitted[field])
                else:
                    setattr(metadata, field, submitted[field])

            dataset.minor_version += 1
            session.add(
                DatasetMetadataChange(
                    dataset_id=dataset.id,
                    editor_id=editor_id,
                    major_version=dataset.major_version,
                    minor_version=dataset.minor_version,
                    changes=changes,
                )
            )
            session.flush()
            ZenodoService().edit_published_metadata(dataset, changes)
            session.commit()
        except Exception:
            session.rollback()
            raise
        return True

    def move_dataset_items(self, dataset: BaseDataset):
        current_user = AuthenticationService().get_authenticated_user()
        source_dir = current_user.temp_folder()

        dest_dir = dataset_folder(current_user.id, dataset.id)

        os.makedirs(dest_dir, exist_ok=True)

        for item in dataset.items:
            filename = item.item_meta_data.filename
            shutil.move(os.path.join(source_dir, filename), dest_dir)

    # Backwards-compatible alias.
    move_feature_models = move_dataset_items

    def get_synchronized(self, current_user_id: int) -> list[BaseDataset]:
        return self.repository.get_synchronized(current_user_id)

    def get_unsynchronized(self, current_user_id: int) -> list[BaseDataset]:
        return self.repository.get_unsynchronized(current_user_id)

    def get_unsynchronized_dataset(self, current_user_id: int, dataset_id: int) -> BaseDataset:
        return self.repository.get_unsynchronized_dataset(current_user_id, dataset_id)

    def latest_synchronized(self):
        return self.repository.latest_synchronized()

    def count_synchronized_datasets(self):
        return self.repository.count_synchronized_datasets()

    def count_authors(self) -> int:
        return self.author_repository.count()

    def count_dsmetadata(self) -> int:
        return self.dsmetadata_repository.count()

    def total_dataset_downloads(self) -> int:
        return self.dsdownloadrecord_repository.total_dataset_downloads()

    def total_dataset_views(self) -> int:
        return self.dsviewrecord_repostory.total_dataset_views()

    def create_from_form(self, form, current_user) -> BaseDataset:
        dataset_type = form.get_dataset_type() if hasattr(form, "get_dataset_type") else "uvl"
        main_author = {
            "name": f"{current_user.profile.surname}, {current_user.profile.name}",
            "affiliation": current_user.profile.affiliation,
            "orcid": current_user.profile.orcid,
        }
        try:
            logger.info(f"Creating dsmetadata...: {form.get_dsmetadata()}")
            dsmetadata = self.dsmetadata_repository.create(**form.get_dsmetadata())
            for author_data in [main_author] + form.get_authors():
                author = self.author_repository.create(commit=False, ds_meta_data_id=dsmetadata.id, **author_data)
                dsmetadata.authors.append(author)

            dataset = self.create(
                commit=False,
                dataset_type=dataset_type,
                user_id=current_user.id,
                ds_meta_data_id=dsmetadata.id,
            )

            item_forms = form.get_item_forms(dataset_type) if hasattr(form, "get_item_forms") else form.feature_models
            for item_form in item_forms:
                filename = item_form.filename.data
                metadata_values = dict(item_form.get_item_metadata())

                # Extract before inserting: the metadata columns are NOT NULL,
                # so defaults must be filled before the first flush.
                extractor = dataset_type_registry.metadata_extractor(dataset_type)
                extracted = None
                if extractor is not None:
                    extracted = extractor(os.path.join(current_user.temp_folder(), filename))
                    if not metadata_values.get("title"):
                        metadata_values["title"] = extracted.get("title") or filename
                    if not metadata_values.get("description"):
                        metadata_values["description"] = extracted.get("description") or f"Uploaded {dataset_type} file"
                    if not metadata_values.get("tags"):
                        metadata_values["tags"] = dataset_type
                    metadata_values["musicxml_metadata"] = extracted

                if not metadata_values.get("title"):
                    metadata_values["title"] = filename
                if not metadata_values.get("description"):
                    metadata_values["description"] = f"Uploaded {dataset_type} file"
                if not metadata_values.get("publication_type"):
                    metadata_values["publication_type"] = PublicationType.NONE.name

                item_metadata = self.item_metadata_repository.create(commit=False, **metadata_values)

                for author_data in item_form.get_authors():
                    author = self.author_repository.create(
                        commit=False, item_meta_data_id=item_metadata.id, **author_data
                    )
                    item_metadata.authors.append(author)

                if extracted and not item_form.get_authors():
                    for name in extracted.get("composers", []):
                        author = self.author_repository.create(
                            commit=False, item_meta_data_id=item_metadata.id, name=name
                        )
                        item_metadata.authors.append(author)

                item = self.item_repository.create(
                    commit=False,
                    item_type=dataset_type,
                    data_set_id=dataset.id,
                    item_meta_data_id=item_metadata.id,
                )

                # Associated file for this dataset item.
                file_path = os.path.join(current_user.temp_folder(), filename)
                checksum, size = calculate_checksum_and_size(file_path)

                file = self.hubfilerepository.create(
                    commit=False, name=filename, checksum=checksum, size=size, item_id=item.id
                )
                item.files.append(file)
            self.repository.session.commit()
        except Exception as exc:
            logger.info(f"Exception creating dataset from form...: {exc}")
            self.repository.session.rollback()
            raise exc
        return dataset

    def update_dsmetadata(self, id, **kwargs):
        return self.dsmetadata_repository.update(id, **kwargs)

    def save_temp_file(self, file, current_user, dataset_type: str = "uvl") -> dict:
        """Persist a temp upload for *dataset_type* after validating it.

        The accepted extension is looked up in the type registry, so adding a
        new dataset type does not require a new route. Collisions are
        disambiguated by appending ``" (n)"`` to the filename.
        """
        try:
            entry = dataset_type_registry.get(dataset_type)
        except ValueError:
            return {"status": "error", "code": 400, "message": "No valid file"}

        extension = os.path.splitext(file.filename or "")[1].lower() if file else ""
        if not file or dataset_type_registry.type_for_extension(extension) != dataset_type:
            return {"status": "error", "code": 400, "message": "No valid file"}

        temp_folder = current_user.temp_folder()
        os.makedirs(temp_folder, exist_ok=True)

        filename = file.filename
        target = os.path.join(temp_folder, filename)
        if os.path.exists(target):
            base, ext = os.path.splitext(filename)
            i = 1
            while os.path.exists(os.path.join(temp_folder, f"{base} ({i}){ext}")):
                i += 1
            filename = f"{base} ({i}){ext}"
            target = os.path.join(temp_folder, filename)

        try:
            file.save(target)
        except Exception as exc:
            return {"status": "error", "code": 500, "message": str(exc)}

        validator = entry.validator
        if validator is not None:
            errors = validator(target)
            if errors:
                os.remove(target)
                return {"status": "error", "code": 400, "message": errors[0]}

        return {
            "status": "ok",
            "code": 200,
            "message": f"{entry.label} uploaded and validated successfully",
            "filename": filename,
        }

    # Legacy name used by the original UVL-only upload endpoint/tests.
    save_temp_uvl = save_temp_file

    def delete_temp_file(self, filename: str, current_user) -> dict:
        """Remove a previously-uploaded UVL from the user's temp folder."""
        if not filename:
            return {"status": "error", "code": 400, "error": "Error: filename missing"}
        target = os.path.join(current_user.temp_folder(), filename)
        if not os.path.exists(target):
            return {"status": "error", "code": 404, "error": "Error: File not found"}
        os.remove(target)
        return {"status": "ok", "code": 200, "message": "File deleted successfully"}

    def upload_dataset(self, form, current_user) -> dict:
        """End-to-end dataset upload: persist locally, push to Zenodo, clean up.

        Returns a result dict with ``status`` ("ok" | "partial" | "error") and a
        ``message`` summarising what happened. The route layer only needs to
        translate that into a JSON response — none of this orchestration
        belongs in a request handler.
        """
        # ── Persist locally ─────────────────────────────────────────────
        try:
            dataset = self.create_from_form(form=form, current_user=current_user)
            logger.info("Created dataset: %s", dataset)
            self.move_dataset_items(dataset)
        except Exception as exc:
            logger.exception("Exception while creating dataset locally: %s", exc)
            return {"status": "error", "code": 400, "message": str(exc)}

        # ── Push to Zenodo (best-effort: failure here is "partial") ─────
        # Imported inside the method to avoid a circular import at module load.
        from app.features.zenodo.services import ZenodoService

        zenodo = ZenodoService()
        zenodo_data = {}
        try:
            zenodo_data = zenodo.create_new_deposition(dataset) or {}
        except Exception as exc:
            logger.exception("Exception while creating deposition in Zenodo: %s", exc)

        if zenodo_data.get("conceptrecid"):
            deposition_id = zenodo_data.get("id")
            self.update_dsmetadata(dataset.ds_meta_data_id, deposition_id=deposition_id)
            try:
                for item in dataset.items:
                    zenodo.upload_file(dataset, deposition_id, item)
                zenodo.publish_deposition(deposition_id)
                deposition_doi = zenodo.get_doi(deposition_id)
                self.update_dsmetadata(dataset.ds_meta_data_id, dataset_doi=deposition_doi)
            except Exception as exc:
                msg = f"could not upload feature models to Zenodo and update DOI: {exc}"
                # The local dataset already exists; surface a 200 with a warning.
                return {"status": "partial", "code": 200, "message": msg}

        # ── Clean up the user's temp folder ─────────────────────────────
        temp_path = current_user.temp_folder()
        if os.path.isdir(temp_path):
            shutil.rmtree(temp_path)

        return {"status": "ok", "code": 200, "message": "Everything works!"}

    def build_download_archive(self, dataset: BaseDataset) -> tuple[str, str]:
        """Zip the dataset's uploaded files and return ``(zip_path, filename)``.

        ``zip_path`` lives under a fresh tempdir; the caller is responsible for
        sending it (usually via ``send_from_directory``) — Linux keeps the
        inode alive until the response stream drains, so the tempdir can be
        left to OS cleanup.
        """
        import tempfile
        from zipfile import ZipFile

        source_dir = dataset_folder(dataset.user_id, dataset.id)
        tmp_dir = tempfile.mkdtemp()
        zip_name = f"dataset_{dataset.id}.zip"
        zip_path = os.path.join(tmp_dir, zip_name)

        with ZipFile(zip_path, "w") as zipf:
            for subdir, _dirs, files in os.walk(source_dir):
                for filename in files:
                    full_path = os.path.join(subdir, filename)
                    relative_path = os.path.relpath(full_path, source_dir)
                    zipf.write(full_path, arcname=os.path.join(zip_name[:-4], relative_path))

        return tmp_dir, zip_name

    def get_uvlhub_doi(self, dataset: BaseDataset) -> str:
        domain = os.getenv("DOMAIN", "localhost")
        return f"http://{domain}/doi/{dataset.ds_meta_data.dataset_doi}"


class AuthorService(BaseService):
    def __init__(self):
        super().__init__(AuthorRepository())


class DSDownloadRecordService(BaseService):
    def __init__(self):
        super().__init__(DSDownloadRecordRepository())

    def record_download(self, user, dataset_id: int, cookie: str) -> None:
        """Record a download once per (user/anonymous, dataset, cookie) tuple."""
        from datetime import datetime, timezone

        user_id = user.id if user.is_authenticated else None
        if self.repository.find_by_user_dataset_cookie(user_id, dataset_id, cookie):
            return
        self.create(
            user_id=user_id,
            dataset_id=dataset_id,
            download_date=datetime.now(timezone.utc),
            download_cookie=cookie,
        )


class DSMetaDataService(BaseService):
    def __init__(self):
        super().__init__(DSMetaDataRepository())

    def update(self, id, **kwargs):
        return self.repository.update(id, **kwargs)

    def filter_by_doi(self, doi: str) -> Optional[DSMetaData]:
        return self.repository.filter_by_doi(doi)


class DSViewRecordService(BaseService):
    def __init__(self):
        super().__init__(DSViewRecordRepository())

    def the_record_exists(self, dataset: BaseDataset, user_cookie: str):
        return self.repository.the_record_exists(dataset, user_cookie)

    def create_new_record(self, dataset: BaseDataset, user_cookie: str) -> DSViewRecord:
        return self.repository.create_new_record(dataset, user_cookie)

    def create_cookie(self, dataset: BaseDataset) -> str:

        user_cookie = request.cookies.get("view_cookie")
        if not user_cookie:
            user_cookie = str(uuid.uuid4())

        existing_record = self.the_record_exists(dataset=dataset, user_cookie=user_cookie)

        if not existing_record:
            self.create_new_record(dataset=dataset, user_cookie=user_cookie)

        return user_cookie


class DOIMappingService(BaseService):
    def __init__(self):
        super().__init__(DOIMappingRepository())

    def get_new_doi(self, old_doi: str) -> str:
        doi_mapping = self.repository.get_new_doi(old_doi)
        if doi_mapping:
            return doi_mapping.dataset_doi_new
        else:
            return None


class SizeService:

    def __init__(self):
        pass

    def get_human_readable_size(self, size: int) -> str:
        if size < 1024:
            return f"{size} bytes"
        elif size < 1024**2:
            return f"{round(size / 1024, 2)} KB"
        elif size < 1024**3:
            return f"{round(size / (1024 ** 2), 2)} MB"
        else:
            return f"{round(size / (1024 ** 3), 2)} GB"
