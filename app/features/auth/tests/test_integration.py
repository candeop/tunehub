"""HTTP integration tests for auth via the Flask test client."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from flask_login.utils import encode_cookie

from app import db
from app.features.auth.models import User, UserSession
from app.features.auth.services import AuthenticationService

pytestmark = pytest.mark.integration


def test_login_page_renders(test_client):
    response = test_client.get("/login")
    assert response.status_code == 200


def test_signup_page_renders(test_client):
    response = test_client.get("/signup/")
    assert response.status_code == 200


def test_signup_then_login_round_trip(test_client):
    signup = test_client.post(
        "/signup/",
        data={
            "email": "carol@example.com",
            "password": "carolpass",
            "name": "Carol",
            "surname": "Smith",
        },
        follow_redirects=False,
    )
    assert signup.status_code in (302, 303)

    # Logout to clear the session, then log back in with the new credentials.
    test_client.get("/logout", follow_redirects=False)
    login = test_client.post(
        "/login",
        data={"email": "carol@example.com", "password": "carolpass"},
        follow_redirects=False,
    )
    assert login.status_code in (302, 303)


def test_login_with_invalid_credentials_keeps_form(test_client):
    response = test_client.post(
        "/login",
        data={"email": "nobody@example.com", "password": "wrong"},
        follow_redirects=False,
    )
    assert response.status_code == 200


def _signup(client, email):
    return client.post(
        "/signup/",
        data={
            "email": email,
            "password": "testpass",
            "name": "Test",
            "surname": "User",
        },
        follow_redirects=False,
    )


def test_signup_creates_session(test_app, test_client):
    response = _signup(test_client, "signup-session@example.com")

    assert response.status_code in (302, 303)

    with test_client.session_transaction() as browser_session:
        token = browser_session["_user_id"]

    assert token.startswith("s:")

    with test_app.app_context():
        service = AuthenticationService()
        user_session = service.get_valid_session(token)

        assert user_session is not None
        assert user_session.user.email == "signup-session@example.com"

    response = test_client.get("/profile/summary")

    assert response.status_code == 200


def test_logout_only_revokes_current_session(test_app, test_client):
    email = "independent-sessions@example.com"

    first_client = test_app.test_client()
    second_client = test_app.test_client()

    with test_app.app_context():
        signup = _signup(first_client, email)
        assert signup.status_code in (302, 303)

    with test_app.app_context():
        login = second_client.post(
            "/login",
            data={
                "email": email,
                "password": "testpass",
            },
            follow_redirects=False,
        )

        assert login.status_code in (302, 303)

    with first_client.session_transaction() as browser_session:
        assert "_user_id" in browser_session
        token1 = browser_session["_user_id"]

    with second_client.session_transaction() as browser_session:
        assert "_user_id" in browser_session, login.headers.get("Location")
        token2 = browser_session["_user_id"]

    assert token1 != token2

    with test_app.app_context():
        assert first_client.get("/profile/summary").status_code == 200

    with test_app.app_context():
        assert second_client.get("/profile/summary").status_code == 200

    with test_app.app_context():
        first_client.get("/logout")

    with test_app.app_context():
        service = AuthenticationService()

        assert service.get_valid_session(token1) is None
        assert service.get_valid_session(token2) is not None

    with test_app.app_context():
        response = first_client.get(
            "/profile/summary",
            follow_redirects=False,
        )

        assert response.status_code in (302, 303)
        assert "/login" in response.headers["Location"]

    with test_app.app_context():
        assert second_client.get("/profile/summary").status_code == 200


@pytest.mark.parametrize("reason", ["revoked", "expired"])
def test_invalid_session_cannot_access_profile(test_app, test_client, reason):
    response = _signup(test_client, "invalid-session@example.com")

    assert response.status_code in (302, 303)
    assert test_client.get("/profile/summary").status_code == 200

    with test_client.session_transaction() as browser_session:
        token = browser_session["_user_id"]

    with test_app.app_context():
        service = AuthenticationService()
        user_session = service.get_valid_session(token)

        assert user_session is not None

        if reason == "revoked":
            service.revoke_session(user_session)
        else:
            user_session.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)

            db.session.commit()

    response = test_client.get(
        "/profile/summary",
        follow_redirects=False,
    )

    assert response.status_code in (302, 303)
    assert "/login" in response.headers["Location"]


def test_invalid_login_does_not_create_session(test_app, test_client):
    with test_app.app_context():
        initial_count = UserSession.query.count()

    response = test_client.post(
        "/login",
        data={
            "email": "nonexistent@example.com",
            "password": "wrongpassword",
        },
        follow_redirects=False,
    )

    assert response.status_code == 200

    with test_app.app_context():
        assert UserSession.query.count() == initial_count

    with test_client.session_transaction() as browser_session:
        assert "_user_id" not in browser_session


def test_remember_cookie_cannot_restore_revoked_session(test_app):
    client = test_app.test_client()

    with test_app.app_context():
        response = _signup(client, "remember-session@example.com")
        assert response.status_code in (302, 303)

    with client.session_transaction() as browser_session:
        token = browser_session["_user_id"]

    session_cookie = test_app.config["SESSION_COOKIE_NAME"]
    remember_cookie = test_app.config.get("REMEMBER_COOKIE_NAME", "remember_token")

    assert client.get_cookie(remember_cookie) is not None

    client.delete_cookie(session_cookie)

    with test_app.app_context():
        assert client.get("/profile/summary").status_code == 200

    with client.session_transaction() as browser_session:
        assert browser_session["_user_id"] == token

    with test_app.app_context():
        service = AuthenticationService()
        user_session = service.get_valid_session(token)
        assert user_session is not None

        service.revoke_session(user_session)

    client.delete_cookie(session_cookie)
    assert client.get_cookie(remember_cookie) is not None

    with test_app.app_context():
        response = client.get(
            "/profile/summary",
            follow_redirects=False,
        )

        assert response.status_code in (302, 303)
        assert "/login" in response.headers["Location"]


def test_legacy_remember_cookie_is_rejected(test_app):
    client = test_app.test_client()

    email = "legacy-cookie@example.com"

    with test_app.app_context():
        response = _signup(client, email)
        assert response.status_code in (302, 303)

        user = User.query.filter_by(email=email).first()

        assert user is not None

        legacy_cookie = encode_cookie(str(user.id))

    legacy_client = test_app.test_client()

    remember_cookie = test_app.config.get("REMEMBER_COOKIE_NAME", "remember_token")

    legacy_client.set_cookie(remember_cookie, legacy_cookie)

    with test_app.app_context():
        response = legacy_client.get(
            "/profile/summary",
            follow_redirects=False,
        )

        assert response.status_code in (302, 303)
        assert "/login" in response.headers["Location"]


def test_login_without_remember_clears_old_cookie(test_app):
    client = test_app.test_client()

    email = "clear-remember@example.com"

    with test_app.app_context():
        response = _signup(client, email)
        assert response.status_code in (302, 303)

    remember_cookie = test_app.config.get("REMEMBER_COOKIE_NAME", "remember_token")

    assert client.get_cookie(remember_cookie) is not None

    with client.session_transaction() as browser_session:
        token = browser_session["_user_id"]

    with test_app.app_context():
        service = AuthenticationService()
        user_session = service.get_valid_session(token)
        service.revoke_session(user_session)

    client.delete_cookie(test_app.config["SESSION_COOKIE_NAME"])

    assert client.get_cookie(remember_cookie) is not None

    with test_app.app_context():
        response = client.post(
            "/login",
            data={
                "email": email,
                "password": "testpass",
            },
            follow_redirects=False,
        )

        assert response.status_code in (302, 303)

    assert client.get_cookie(remember_cookie) is None

    with client.session_transaction() as browser_session:
        assert "_user_id" in browser_session
        assert browser_session["_user_id"] != token

    with test_app.app_context():
        assert client.get("/profile/summary").status_code == 200


@pytest.mark.parametrize("remember", [True, False])
def test_login_remember_me_option(test_app, remember):
    client = test_app.test_client()

    email = f"remember-option-{remember}@example.com"

    with test_app.app_context():
        response = _signup(client, email)
        assert response.status_code in (302, 303)

    with test_app.app_context():
        client.get("/logout")

    data = {
        "email": email,
        "password": "testpass",
    }

    if remember:
        data["remember_me"] = "y"

    with test_app.app_context():
        response = client.post(
            "/login",
            data=data,
            follow_redirects=False,
        )

        assert response.status_code in (302, 303)

    remember_cookie = test_app.config.get("REMEMBER_COOKIE_NAME", "remember_token")

    assert (client.get_cookie(remember_cookie) is not None) == remember

    with client.session_transaction() as browser_session:
        assert "_user_id" in browser_session

    with test_app.app_context():
        assert client.get("/profile/summary").status_code == 200


@pytest.mark.parametrize("remember", [True, False])
def test_session_lifetime(test_app, remember):
    client = test_app.test_client()

    email = f"session-lifetime-{remember}@example.com"

    with test_app.app_context():
        response = _signup(client, email)
        assert response.status_code in (302, 303)

    with test_app.app_context():
        client.get("/logout")

    data = {
        "email": email,
        "password": "testpass",
    }

    if remember:
        data["remember_me"] = "y"

    with test_app.app_context():
        response = client.post(
            "/login",
            data=data,
            follow_redirects=False,
        )

        assert response.status_code in (302, 303)

    with client.session_transaction() as browser_session:
        token = browser_session["_user_id"]

    with test_app.app_context():
        service = AuthenticationService()
        user_session = service.get_valid_session(token)

        assert user_session is not None

        if remember:
            expected_lifetime = test_app.config.get(
                "REMEMBER_COOKIE_DURATION",
                timedelta(days=365),
            )

            if isinstance(expected_lifetime, int):
                expected_lifetime = timedelta(seconds=expected_lifetime)
        else:
            expected_lifetime = test_app.permanent_session_lifetime

        actual_lifetime = user_session.expires_at - user_session.created_at

        assert actual_lifetime == expected_lifetime


def test_remember_cookie_cannot_restore_expired_session(test_app):
    client = test_app.test_client()

    with test_app.app_context():
        response = _signup(client, "expired-remember@example.com")
        assert response.status_code in (302, 303)

    with client.session_transaction() as browser_session:
        token = browser_session["_user_id"]

    remember_cookie = test_app.config.get("REMEMBER_COOKIE_NAME", "remember_token")

    assert client.get_cookie(remember_cookie) is not None

    with test_app.app_context():
        service = AuthenticationService()
        user_session = service.get_valid_session(token)

        assert user_session is not None

        user_session.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)

        db.session.commit()

    client.delete_cookie(test_app.config["SESSION_COOKIE_NAME"])

    assert client.get_cookie(remember_cookie) is not None

    with test_app.app_context():
        response = client.get(
            "/profile/summary",
            follow_redirects=False,
        )

        assert response.status_code in (302, 303)
        assert "/login" in response.headers["Location"]


def _session_request(test_app, client, method, path, **kwargs):
    with test_app.app_context():
        return client.open(path, method=method, **kwargs)


def _get_sessions(test_app, client):
    response = _session_request(test_app, client, "GET", "/profile/sessions")

    assert response.status_code == 200

    return response.get_json()


def _get_current_session_id(test_app, client):
    data = _get_sessions(test_app, client)

    current_sessions = [item for item in data["sessions"] if item["is_current"]]

    assert len(current_sessions) == 1

    return current_sessions[0]["id"]


@pytest.fixture
def session_clients(test_app):
    first_client = test_app.test_client()
    second_client = test_app.test_client()
    foreign_client = test_app.test_client()

    email = f"sessions-{uuid4().hex}@example.com"
    foreign_email = f"foreign-{uuid4().hex}@example.com"

    with test_app.app_context():
        response = _signup(first_client, email)
        assert response.status_code in (302, 303)

    with test_app.app_context():
        response = second_client.post(
            "/login",
            data={
                "email": email,
                "password": "testpass",
                "remember_me": "y",
            },
            follow_redirects=False,
        )

        assert response.status_code in (302, 303)

    with test_app.app_context():
        response = _signup(foreign_client, foreign_email)
        assert response.status_code in (302, 303)

    return first_client, second_client, foreign_client


def test_remember_me_restores_the_same_active_session(test_app, session_clients):
    _, remembered_client, _ = session_clients
    session_id = _get_current_session_id(test_app, remembered_client)
    remember_cookie = test_app.config.get("REMEMBER_COOKIE_NAME", "remember_token")
    session_cookie = test_app.config["SESSION_COOKIE_NAME"]

    assert remembered_client.get_cookie(remember_cookie) is not None
    remembered_client.delete_cookie(session_cookie)

    assert _session_request(test_app, remembered_client, "GET", "/profile/summary").status_code == 200
    assert remembered_client.get_cookie(session_cookie) is not None
    assert _get_current_session_id(test_app, remembered_client) == session_id


def test_list_active_sessions(test_app, session_clients):
    first_client, second_client, foreign_client = session_clients

    first_id = _get_current_session_id(test_app, first_client)
    second_id = _get_current_session_id(test_app, second_client)
    foreign_id = _get_current_session_id(test_app, foreign_client)

    assert first_id != second_id
    assert foreign_id not in (first_id, second_id)

    data = _get_sessions(test_app, first_client)

    sessions_by_id = {item["id"]: item for item in data["sessions"]}

    assert set(sessions_by_id) == {first_id, second_id}

    assert sessions_by_id[first_id]["is_current"] is True
    assert sessions_by_id[second_id]["is_current"] is False

    assert data["csrf_token"]

    for item in data["sessions"]:
        assert "token" not in item
        assert "token_hash" not in item

    response = _session_request(test_app, first_client, "GET", "/profile/sessions")

    assert response.headers["Cache-Control"] == "no-store"


def test_revoke_session_endpoint(test_app, session_clients):
    first_client, second_client, foreign_client = session_clients

    second_id = _get_current_session_id(test_app, second_client)
    data = _get_sessions(test_app, first_client)

    response = _session_request(
        test_app,
        first_client,
        "POST",
        f"/profile/sessions/{second_id}/revoke",
        headers={"X-CSRFToken": data["csrf_token"]},
    )

    assert response.status_code == 200

    remaining = _get_sessions(test_app, first_client)

    assert len(remaining["sessions"]) == 1
    assert remaining["sessions"][0]["is_current"] is True

    response = _session_request(
        test_app,
        second_client,
        "GET",
        "/profile/summary",
        follow_redirects=False,
    )

    assert response.status_code in (302, 303)
    assert "/login" in response.headers["Location"]

    assert _session_request(test_app, first_client, "GET", "/profile/summary").status_code == 200

    assert _session_request(test_app, foreign_client, "GET", "/profile/summary").status_code == 200


def test_revoke_session_endpoint_restrictions(test_app, session_clients):
    first_client, second_client, foreign_client = session_clients

    current_id = _get_current_session_id(test_app, first_client)
    foreign_id = _get_current_session_id(test_app, foreign_client)

    data = _get_sessions(test_app, first_client)

    headers = {"X-CSRFToken": data["csrf_token"]}

    response = _session_request(
        test_app,
        first_client,
        "POST",
        f"/profile/sessions/{current_id}/revoke",
        headers=headers,
    )

    assert response.status_code == 409

    response = _session_request(
        test_app,
        first_client,
        "POST",
        f"/profile/sessions/{foreign_id}/revoke",
        headers=headers,
    )

    assert response.status_code == 404

    response = _session_request(
        test_app,
        first_client,
        "POST",
        "/profile/sessions/999999999/revoke",
        headers=headers,
    )

    assert response.status_code == 404

    for client in (first_client, second_client, foreign_client):
        assert _session_request(test_app, client, "GET", "/profile/summary").status_code == 200


def test_revoke_other_sessions_endpoint(test_app, session_clients):
    first_client, second_client, foreign_client = session_clients

    current_id = _get_current_session_id(test_app, first_client)

    data = _get_sessions(test_app, first_client)

    headers = {"X-CSRFToken": data["csrf_token"]}

    response = _session_request(
        test_app,
        first_client,
        "POST",
        "/profile/sessions/revoke-others",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.get_json()["revoked_count"] == 1

    remaining = _get_sessions(test_app, first_client)

    assert len(remaining["sessions"]) == 1
    assert remaining["sessions"][0]["id"] == current_id
    assert remaining["sessions"][0]["is_current"] is True

    response = _session_request(
        test_app,
        second_client,
        "GET",
        "/profile/summary",
        follow_redirects=False,
    )

    assert response.status_code in (302, 303)
    assert "/login" in response.headers["Location"]

    assert _session_request(test_app, foreign_client, "GET", "/profile/summary").status_code == 200

    response = _session_request(
        test_app,
        first_client,
        "POST",
        "/profile/sessions/revoke-others",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.get_json()["revoked_count"] == 0


@pytest.mark.parametrize(
    "current_password, remember_only",
    [
        ("testpass", False),
        ("testpass", True),
        ("incorrect", False),
    ],
)
def test_change_password_revokes_other_sessions(test_app, session_clients, current_password, remember_only):
    current_client, other_client, foreign_client = session_clients
    current_id = _get_current_session_id(test_app, current_client)
    other_id = _get_current_session_id(test_app, other_client)

    if remember_only:
        remember_cookie = test_app.config.get("REMEMBER_COOKIE_NAME", "remember_token")
        assert other_client.get_cookie(remember_cookie) is not None
        other_client.delete_cookie(test_app.config["SESSION_COOKIE_NAME"])

    response = _session_request(
        test_app,
        current_client,
        "POST",
        "/profile/change-password",
        data={
            "current_password": current_password,
            "new_password": "updated-testpass",
            "confirm_password": "updated-testpass",
        },
        follow_redirects=True,
    )

    sessions = _get_sessions(test_app, current_client)["sessions"]
    remaining_ids = {item["id"] for item in sessions}
    other_profile = _session_request(test_app, other_client, "GET", "/profile/summary")

    if current_password == "testpass":
        assert "Password changed successfully" in response.get_data(as_text=True)
        assert remaining_ids == {current_id}
        assert sessions[0]["is_current"] is True
        assert other_profile.status_code in (302, 303)
        assert "/login" in other_profile.headers["Location"]
    else:
        assert "Current password is incorrect." in response.get_data(as_text=True)
        assert remaining_ids == {current_id, other_id}
        assert other_profile.status_code == 200

    assert _session_request(test_app, current_client, "GET", "/profile/summary").status_code == 200
    assert _session_request(test_app, foreign_client, "GET", "/profile/summary").status_code == 200


@pytest.mark.parametrize("endpoint", ["single", "all"])
@pytest.mark.parametrize("csrf_token", [None, "invalid-token"])
def test_session_revocation_requires_csrf(test_app, session_clients, endpoint, csrf_token):
    first_client, second_client, _ = session_clients

    second_id = _get_current_session_id(test_app, second_client)

    if endpoint == "single":
        path = f"/profile/sessions/{second_id}/revoke"
    else:
        path = "/profile/sessions/revoke-others"

    headers = {}

    if csrf_token is not None:
        headers["X-CSRFToken"] = csrf_token

    response = _session_request(
        test_app,
        first_client,
        "POST",
        path,
        headers=headers,
    )

    assert response.status_code == 400

    assert _session_request(test_app, second_client, "GET", "/profile/summary").status_code == 200


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/profile/sessions"),
        ("POST", "/profile/sessions/1/revoke"),
        ("POST", "/profile/sessions/revoke-others"),
    ],
)
def test_session_endpoints_require_authentication(test_app, method, path):
    client = test_app.test_client()

    response = _session_request(
        test_app,
        client,
        method,
        path,
        follow_redirects=False,
    )

    assert response.status_code in (302, 303)
    assert "/login" in response.headers["Location"]
