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
from uuid import uuid4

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
    _delete_created_dataset()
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

        # Upload the MusicXML example through Dropzone.
        dropzone_input = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input.dz-hidden-input"))
        )
        dropzone_input.send_keys(str(EXAMPLE))

        hidden = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, 'input[name="musicxml_scores-0-filename"]'))
        )
        assert hidden.get_attribute("value").endswith(".musicxml")

        # The uploaded file is displayed in a dedicated card.
        card = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, "#file-list .th-file-card"))
        )

        assert card.find_element(By.CLASS_NAME, "th-file-name").text == EXAMPLE.name
        assert "MusicXML" in card.find_element(By.CLASS_NAME, "th-file-details").text
        assert card.find_element(By.CLASS_NAME, "th-file-status").text == "Uploaded"

        assert driver.find_element(By.ID, "uploaded_files_section").is_displayed()
        assert driver.find_element(By.ID, "uploaded_files_count").text.strip() == "1"
        assert len(driver.find_elements(By.CSS_SELECTOR, "#file-list .th-file-card")) == 1

        # The dataset type cannot be changed while files are uploaded.
        assert not driver.find_element(By.ID, "dataset_type").is_enabled()

        # There must be a single publication error container.
        assert len(driver.find_elements(By.ID, "upload_error")) == 1

        # The successful Dropzone preview is hidden to avoid duplication.
        preview = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "#myDropzone .th-preview-uploaded"))
        )
        assert not preview.is_displayed()

        # Optional score metadata is initially collapsed.
        metadata = driver.find_element(By.ID, "0_form")
        info_button = driver.find_element(By.ID, "0_button")

        assert not metadata.is_displayed()
        assert info_button.text.strip() == "Show info"
        assert info_button.get_attribute("aria-expanded") == "false"

        # Expand the score metadata.
        _scroll_into_view(driver, info_button)
        info_button.click()

        WebDriverWait(driver, 15).until(EC.visibility_of(metadata))

        assert info_button.text.strip() == "Hide info"
        assert info_button.get_attribute("aria-expanded") == "true"
        assert metadata.find_element(By.CLASS_NAME, "th-file-metadata-title").text == "Score metadata"

        # MusicXML metadata does not include the UVL version field.
        assert not metadata.find_elements(By.CSS_SELECTOR, 'input[name$="-uvl_version"]')

        score_title = metadata.find_element(By.NAME, "musicxml_scores-0-title")
        score_title.send_keys("Selenium test score")

        assert score_title.get_attribute("value") == "Selenium test score"

        # Add an individual score author.
        add_author = driver.find_element(By.ID, "0_form_authors_button")

        _scroll_into_view(driver, add_author)
        add_author.click()

        author = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, '[id="0_form_authors"] .author'))
        )

        author_name = author.find_element(By.CSS_SELECTOR, 'input[name$="-name"]')
        author_affiliation = author.find_element(By.CSS_SELECTOR, 'input[name$="-affiliation"]')

        author_name.send_keys("Test Author")
        author_affiliation.send_keys("Test University")

        assert author_name.get_attribute("value") == "Test Author"
        assert author_affiliation.get_attribute("value") == "Test University"

        # Remove the individual author.
        remove_author = author.find_element(By.CSS_SELECTOR, "button.btn-danger")

        _scroll_into_view(driver, remove_author)
        remove_author.click()

        WebDriverWait(driver, 15).until(EC.staleness_of(author))

        assert not driver.find_elements(By.CSS_SELECTOR, '[id="0_form_authors"] .author')

        # Collapse the metadata.
        _scroll_into_view(driver, info_button)
        info_button.click()

        WebDriverWait(driver, 15).until(EC.invisibility_of_element_located((By.ID, "0_form")))

        assert info_button.text.strip() == "Show info"
        assert info_button.get_attribute("aria-expanded") == "false"

        # Reopening the metadata preserves the entered information.
        _scroll_into_view(driver, info_button)
        info_button.click()

        WebDriverWait(driver, 15).until(EC.visibility_of(metadata))

        assert score_title.get_attribute("value") == "Selenium test score"

        _scroll_into_view(driver, info_button)
        info_button.click()

        # Accept the publication agreement.
        agree_checkbox = driver.find_element(By.ID, "agreeCheckbox")
        upload_button = driver.find_element(By.ID, "upload_button")

        assert not upload_button.is_enabled()

        _scroll_into_view(driver, agree_checkbox)
        agree_checkbox.click()

        WebDriverWait(driver, 15).until(lambda _: upload_button.is_enabled())

        # Removing consent disables publication again.
        agree_checkbox.click()
        WebDriverWait(driver, 10).until(lambda _: not upload_button.is_enabled())

        # Accept consent again before publishing.
        agree_checkbox.click()
        WebDriverWait(driver, 10).until(EC.element_to_be_clickable((By.ID, "upload_button")))

        # Publish the dataset.
        _scroll_into_view(driver, upload_button)
        upload_button.click()

        WebDriverWait(driver, 30).until(EC.url_contains("/dataset/list"))

        assert TITLE in driver.find_element(By.TAG_NAME, "body").text

    finally:
        close_driver(driver)
        _delete_created_dataset()


