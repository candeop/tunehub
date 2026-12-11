from flask_wtf import FlaskForm
from wtforms import FieldList, FormField, HiddenField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import URL, DataRequired, InputRequired, Length, Optional, Regexp

from app.features.dataset.models import PublicationType
from app.features.dataset.registry import dataset_type_registry


class AuthorForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired()])
    affiliation = StringField("Affiliation")
    orcid = StringField("ORCID")
    gnd = StringField("GND")

    class Meta:
        csrf = False  # disable CSRF because is subform

    def get_author(self):
        return {
            "name": self.name.data,
            "affiliation": self.affiliation.data,
            "orcid": self.orcid.data,
        }


class FeatureModelForm(FlaskForm):
    uvl_filename = StringField("UVL Filename", validators=[DataRequired()])
    title = StringField("Title", validators=[Optional()])
    desc = TextAreaField("Description", validators=[Optional()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[Optional()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL()])
    tags = StringField("Tags (separated by commas)")
    version = StringField("UVL Version")
    authors = FieldList(FormField(AuthorForm))

    class Meta:
        csrf = False  # disable CSRF because is subform

    def get_authors(self):
        return [author.get_author() for author in self.authors]

    @property
    def filename(self):
        """Generic alias used by the type-agnostic upload flow."""
        return self.uvl_filename

    def get_fmmetadata(self):
        return {
            "uvl_filename": self.uvl_filename.data,
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": self.publication_type.data,
            "publication_doi": self.publication_doi.data,
            "tags": self.tags.data,
            "uvl_version": self.version.data,
        }

    get_item_metadata = get_fmmetadata


class MusicXMLScoreForm(FlaskForm):
    """Item form for MusicXML scores.

    Extracted metadata (title, description, composers) is filled in by the
    service when these fields are left empty, so everything here is optional
    except the uploaded filename.
    """

    filename = StringField("MusicXML Filename", validators=[DataRequired()])
    title = StringField("Title", validators=[Optional()])
    desc = TextAreaField("Description", validators=[Optional()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[Optional()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL()])
    tags = StringField("Tags (separated by commas)")
    authors = FieldList(FormField(AuthorForm))

    class Meta:
        csrf = False  # disable CSRF because is subform

    def get_authors(self):
        return [author.get_author() for author in self.authors]

    def get_item_metadata(self):
        return {
            "filename": self.filename.data,
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": self.publication_type.data,
            "publication_doi": self.publication_doi.data,
            "tags": self.tags.data,
        }


class DataSetForm(FlaskForm):
    title = StringField("Title", validators=[DataRequired()])
    desc = TextAreaField("Description", validators=[DataRequired()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[DataRequired()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL()])
    dataset_doi = StringField("Dataset DOI", validators=[Optional(), URL()])
    tags = StringField("Tags (separated by commas)")
    authors = FieldList(FormField(AuthorForm))
    dataset_type = SelectField(
        "Dataset type",
        choices=[(entry.name, entry.label) for entry in dataset_type_registry.all()],
        default="uvl",
        validators=[DataRequired()],
    )
    feature_models = FieldList(FormField(FeatureModelForm), min_entries=0)
    musicxml_scores = FieldList(FormField(MusicXMLScoreForm), min_entries=0)

    submit = SubmitField("Submit")

    def get_dsmetadata(self):

        publication_type_converted = self.convert_publication_type(self.publication_type.data)

        return {
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": publication_type_converted,
            "publication_doi": self.publication_doi.data,
            "dataset_doi": self.dataset_doi.data,
            "tags": self.tags.data,
        }

    def convert_publication_type(self, value):
        for pt in PublicationType:
            if pt.value == value:
                return pt.name
        return "NONE"

    def get_authors(self):
        return [author.get_author() for author in self.authors]

    def get_feature_models(self):
        return [fm.get_feature_model() for fm in self.feature_models]

    def get_dataset_type(self) -> str:
        """Selected dataset type, defaulting to UVL for legacy clients."""
        field = getattr(self, "dataset_type", None)
        return field.data if field and field.data else "uvl"

    def validate(self, extra_validators=None) -> bool:
        """Validate only the item list that matches the selected dataset type.

        The two FieldLists are rendered by different parts of the upload UI,
        so errors on the inactive list must not reject the submission. At
        least one item of the active type is still required.
        """
        super().validate(extra_validators)
        musicxml = self.get_dataset_type() == "musicxml"
        selected = self.musicxml_scores if musicxml else self.feature_models
        inactive = self.feature_models if musicxml else self.musicxml_scores

        # WTForms rebuilds ``form.errors`` from each field on access, so the
        # inactive field's own error list has to be cleared.
        inactive.errors = []
        if not selected.entries:
            selected.errors.append("At least one item is required")
        return not self.errors

    def get_item_forms(self, dataset_type: str | None = None):
        """Item subforms for *dataset_type*.

        UVL keeps using ``feature_models``; MusicXML scores live in
        ``musicxml_scores`` once that form is registered.
        """
        dataset_type = dataset_type or self.get_dataset_type()
        if dataset_type == "musicxml":
            return list(getattr(self, "musicxml_scores", []))
        return list(self.feature_models)


def strip_text(value):
    return value.strip() if value is not None else None


class MetadataAuthorForm(AuthorForm):
    name = StringField("Name", validators=[DataRequired(), Length(max=120)], filters=[strip_text])
    affiliation = StringField("Affiliation", validators=[Length(max=120)], filters=[strip_text])
    orcid = StringField("ORCID", validators=[Length(max=120)], filters=[strip_text])


class DataSetMetadataForm(FlaskForm):
    version = HiddenField(validators=[InputRequired(), Length(max=24)])
    title = StringField("Title", validators=[DataRequired(), Length(max=120)], filters=[strip_text])
    description = TextAreaField("Description", validators=[DataRequired()], filters=[strip_text])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[DataRequired()],
    )
    publication_doi = StringField(
        "Publication DOI",
        validators=[
            Optional(),
            Length(max=120),
            URL(),
            Regexp(r"(?i)^https?://", message="Enter an HTTP or HTTPS URL."),
        ],
        filters=[strip_text],
    )
    tags = StringField("Tags (separated by commas)", validators=[Length(max=120)], filters=[strip_text])
    authors = FieldList(FormField(MetadataAuthorForm))
    submit = SubmitField("Save changes")

    def get_metadata(self):
        return {
            "title": self.title.data,
            "description": self.description.data.replace("\r\n", "\n"),
            "publication_type": self.publication_type.data,
            "publication_doi": self.publication_doi.data or None,
            "tags": self.tags.data or None,
            "authors": [
                {
                    "name": author["name"].data,
                    "affiliation": author.affiliation.data or None,
                    "orcid": author.orcid.data or None,
                }
                for author in self.authors
            ],
        }


dataset_type_registry.configure("uvl", form_class=FeatureModelForm)
