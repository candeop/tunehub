"""HTTP integration tests for auth via the Flask test client."""

from datetime import datetime, timedelta, timezone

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