def test_uploaded_musicxml_score_can_be_removed():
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

        # Upload a MusicXML example.
        dropzone_input = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input.dz-hidden-input"))
        )
        dropzone_input.send_keys(str(EXAMPLE))

        card = WebDriverWait(driver, 30).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, "#file-list .th-file-card"))
        )

        assert driver.find_element(By.ID, "uploaded_files_count").text.strip() == "1"
        assert driver.find_element(By.ID, "uploaded_files_section").is_displayed()
        assert driver.find_element(By.ID, "upload_dataset").is_displayed()
        assert not driver.find_element(By.ID, "dataset_type").is_enabled()

        # Remove the uploaded score.
        remove_button = card.find_element(By.CLASS_NAME, "remove-button")
        assert remove_button.text.strip() == "Delete score"

        _scroll_into_view(driver, remove_button)
        remove_button.click()

        WebDriverWait(driver, 15).until(EC.staleness_of(card))

        # The file card and its metadata are removed.
        assert not driver.find_elements(By.CSS_SELECTOR, "#file-list .th-file-card")
        assert not driver.find_elements(By.NAME, "musicxml_scores-0-filename")

        # The uploaded files counter returns to zero.
        counter = driver.find_element(By.ID, "uploaded_files_count")
        assert counter.get_attribute("textContent").strip() == "0"

        # The uploaded files section is hidden.
        assert not driver.find_element(By.ID, "uploaded_files_section").is_displayed()

        # The Dropzone preview is removed.
        assert not driver.find_elements(By.CSS_SELECTOR, "#myDropzone .dz-preview")

        # Publishing is no longer available.
        WebDriverWait(driver, 15).until(EC.invisibility_of_element_located((By.ID, "upload_dataset")))

        # The user can still upload another file.
        assert driver.find_element(By.ID, "myDropzone").is_displayed()

        # Removing the last score unlocks the dataset type selector.
        WebDriverWait(driver, 15).until(lambda d: d.find_element(By.ID, "dataset_type").is_enabled())

        # The user can switch to UVL again.
        Select(driver.find_element(By.ID, "dataset_type")).select_by_value("uvl")
        assert driver.find_element(By.ID, "dataset_files_heading").text == "UVL models"

    finally:
        close_driver(driver)


def _open_upload_with_score(driver):
    host = get_host_for_selenium_testing()
    driver.get(f"{host}/login")
    driver.find_element(By.NAME, "email").send_keys(EMAIL)
    driver.find_element(By.NAME, "password").send_keys(PASSWORD)
    driver.find_element(By.ID, "submit").click()
    WebDriverWait(driver, 15).until(EC.presence_of_element_located(LOGGED_IN))
    driver.get(f"{host}/dataset/upload")
    Select(driver.find_element(By.ID, "dataset_type")).select_by_value("musicxml")
    WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "input.dz-hidden-input"))
    ).send_keys(str(EXAMPLE))
    card = WebDriverWait(driver, 30).until(
        EC.visibility_of_element_located((By.CSS_SELECTOR, "#file-list .th-file-card"))
    )
    checkbox = driver.find_element(By.ID, "agreeCheckbox")
    _scroll_into_view(driver, checkbox)
    checkbox.click()
    WebDriverWait(driver, 15).until(EC.element_to_be_clickable((By.ID, "upload_button")))
    return card


def _simulate_http_error(driver, path, message):
    """Intercept only the selected POST in this browser, not the live server."""
    driver.execute_script(
        """
        const [path, message] = arguments;
        window.originalTestFetch = window.fetch;
        window.fetch = function (resource, options) {
            if (new URL(resource, location.href).pathname === path &&
                options && options.method === 'POST') {
                return Promise.resolve(new Response(JSON.stringify({message: message}), {
                    status: 500, headers: {'Content-Type': 'application/json'}
                }));
            }
            return window.originalTestFetch.call(window, resource, options);
        };
        """,
        path,
        message,
    )


def _cleanup_uploaded_score(driver):
    driver.execute_script("if (window.originalTestFetch) window.fetch = window.originalTestFetch;")
    for button in driver.find_elements(By.CSS_SELECTOR, "#file-list .remove-button"):
        _scroll_into_view(driver, button)
        WebDriverWait(driver, 15).until(EC.element_to_be_clickable(button)).click()
        WebDriverWait(driver, 15).until(EC.staleness_of(button))


