"""HTTP integration tests for explore via the Flask test client."""

import re
from datetime import datetime

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import Author, DataSet, DSMetaData, DSMetrics, PublicationType
from app.features.featuremodel.models import FeatureModel, FMMetaData

pytestmark = pytest.mark.integration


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
    description,
    author_name,
    tags,
    created_at,
    publication_type,
    affiliation="Some University",
    orcid=None,
    models="5",
    metrics_models=None,
    features="50",
    with_metrics=True,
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
        dataset_doi="10.1234/default",
        tags=tags,
        ds_metrics_id=metrics_id,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(
        Author(
            name=author_name,
            affiliation=affiliation,
            orcid=orcid,
            ds_meta_data_id=ds_meta_data.id,
        )
    )
    dataset = DataSet(user_id=_owner().id, ds_meta_data_id=ds_meta_data.id, created_at=created_at)
    db.session.add(dataset)
    db.session.flush()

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


def _seed_corpus(test_app):
    with test_app.app_context():
        _make_dataset(
            "Smart Home",
            "home automation product line",
            "Alice Doe",
            "iot,home",
            datetime(2024, 1, 1),
            PublicationType.JOURNAL_ARTICLE,
            affiliation="Home University",
            orcid="0000-0000-0000-0001",
            models="10",
            features="100",
        )
        _make_dataset(
            "Car Configurator",
            "vehicle variability",
            "Bob Roe",
            "automotive",
            datetime(2024, 2, 1),
            PublicationType.BOOK,
            affiliation="Automotive Institute",
            orcid="0000-0000-0000-0002",
            models="5",
            features="50",
        )
        _make_dataset(
            "Home Banking",
            "finance product line",
            "Carol Poe",
            "finance",
            datetime(2024, 3, 1),
            PublicationType.JOURNAL_ARTICLE,
            affiliation="Finance School",
            orcid="0000-0000-0000-0003",
            models="20",
            features="200",
        )


def test_explore_page_renders_the_search_form(test_client):
    response = test_client.get("/explore")
    assert response.status_code == 200
    assert b"<b>Explore</b>" in response.data
    assert b'name="query"' in response.data
    assert b'name="publication_type"' in response.data


def test_search_returns_only_the_matching_datasets(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"query": "alice"})
    assert response.status_code == 200
    payload = response.get_json()
    assert [dataset["title"] for dataset in payload] == ["Smart Home"]
    assert [author["name"] for author in payload[0]["authors"]] == ["Alice Doe"]
    assert payload[0]["tags"] == ["iot", "home"]


def test_search_with_an_empty_payload_returns_every_dataset_newest_first(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={})
    assert response.status_code == 200
    assert [dataset["title"] for dataset in response.get_json()] == [
        "Home Banking",
        "Car Configurator",
        "Smart Home",
    ]


def test_search_honours_sorting_and_publication_type(test_app, test_client):
    _seed_corpus(test_app)

    oldest = test_client.post("/explore", json={"query": "home", "sorting": "oldest"})
    assert [dataset["title"] for dataset in oldest.get_json()] == ["Smart Home", "Home Banking"]

    books = test_client.post("/explore", json={"query": "", "publication_type": "book"})
    assert [dataset["title"] for dataset in books.get_json()] == ["Car Configurator"]


def test_search_returns_an_empty_list_when_nothing_matches(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"query": "nothingmatchesthis"})
    assert response.status_code == 200
    assert response.get_json() == []


def test_search_without_a_json_body_behaves_like_an_unfiltered_search(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore")
    assert response.status_code == 200
    assert [dataset["title"] for dataset in response.get_json()] == [
        "Home Banking",
        "Car Configurator",
        "Smart Home",
    ]


def test_search_accepts_multiple_tags(test_app, test_client):
    _seed_corpus(test_app)

    response = test_client.post("/explore", json={"tags": ["iot", "finance"]})
    assert [dataset["title"] for dataset in response.get_json()] == ["Home Banking", "Smart Home"]

    comma_separated = test_client.post("/explore", json={"tags": "iot, finance"})
    assert [dataset["title"] for dataset in comma_separated.get_json()] == ["Home Banking", "Smart Home"]


def test_search_honours_author_affiliation_and_orcid(test_app, test_client):
    _seed_corpus(test_app)

    for author in ("Alice", "Home University", "0000-0000-0000-0001"):
        response = test_client.post("/explore", json={"author": author})
        assert [dataset["title"] for dataset in response.get_json()] == ["Smart Home"]


def test_search_honours_author_date_and_metric_filters(test_app, test_client):
    _seed_corpus(test_app)

    response = test_client.post(
        "/explore",
        json={
            "query": "home",
            "author": "Alice",
            "date_from": "2024-01-01",
            "date_to": "2024-01-31",
            "min_models": 10,
            "max_models": 10,
            "min_features": 100,
            "max_features": 100,
        },
    )
    assert [dataset["title"] for dataset in response.get_json()] == ["Smart Home"]


def test_search_counts_real_items_for_model_filters(test_app, test_client):
    with test_app.app_context():
        _make_dataset(
            "Mismatch",
            "mismatch",
            "Mismatch Author",
            "mismatch",
            datetime(2024, 1, 1),
            PublicationType.JOURNAL_ARTICLE,
            models="3",
            metrics_models="99",
        )

    too_many = test_client.post("/explore", json={"query": "mismatch", "min_models": 4})
    assert too_many.get_json() == []

    matches = test_client.post("/explore", json={"query": "mismatch", "min_models": 3})
    assert [dataset["title"] for dataset in matches.get_json()] == ["Mismatch"]


def test_invalid_advanced_filters_are_ignored(test_app, test_client):
    _seed_corpus(test_app)

    response = test_client.post(
        "/explore",
        json={"date_from": "not-a-date", "min_models": "bad", "max_features": None},
    )
    assert response.status_code == 200
    assert [dataset["title"] for dataset in response.get_json()] == [
        "Home Banking",
        "Car Configurator",
        "Smart Home",
    ]


def test_explore_page_prefills_advanced_filters_from_the_url(test_client):
    response = test_client.get(
        "/explore",
        query_string={
            "query": "mozart",
            "publication_type": "book",
            "sorting": "oldest",
            "author": "Alice",
            "tags": "iot,finance",
            "date_from": "2024-01-01",
            "date_to": "2024-12-31",
            "min_models": "2",
            "max_models": "10",
            "min_features": "20",
            "max_features": "100",
        },
    )

    assert response.status_code == 200
    html = response.data.decode()
    assert 'value="mozart"' in html
    assert 'value="Alice"' in html
    assert 'value="iot,finance"' in html
    assert 'value="2024-01-01"' in html
    assert 'value="2024-12-31"' in html
    assert 'value="2"' in html
    assert 'value="10"' in html
    assert 'value="20"' in html
    assert 'value="100"' in html
    assert re.search(r'<option value="book"[^>]*selected', html)
    assert re.search(r'value="oldest"[^>]*checked', html)


def test_explore_page_falls_back_to_defaults_for_unknown_filter_values(test_client):
    response = test_client.get("/explore", query_string={"publication_type": "not-real", "sorting": "weird"})

    assert response.status_code == 200
    html = response.data.decode()
    assert re.search(r'<option value="any"[^>]*selected', html)
    assert re.search(r'value="newest"[^>]*checked', html)
