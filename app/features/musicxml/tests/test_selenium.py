"""Browser-driven e2e upload of a MusicXML example.

Runs against the live app + seeded development database, like the other
``test_selenium.py`` files. Unlike the read-only dataset e2e tests, this one
creates a dataset; it deletes it again in ``finally``. Run with::

    rosemary test musicxml --e2e

The example file is uploaded through Dropzone exactly as a user would do it,
which exercises the generated ``musicxml_scores-0-filename`` field name.
"""

import os
import shutil
from pathlib import Path

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e

PASSWORD = "1234"
EMAIL = "user1@example.com"
TITLE = "Selenium MusicXML E2E dataset"
DESCRIPTION = "Uploaded by the MusicXML selenium end-to-end test"
EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "score1.musicxml"
LOGGED_IN = (By.CSS_SELECTOR, 'a[href="/logout"]')


def _scroll_into_view(driver, element):
    """Bring ``element`` into view without the theme's smooth animation."""
    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});",
        element,
    )


def _delete_created_dataset():
    """Remove the dataset and files created by this test from the dev DB."""
    from app import create_app, db
    from app.features.dataset.models import BaseDataset, DSDownloadRecord, DSViewRecord
    from app.features.hubfile.models import HubfileDownloadRecord, HubfileViewRecord

    app = create_app("development")
    with app.app_context():
        dataset = next(
            (item for item in BaseDataset.query.all() if item.ds_meta_data.title == TITLE),
            None,
        )
        if dataset is None:
            return

        metadata = dataset.ds_meta_data
        file_ids = [file.id for item in dataset.items for file in item.files]
        for model, column in (
            (DSDownloadRecord, "dataset_id"),
            (DSViewRecord, "dataset_id"),
            (HubfileDownloadRecord, "file_id"),
            (HubfileViewRecord, "file_id"),
        ):
            ids = [dataset.id] if column == "dataset_id" else file_ids
            if ids:
                for row in model.query.filter(getattr(model, column).in_(ids)).all():
                    db.session.delete(row)
        db.session.commit()

        user_id, dataset_id = dataset.user_id, dataset.id
        db.session.delete(dataset)
        db.session.commit()
        db.session.delete(metadata)
        db.session.commit()

        folder = os.path.join(os.getenv("WORKING_DIR", ""), "uploads", f"user_{user_id}", f"dataset_{dataset_id}")
        shutil.rmtree(folder, ignore_errors=True)


def test_upload_musicxml_example_through_the_browser():
    _delete_created_dataset()  # in case a previous run was interrupted
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/login")
        driver.find_element(By.NAME, "email").send_keys(EMAIL)
        driver.find_element(By.NAME, "password").send_keys(PASSWORD)
        driver.find_element(By.ID, "submit").click()
        WebDriverWait(driver, 15).until(EC.presence_of_element_located(LOGGED_IN))

        driver.get(f"{host}/dataset/upload")
        Select(driver.find_element(By.ID, "dataset_type")).select_by_value("musicxml")
        driver.find_element(By.NAME, "title").send_keys(TITLE)
        driver.find_element(By.CSS_SELECTOR, 'textarea[name="desc"]').send_keys(DESCRIPTION)

        # Dropzone appends its hidden file input to <body>, not to the form, so
        # target the class it gives that input rather than a child selector.
        dropzone_input = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input.dz-hidden-input"))
        )
        dropzone_input.send_keys(str(EXAMPLE))

        hidden = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, 'input[name="musicxml_scores-0-filename"]'))
        )
        assert hidden.get_attribute("value").endswith(".musicxml")

        # The theme scrolls smoothly, so a plain click can land beside a control
        # that is still moving. Pin the layout first.
        agree_checkbox = driver.find_element(By.ID, "agreeCheckbox")
        _scroll_into_view(driver, agree_checkbox)
        agree_checkbox.click()

        upload_button = driver.find_element(By.ID, "upload_button")
        WebDriverWait(driver, 15).until(lambda _: upload_button.is_enabled())
        _scroll_into_view(driver, upload_button)
        upload_button.click()

        WebDriverWait(driver, 30).until(EC.url_contains("/dataset/list"))
        assert TITLE in driver.find_element(By.TAG_NAME, "body").text
    finally:
        close_driver(driver)
        _delete_created_dataset()