def test_musicxml_publication_requires_title_and_description():
    driver = initialize_driver()
    try:
        _open_upload_with_score(driver)
        button = driver.find_element(By.ID, "upload_button")
        title = driver.find_element(By.NAME, "title")
        description = driver.find_element(By.CSS_SELECTOR, 'textarea[name="desc"]')
        title.clear()
        description.clear()
        _scroll_into_view(driver, button)
        button.click()
        error = WebDriverWait(driver, 15).until(EC.visibility_of_element_located((By.ID, "upload_error")))
        assert "Title must contain at least 3 characters." in error.text
        assert "Description must contain at least 3 characters." in error.text
        assert "error" in title.get_attribute("class").split()
        assert "error" in description.get_attribute("class").split()
        assert button.is_enabled()
        assert not driver.find_element(By.ID, "loading").is_displayed()
        assert "/dataset/upload" in driver.current_url
    finally:
        try:
            _cleanup_uploaded_score(driver)
        finally:
            close_driver(driver)


def test_musicxml_publication_recovers_after_server_error():
    driver = initialize_driver()
    try:
        card = _open_upload_with_score(driver)
        driver.find_element(By.NAME, "title").send_keys(TITLE)
        driver.find_element(By.CSS_SELECTOR, 'textarea[name="desc"]').send_keys(DESCRIPTION)
        message = "Simulated publication failure"
        _simulate_http_error(driver, "/dataset/upload", message)
        button = driver.find_element(By.ID, "upload_button")
        _scroll_into_view(driver, button)
        button.click()
        error = WebDriverWait(driver, 15).until(EC.visibility_of_element_located((By.ID, "upload_error")))
        assert message in error.text
        WebDriverWait(driver, 15).until(EC.element_to_be_clickable(button))
        assert not driver.find_element(By.ID, "loading").is_displayed()
        assert card.is_displayed()
        assert driver.find_element(By.ID, "agreeCheckbox").is_selected()
        assert driver.find_element(By.NAME, "title").get_attribute("value") == TITLE
        assert "/dataset/upload" in driver.current_url
    finally:
        try:
            _cleanup_uploaded_score(driver)
        finally:
            close_driver(driver)


def test_musicxml_deletion_preserves_card_after_server_error():
    driver = initialize_driver()
    try:
        card = _open_upload_with_score(driver)
        filename = card.find_element(By.CLASS_NAME, "th-file-name").text
        info_button = card.find_element(By.CLASS_NAME, "info-button")
        _scroll_into_view(driver, info_button)
        info_button.click()
        score_title = driver.find_element(By.NAME, "musicxml_scores-0-title")
        score_title.send_keys("Preserved score metadata")
        _simulate_http_error(driver, "/dataset/file/delete", "Simulated deletion failure")
        remove_button = card.find_element(By.CLASS_NAME, "remove-button")
        _scroll_into_view(driver, remove_button)
        remove_button.click()
        alert = WebDriverWait(driver, 15).until(EC.visibility_of_element_located((By.ID, "alerts")))
        assert f"Could not delete {filename}. Please try again." in alert.text
        WebDriverWait(driver, 15).until(EC.element_to_be_clickable(remove_button))
        assert card.is_displayed()
        assert driver.find_element(By.ID, "uploaded_files_count").text.strip() == "1"
        assert score_title.get_attribute("value") == "Preserved score metadata"
        assert not driver.find_element(By.ID, "dataset_type").is_enabled()
        # Restore the real endpoint and retry deletion.
        _cleanup_uploaded_score(driver)
        assert not driver.find_elements(By.CSS_SELECTOR, "#file-list .th-file-card")
        assert driver.find_element(By.ID, "dataset_type").is_enabled()
    finally:
        try:
            _cleanup_uploaded_score(driver)
        finally:
            close_driver(driver)


def _open_empty_musicxml_upload(driver):
    host = get_host_for_selenium_testing()
    driver.get(f"{host}/login")
    driver.find_element(By.NAME, "email").send_keys(EMAIL)
    driver.find_element(By.NAME, "password").send_keys(PASSWORD)
    driver.find_element(By.ID, "submit").click()
    WebDriverWait(driver, 15).until(EC.presence_of_element_located(LOGGED_IN))
    driver.get(f"{host}/dataset/upload")
    Select(driver.find_element(By.ID, "dataset_type")).select_by_value("musicxml")


def _send_musicxml_file(driver, path):
    WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "input.dz-hidden-input"))
    ).send_keys(str(path))


