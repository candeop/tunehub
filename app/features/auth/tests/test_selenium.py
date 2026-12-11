"""Browser-driven end-to-end tests for auth.

Runs against the live app and the selenium grid started by
``docker compose -f docker/docker-compose.dev.yml up``, so it uses the
seeded development database rather than the test database. Run with::

    rosemary test auth --e2e
"""

from contextlib import ExitStack
from time import time
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e

PASSWORD = "initial-test-password"
NEW_PASSWORD = "updated-test-password"
LOGOUT_LINK = (By.CSS_SELECTOR, 'a[href="/logout"]')
SESSIONS_TABLE = (By.CSS_SELECTOR, "#active-sessions [data-session-table]")
CURRENT_SESSION = (By.CSS_SELECTOR, ".session-current-badge")
SESSION_ROWS = (By.CSS_SELECTOR, "#active-sessions tbody tr")


def test_login_with_seeded_user_reaches_the_dashboard():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/login")

        driver.find_element(By.NAME, "email").send_keys("user1@example.com")
        driver.find_element(By.NAME, "password").send_keys("1234")
        driver.find_element(By.ID, "submit").click()

        # The logout control is an icon link, so match on its href rather than
        # on link text.
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, 'a[href="/logout"]')))
        assert driver.current_url.rstrip("/") == host.rstrip("/")
    finally:
        close_driver(driver)


def test_login_with_wrong_password_keeps_the_user_on_the_form():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/login")

        driver.find_element(By.NAME, "email").send_keys("user1@example.com")
        driver.find_element(By.NAME, "password").send_keys("definitely-not-the-password")
        driver.find_element(By.ID, "submit").click()

        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.NAME, "password")))
        assert "/login" in driver.current_url
        assert not driver.find_elements(By.CSS_SELECTOR, 'a[href="/logout"]')
    finally:
        close_driver(driver)


@pytest.fixture
def browsers():
    with ExitStack() as stack:
        drivers = []
        for _ in range(2):
            driver = initialize_driver()
            stack.callback(close_driver, driver)
            driver.implicitly_wait(0)
            drivers.append(driver)
        yield drivers


def _fill_fields(driver, **fields):
    wait = WebDriverWait(driver, 15)
    for name, value in fields.items():
        field = wait.until(
            EC.visibility_of_element_located((By.NAME, name)),
            message=f"Field {name!r} is missing from {driver.current_url}",
        )
        field.send_keys(value)


def _click(driver, element):
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", element)
    element.click()


def _submit(driver):
    _click(driver, driver.find_element(By.ID, "submit"))


def _assert_signed_in(driver):
    WebDriverWait(driver, 15).until(EC.presence_of_element_located(LOGOUT_LINK))


def _assert_profile_access(driver, host, *, allowed):
    driver.get(f"{host}/profile/summary")
    if allowed:
        assert urlsplit(driver.current_url).path == "/profile/summary"
        _assert_signed_in(driver)
    else:
        assert urlsplit(driver.current_url).path == "/login"
        assert driver.find_element(By.NAME, "password").is_displayed()


def _sign_up(driver, host):
    email = f"session-e2e-{uuid4().hex}@example.com"
    driver.get(f"{host}/signup/")
    _fill_fields(driver, name="Session", surname="Test", email=email, password=PASSWORD)
    _submit(driver)
    _assert_signed_in(driver)
    return email


def _submit_login(driver, host, email, password, *, remember=False):
    driver.get(f"{host}/login")
    _fill_fields(driver, email=email, password=password)
    if remember:
        _click(driver, driver.find_element(By.NAME, "remember_me"))
    _submit(driver)


def _session_rows(driver, count):
    wait = WebDriverWait(driver, 15)
    wait.until(EC.visibility_of_element_located(SESSIONS_TABLE))
    return wait.until(lambda browser: _find_session_rows(browser, count))


def _find_session_rows(driver, count):
    rows = driver.find_elements(*SESSION_ROWS)
    return rows if len(rows) == count else False


def test_remembered_session_can_be_restored_and_revoked_from_the_sessions_page(browsers):
    current, remembered = browsers
    host = get_host_for_selenium_testing()
    email = _sign_up(current, host)

    _submit_login(remembered, host, email, PASSWORD, remember=True)
    _assert_signed_in(remembered)
    remember_cookie = remembered.get_cookie("remember_token")
    assert remember_cookie is not None
    assert remember_cookie["expiry"] > time()

    # Simulate closing the browser while keeping its persistent cookie.
    assert remembered.get_cookie("session") is not None
    remembered.delete_cookie("session")
    _assert_profile_access(remembered, host, allowed=True)

    current.get(f"{host}/profile/sessions/manage")
    rows = _session_rows(current, 2)
    assert len(current.find_elements(*CURRENT_SESSION)) == 1
    current_row = next(row for row in rows if row.find_elements(*CURRENT_SESSION))
    assert not current_row.find_elements(By.TAG_NAME, "button")
    (revoke_button,) = current.find_elements(By.CSS_SELECTOR, "#active-sessions tbody button")
    assert revoke_button.text == "Revoke"
    _click(current, revoke_button)

    (remaining_row,) = _session_rows(current, 1)
    assert remaining_row.find_element(*CURRENT_SESSION).text == "Current session"

    assert remembered.get_cookie("remember_token") is not None
    remembered.delete_cookie("session")
    _assert_profile_access(remembered, host, allowed=False)
    _assert_profile_access(current, host, allowed=True)

    current.get(f"{host}/logout")
    assert current.get_cookie("remember_token") is None
    _assert_profile_access(current, host, allowed=False)


def test_password_change_keeps_current_browser_and_signs_out_the_other_browser(browsers):
    current, other = browsers
    host = get_host_for_selenium_testing()
    email = _sign_up(current, host)
    _submit_login(other, host, email, PASSWORD)
    _assert_signed_in(other)
    _assert_profile_access(other, host, allowed=True)

    current.get(f"{host}/profile/change-password")
    _fill_fields(current, current_password=PASSWORD, new_password=NEW_PASSWORD, confirm_password=NEW_PASSWORD)
    _submit(current)

    WebDriverWait(current, 15).until(
        EC.text_to_be_present_in_element((By.CSS_SELECTOR, '[role="alert"]'), "Password changed successfully")
    )
    _assert_profile_access(current, host, allowed=True)
    _assert_profile_access(other, host, allowed=False)

    _submit_login(other, host, email, PASSWORD)
    assert urlsplit(other.current_url).path == "/login"
    assert "Incorrect email or password." in other.find_element(By.TAG_NAME, "body").text

    _submit_login(other, host, email, NEW_PASSWORD)
    _assert_signed_in(other)
    _assert_profile_access(other, host, allowed=True)
