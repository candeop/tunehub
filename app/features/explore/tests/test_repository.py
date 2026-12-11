"""Repository-level tests for explore — the dataset search query against the DB."""

from datetime import datetime

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import Author, DataSet, DSMetaData, DSMetrics, PublicationType
from app.features.explore.repositories import ExploreRepository
from app.features.featuremodel.models import FeatureModel, FMMetaData

pytestmark = pytest.mark.repository


def _owner():
    user = User.query.filter_by(email="owner@example.com").first()
    if user is None:
        user = User(email="owner@example.com")
        user.set_password("ownerpass")
        db.session.add(user)
        db.session.flush()
    return user


def _make_dataset(
    title,
    description="a description",
    author_name="Anonymous Author",
    author_affiliation="Some University",
    author_orcid=None,
    tags="",
    created_at=None,
    publication_type=PublicationType.JOURNAL_ARTICLE,
    dataset_doi="10.1234/default",
    with_feature_model=True,
    with_metrics=True,
    models="5",
    metrics_models=None,
    features="50",
):
    metrics_id = None
    if with_metrics:
        stored_models = models if metrics_models is None else metrics_models
        metrics = DSMetrics(number_of_models=str(stored_models), number_of_features=str(features))
        db.session.add(metrics)
        db.session.flush()
        metrics_id = metrics.id

    ds_meta_data = DSMetaData(
        title=title,
        description=description,
        publication_type=publication_type,
        dataset_doi=dataset_doi,
        tags=tags,
        ds_metrics_id=metrics_id,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(
        Author(
            name=author_name,
            affiliation=author_affiliation,
            orcid=author_orcid,
            ds_meta_data_id=ds_meta_data.id,
        )
    )
    dataset = DataSet(
        user_id=_owner().id,
        ds_meta_data_id=ds_meta_data.id,
        created_at=created_at or datetime(2024, 1, 1),
    )
    db.session.add(dataset)
    db.session.flush()
    if with_feature_model:
        slug = title.lower().replace(" ", "_")
        for index in range(int(models)):
            fm_meta_data = FMMetaData(
                uvl_filename=f"{slug}_{index + 1}.uvl",
                title=title,
                description=description,
                publication_type=publication_type,
                tags=tags,
            )
            db.session.add(fm_meta_data)
            db.session.flush()
            db.session.add(FeatureModel(data_set_id=dataset.id, fm_meta_data_id=fm_meta_data.id))
    db.session.commit()
    return dataset


def _seed_corpus():
    """Three searchable datasets plus two the query is expected to drop."""
    _make_dataset(
        title="Smart Home",
        description="home automation product line",
        author_name="Alice Doe",
        author_affiliation="Home University",
        author_orcid="0000-0000-0000-0001",
        tags="iot,home",
        created_at=datetime(2024, 1, 1),
        publication_type=PublicationType.JOURNAL_ARTICLE,
        models="10",
        features="100",
    )
    _make_dataset(
        title="Car Configurator",
        description="vehicle variability",
        author_name="Bob Roe",
        author_affiliation="Automotive Institute",
        author_orcid="0000-0000-0000-0002",
        tags="automotive",
        created_at=datetime(2024, 2, 1),
        publication_type=PublicationType.BOOK,
        models="5",
        features="50",
    )
    _make_dataset(
        title="Home Banking",
        description="finance product line",
        author_name="Carol Poe",
        author_affiliation="Finance School",
        author_orcid="0000-0000-0000-0003",
        tags="finance",
        created_at=datetime(2024, 3, 1),
        publication_type=PublicationType.JOURNAL_ARTICLE,
        models="20",
        features="200",
    )
    # Never returned: the query requires a non-null dataset_doi.
    _make_dataset(title="Draft Home", dataset_doi=None, created_at=datetime(2024, 4, 1))
    # Never returned: the query inner-joins feature models.
    _make_dataset(title="Modelless Home", with_feature_model=False, created_at=datetime(2024, 5, 1))


def _titles(datasets):
    return [dataset.ds_meta_data.title for dataset in datasets]


def test_blank_query_returns_every_eligible_dataset_newest_first(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        results = ExploreRepository().filter("")
        assert _titles(results) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_whitespace_only_query_behaves_like_a_blank_query(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreRepository().filter("   ")) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_query_narrows_results_to_matching_datasets(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("banking")) == ["Home Banking"]
        assert _titles(repository.filter("home")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("nothingmatchesthis")) == []


def test_query_matches_author_name_case_insensitively(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("alice")) == ["Smart Home"]
        assert _titles(repository.filter("ALICE")) == ["Smart Home"]


def test_query_matches_tags(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreRepository().filter("automotive")) == ["Car Configurator"]


def test_query_is_normalized_for_accents_and_punctuation(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("hóme")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("¿home?!")) == ["Home Banking", "Smart Home"]


def test_multiple_words_are_combined_with_or(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        results = ExploreRepository().filter("banking automotive")
        assert _titles(results) == ["Home Banking", "Car Configurator"]


def test_oldest_sorting_reverses_the_result_order(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("home", sorting="oldest")) == ["Smart Home", "Home Banking"]
        assert _titles(repository.filter("home", sorting="newest")) == ["Home Banking", "Smart Home"]


def test_datasets_without_a_doi_or_a_feature_model_are_never_returned(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("draft")) == []
        assert _titles(repository.filter("modelless")) == []


def test_publication_type_narrows_the_results(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", publication_type="book")) == ["Car Configurator"]
        assert _titles(repository.filter("", publication_type="article")) == ["Home Banking", "Smart Home"]


def test_unknown_publication_type_is_ignored(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", publication_type="any")) == _titles(
            repository.filter("", publication_type="not-a-publication-type")
        )


def test_tags_narrow_the_results(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", tags=["iot"])) == ["Smart Home"]
        assert _titles(repository.filter("", tags=["automotive", "finance"])) == ["Home Banking", "Car Configurator"]
        assert _titles(repository.filter("", tags=["nonexistent"])) == []


def test_tags_combine_with_the_query(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        # "home" alone matches two datasets; the tag narrows them to one.
        assert _titles(repository.filter("home")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("home", tags=["iot"])) == ["Smart Home"]


def test_author_filter_matches_name_affiliation_and_orcid(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", author="Alice")) == ["Smart Home"]
        assert _titles(repository.filter("", author="Home University")) == ["Smart Home"]
        assert _titles(repository.filter("", author="0000-0000-0000-0001")) == ["Smart Home"]
        assert _titles(repository.filter("", author="alice doe")) == ["Smart Home"]
        assert _titles(repository.filter("", author="Nobody")) == []


def test_author_filter_combines_with_the_query(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        # "home" matches two datasets; the author narrows them to one.
        assert _titles(repository.filter("home", author="Alice")) == ["Smart Home"]


def test_date_range_is_inclusive_at_both_ends(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        _make_dataset(title="Late March", created_at=datetime(2024, 3, 31, 23, 59, 59))
        repository = ExploreRepository()
        assert _titles(repository.filter("", date_from="2024-02-01", date_to="2024-03-01")) == [
            "Home Banking",
            "Car Configurator",
        ]
        assert _titles(repository.filter("", date_from="2024-03-31", date_to="2024-03-31")) == ["Late March"]


def test_each_date_boundary_works_on_its_own(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", date_from="2024-02-15")) == ["Home Banking"]
        assert _titles(repository.filter("", date_to="2024-02-15")) == ["Car Configurator", "Smart Home"]
        assert _titles(repository.filter("", date_from="2024-02-15", date_to="2024-02-20")) == []


def test_invalid_date_filters_are_ignored(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", date_from="not-a-date", date_to="31/01/2024")) == [
            "Home Banking",
            "Car Configurator",
            "Smart Home",
        ]


def test_tags_accept_comma_separated_strings(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", tags="iot")) == ["Smart Home"]
        assert _titles(repository.filter("", tags="iot, finance")) == ["Home Banking", "Smart Home"]


def test_metrics_filter_by_minimum_and_maximum(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", min_models=10)) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("", max_models=5)) == ["Car Configurator"]
        assert _titles(repository.filter("", min_models=6, max_models=15)) == ["Smart Home"]
        assert _titles(repository.filter("", min_features=100)) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("", max_features=50)) == ["Car Configurator"]


def test_model_filters_compare_item_counts_numerically(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        # The corpus has 10, 5 and 20 items; a numeric comparison keeps the
        # datasets with 10 and 20 items.
        assert _titles(repository.filter("", min_models=6)) == ["Home Banking", "Smart Home"]


def test_model_filters_use_the_dataset_items_not_the_stored_metrics(test_app, clean_database):
    with test_app.app_context():
        _make_dataset(title="Mismatch Low", description="mismatch", models="3", metrics_models="99")
        _make_dataset(title="Mismatch High", description="mismatch", models="10", metrics_models="1")
        repository = ExploreRepository()
        assert _titles(repository.filter("mismatch", min_models=4)) == ["Mismatch High"]
        assert _titles(repository.filter("mismatch", max_models=3)) == ["Mismatch Low"]


def test_model_filters_work_without_metrics_but_feature_filters_need_them(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        _make_dataset(title="No Metrics", models="2", with_metrics=False)
        repository = ExploreRepository()
        assert "No Metrics" in _titles(repository.filter(""))
        assert "No Metrics" in _titles(repository.filter("", min_models=2))
        assert "No Metrics" not in _titles(repository.filter("", min_features=0))


def test_invalid_metric_filters_are_ignored(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", min_models="not-a-number", max_features="bad")) == [
            "Home Banking",
            "Car Configurator",
            "Smart Home",
        ]


def test_all_filter_categories_combine_with_and(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(
            repository.filter(
                query="home",
                tags=["home"],
                author="Alice",
                date_from="2024-01-01",
                date_to="2024-01-31",
                min_models=10,
                max_models=10,
                min_features=100,
                max_features=100,
            )
        ) == ["Smart Home"]