def _score_cards(driver):
    return driver.find_elements(By.CSS_SELECTOR, "#file-list .th-file-card")


def _wait_for_score_count(driver, count):
    WebDriverWait(driver, 30).until(
        lambda d: len(_score_cards(d)) == count
        and d.find_element(By.ID, "uploaded_files_count").get_attribute("textContent").strip() == str(count)
    )


def test_invalid_musicxml_content_is_rejected(tmp_path):
    invalid = tmp_path / f"invalid-{uuid4().hex}.musicxml"
    invalid.write_text("<score-partwise><unclosed>", encoding="utf-8")
    driver = initialize_driver()
    try:
        _open_empty_musicxml_upload(driver)
        _send_musicxml_file(driver, invalid)
        alert = WebDriverWait(driver, 30).until(EC.visibility_of_element_located((By.ID, "alerts")))
        assert invalid.name in alert.text
        assert alert.text.strip() != invalid.name + ":"
        _wait_for_score_count(driver, 0)
        WebDriverWait(driver, 15).until(lambda d: d.find_element(By.ID, "dataset_type").is_enabled())
        assert not driver.find_element(By.ID, "upload_dataset").is_displayed()
        assert not driver.find_element(By.ID, "upload_button").is_enabled()
    finally:
        try:
            _cleanup_uploaded_score(driver)
        finally:
            close_driver(driver)


@pytest.mark.parametrize("duplicate_names", [False, True], ids=["distinct-names", "duplicate-names"])
def test_multiple_musicxml_scores_can_be_removed_selectively(tmp_path, duplicate_names):
    first = tmp_path / f"score-{uuid4().hex}.musicxml"
    second = first if duplicate_names else tmp_path / f"score-{uuid4().hex}.musicxml"
    shutil.copyfile(EXAMPLE, first)
    if not duplicate_names:
        shutil.copyfile(EXAMPLE, second)

    driver = initialize_driver()
    try:
        _open_empty_musicxml_upload(driver)
        _send_musicxml_file(driver, first)
        _wait_for_score_count(driver, 1)
        _send_musicxml_file(driver, second)
        _wait_for_score_count(driver, 2)

        first_card, second_card = _score_cards(driver)
        first_name = first_card.find_element(By.CLASS_NAME, "th-file-name").text
        second_name = second_card.find_element(By.CLASS_NAME, "th-file-name").text
        assert first_name == first.name
        if duplicate_names:
            assert second_name == f"{first.stem} (1){first.suffix}"
        else:
            assert second_name == second.name
        assert first_name != second_name
        assert first_card.find_element(By.CSS_SELECTOR, 'input[name$="-filename"]').get_attribute("value") == first_name
        assert (
            second_card.find_element(By.CSS_SELECTOR, 'input[name$="-filename"]').get_attribute("value") == second_name
        )
        assert not driver.find_element(By.ID, "dataset_type").is_enabled()

        info_button = first_card.find_element(By.CLASS_NAME, "info-button")
        _scroll_into_view(driver, info_button)
        info_button.click()
        title = first_card.find_element(By.CSS_SELECTOR, 'input[name$="-title"]')
        title.send_keys("Metadata of remaining score")
        checkbox = driver.find_element(By.ID, "agreeCheckbox")
        _scroll_into_view(driver, checkbox)
        checkbox.click()
        WebDriverWait(driver, 15).until(EC.element_to_be_clickable((By.ID, "upload_button")))

        # Delete the second card first: with duplicate names, the server must
        # delete the renamed file rather than the original upload.
        remove_button = second_card.find_element(By.CLASS_NAME, "remove-button")
        _scroll_into_view(driver, remove_button)
        remove_button.click()
        WebDriverWait(driver, 15).until(EC.staleness_of(second_card))
        _wait_for_score_count(driver, 1)
        assert first_card.is_displayed()
        assert title.get_attribute("value") == "Metadata of remaining score"
        assert first_card.find_element(By.CLASS_NAME, "th-file-name").text == first_name
        assert not driver.find_element(By.ID, "dataset_type").is_enabled()
        WebDriverWait(driver, 15).until(EC.element_to_be_clickable((By.ID, "upload_button")))

        # A real successful deletion of the first file also demonstrates that
        # deleting the second card did not remove the original server file.
        _cleanup_uploaded_score(driver)
        _wait_for_score_count(driver, 0)
        WebDriverWait(driver, 15).until(lambda d: d.find_element(By.ID, "dataset_type").is_enabled())
        assert not driver.find_element(By.ID, "upload_dataset").is_displayed()
    finally:
        try:
            _cleanup_uploaded_score(driver)
        finally:
            close_driver(driver)
