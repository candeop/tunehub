from datetime import datetime, timezone
from enum import Enum

from flask import request
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import synonym

from app import db
from app.features.dataset.registry import dataset_type_registry
from app.features.zenodo.urls import get_zenodo_record_url


class PublicationType(Enum):
    NONE = "none"
    ANNOTATION_COLLECTION = "annotationcollection"
    BOOK = "book"
    BOOK_SECTION = "section"
    CONFERENCE_PAPER = "conferencepaper"
    DATA_MANAGEMENT_PLAN = "datamanagementplan"
    JOURNAL_ARTICLE = "article"
    PATENT = "patent"
    PREPRINT = "preprint"
    PROJECT_DELIVERABLE = "deliverable"
    PROJECT_MILESTONE = "milestone"
    PROPOSAL = "proposal"
    REPORT = "report"
    SOFTWARE_DOCUMENTATION = "softwaredocumentation"
    TAXONOMIC_TREATMENT = "taxonomictreatment"
    TECHNICAL_NOTE = "technicalnote"
    THESIS = "thesis"
    WORKING_PAPER = "workingpaper"
    OTHER = "other"


class Author(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    affiliation = db.Column(db.String(120))
    orcid = db.Column(db.String(120))
    ds_meta_data_id = db.Column(db.Integer, db.ForeignKey("ds_meta_data.id"))
    item_meta_data_id = db.Column(db.Integer, db.ForeignKey("item_meta_data.id"))

    # Backwards-compatible names from the UVL-only schema.
    fm_meta_data_id = synonym("item_meta_data_id")
    fm_metadata = synonym("item_metadata")

    def to_dict(self):
        return {"name": self.name, "affiliation": self.affiliation, "orcid": self.orcid}


class DSMetrics(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number_of_models = db.Column(db.String(120))
    number_of_features = db.Column(db.String(120))

    def __repr__(self):
        return f"DSMetrics<models={self.number_of_models}, features={self.number_of_features}>"


class DSMetaData(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    deposition_id = db.Column(db.Integer)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    publication_type = db.Column(SQLAlchemyEnum(PublicationType), nullable=False)
    publication_doi = db.Column(db.String(120))
    dataset_doi = db.Column(db.String(120))
    tags = db.Column(db.String(120))
    ds_metrics_id = db.Column(db.Integer, db.ForeignKey("ds_metrics.id"))
    ds_metrics = db.relationship("DSMetrics", uselist=False, backref="ds_meta_data", cascade="all, delete")
    authors = db.relationship("Author", backref="ds_meta_data", order_by=Author.id, cascade="all, delete")


class FMMetrics(db.Model):
    """Metrics for UVL items.

    Kept in the core model module so the ``ItemMetaData.fm_metrics`` relationship
    always resolves, even when the UVL feature has not been imported yet. The
    class is re-exported from ``featuremodel.models`` for backwards compatibility.
    """

    __tablename__ = "fm_metrics"
    id = db.Column(db.Integer, primary_key=True)
    solver = db.Column(db.Text)
    not_solver = db.Column(db.Text)

    def __repr__(self):
        return f"FMMetrics<solver={self.solver}, not_solver={self.not_solver}>"


class ItemMetaData(db.Model):
    """Metadata shared by every dataset item, regardless of its type.

    Type-specific columns live here for now (``uvl_version`` for UVL and
    ``musicxml_metadata`` for MusicXML). This keeps the single-table polymorphic
    design simple; if the type-specific payloads grow, they can be split into
    joined tables without changing the public model API.
    """

    __tablename__ = "item_meta_data"
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(120), nullable=False)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    publication_type = db.Column(SQLAlchemyEnum(PublicationType), nullable=False)
    publication_doi = db.Column(db.String(120))
    tags = db.Column(db.String(120))
    uvl_version = db.Column(db.String(120))
    musicxml_metadata = db.Column(db.JSON)
    fm_metrics_id = db.Column(db.Integer, db.ForeignKey("fm_metrics.id"))
    fm_metrics = db.relationship("FMMetrics", uselist=False, backref="fm_meta_data")
    authors = db.relationship(
        "Author",
        backref="item_metadata",
        lazy=True,
        cascade="all, delete",
        foreign_keys=[Author.item_meta_data_id],
    )

    # Backwards-compatible names from the UVL-only schema.
    uvl_filename = synonym("filename")
    feature_model = synonym("item")

    def __repr__(self):
        return f"FMMetaData<{self.title}>"


class BaseDataset(db.Model):
    """A dataset of items. ``type`` selects the concrete subclass."""

    __tablename__ = "data_set"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    ds_meta_data_id = db.Column(db.Integer, db.ForeignKey("ds_meta_data.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    type = db.Column(db.String(50), nullable=False, default="uvl")
    major_version = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    minor_version = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    ds_meta_data = db.relationship("DSMetaData", backref=db.backref("data_set", uselist=False))
    items = db.relationship("BaseDatasetItem", backref="data_set", lazy=True, cascade="all, delete")

    # Backwards-compatible name from the UVL-only schema.
    feature_models = synonym("items")

    __mapper_args__ = {"polymorphic_on": type, "polymorphic_identity": "base"}

    @property
    def version(self) -> str:
        return f"{self.major_version}.{self.minor_version}"

    def name(self):
        return self.ds_meta_data.title

    @property
    def type_label(self) -> str:
        """Human-readable label of this dataset's registered type."""
        return dataset_type_registry.get(self.type).label

    def files(self):
        return [file for item in self.feature_models for file in item.files]

    def delete(self):
        db.session.delete(self)
        db.session.commit()

    def get_cleaned_publication_type(self):
        return self.ds_meta_data.publication_type.name.replace("_", " ").title()

    def get_zenodo_url(self):
        if self.ds_meta_data.dataset_doi and self.ds_meta_data.deposition_id:
            return get_zenodo_record_url(self.ds_meta_data.deposition_id)
        return None

    def get_files_count(self):
        return sum(len(item.files) for item in self.feature_models)

    def get_file_total_size(self):
        return sum(file.size for item in self.feature_models for file in item.files)

    def get_file_total_size_for_human(self):
        from app.features.dataset.services import SizeService

        return SizeService().get_human_readable_size(self.get_file_total_size())

    def get_uvlhub_doi(self):
        from app.features.dataset.services import DataSetService

        return DataSetService().get_uvlhub_doi(self)

    def to_dict(self):
        return {
            "title": self.ds_meta_data.title,
            "id": self.id,
            "type": self.type,
            "created_at": self.created_at,
            "created_at_timestamp": int(self.created_at.timestamp()),
            "description": self.ds_meta_data.description,
            "authors": [author.to_dict() for author in self.ds_meta_data.authors],
            "publication_type": self.get_cleaned_publication_type(),
            "publication_doi": self.ds_meta_data.publication_doi,
            "dataset_doi": self.ds_meta_data.dataset_doi,
            "tags": self.ds_meta_data.tags.split(",") if self.ds_meta_data.tags else [],
            "url": self.get_uvlhub_doi(),
            "download": f'{request.host_url.rstrip("/")}/dataset/download/{self.id}',
            "zenodo": self.get_zenodo_url(),
            "files": [file.to_dict() for item in self.feature_models for file in item.files],
            "files_count": self.get_files_count(),
            "total_size_in_bytes": self.get_file_total_size(),
            "total_size_in_human_format": self.get_file_total_size_for_human(),
        }

    def __repr__(self):
        return f"DataSet<{self.id}>"


class UVLDataset(BaseDataset):
    __mapper_args__ = {"polymorphic_identity": "uvl"}


class MusicXMLDataset(BaseDataset):
    __mapper_args__ = {"polymorphic_identity": "musicxml"}


class DatasetMetadataChange(db.Model):
    __table_args__ = (
        db.UniqueConstraint("dataset_id", "major_version", "minor_version", name="uq_dataset_metadata_change_version"),
    )

    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("data_set.id", ondelete="CASCADE"), nullable=False)
    editor_id = db.Column(db.Integer, nullable=False)
    changed_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    major_version = db.Column(db.Integer, nullable=False)
    minor_version = db.Column(db.Integer, nullable=False)
    changes = db.Column(db.JSON, nullable=False)


class BaseDatasetItem(db.Model):
    """An item inside a dataset. ``type`` selects the concrete subclass."""

    __tablename__ = "dataset_item"
    id = db.Column(db.Integer, primary_key=True)
    data_set_id = db.Column(db.Integer, db.ForeignKey("data_set.id"), nullable=False)
    item_meta_data_id = db.Column(db.Integer, db.ForeignKey("item_meta_data.id"))
    type = db.Column(db.String(50), nullable=False, default="uvl")

    item_meta_data = db.relationship("ItemMetaData", uselist=False, backref="item", cascade="all, delete")
    files = db.relationship("Hubfile", backref="item", lazy=True, cascade="all, delete")

    # Backwards-compatible names from the UVL-only schema.
    fm_meta_data_id = synonym("item_meta_data_id")
    fm_meta_data = synonym("item_meta_data")

    __mapper_args__ = {"polymorphic_on": type, "polymorphic_identity": "base"}

    def __repr__(self):
        return f"DatasetItem<{self.id}>"


class UVLModel(BaseDatasetItem):
    __mapper_args__ = {"polymorphic_identity": "uvl"}

    def __repr__(self):
        return f"FeatureModel<{self.id}>"


class MusicXMLScore(BaseDatasetItem):
    __mapper_args__ = {"polymorphic_identity": "musicxml"}

    def __repr__(self):
        return f"MusicXMLScore<{self.id}>"


# ``DataSet`` used to be the only dataset model. Keep the name pointing at the
# UVL subclass so existing imports and tests keep working unchanged.
DataSet = UVLDataset

# Legacy alias for code that still refers to the UVL item model.
FeatureModel = UVLModel


class DSDownloadRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("data_set.id"))
    download_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    download_cookie = db.Column(db.String(36), nullable=False)  # Assuming UUID4 strings

    def __repr__(self):
        return (
            f"<Download id={self.id} "
            f"dataset_id={self.dataset_id} "
            f"date={self.download_date} "
            f"cookie={self.download_cookie}>"
        )


class DSViewRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("data_set.id"))
    view_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    view_cookie = db.Column(db.String(36), nullable=False)  # Assuming UUID4 strings

    def __repr__(self):
        return f"<View id={self.id} dataset_id={self.dataset_id} date={self.view_date} cookie={self.view_cookie}>"


class DOIMapping(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    dataset_doi_old = db.Column(db.String(120))
    dataset_doi_new = db.Column(db.String(120))


dataset_type_registry.register(
    "uvl",
    dataset_model=UVLDataset,
    item_model=UVLModel,
    item_metadata_model=ItemMetaData,
    label="UVL",
    file_extensions=(".uvl",),
)

dataset_type_registry.register(
    "musicxml",
    dataset_model=MusicXMLDataset,
    item_model=MusicXMLScore,
    item_metadata_model=ItemMetaData,
    label="MusicXML",
    file_extensions=(".musicxml",),
)
