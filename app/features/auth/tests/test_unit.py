"""Unit tests for the auth feature — pure logic, no Flask app, no DB."""

import pytest

from app.features.auth.models import User, UserSession

pytestmark = pytest.mark.unit


def test_set_password_hashes_value():
    user = User(email="alice@example.com")
    user.set_password("secret")
    assert user.password != "secret"
    assert user.check_password("secret") is True


def test_check_password_rejects_wrong_value():
    user = User(email="alice@example.com")
    user.set_password("secret")
    assert user.check_password("nope") is False


def test_user_can_have_multiple_sessions():
    user = User(email="alice@example.com")

    session1 = UserSession(device="Windows", browser="Chrome")
    session2 = UserSession(device="Android", browser="Firefox")

    user.sessions.append(session1)
    user.sessions.append(session2)

    assert len(user.sessions) == 2
    assert session1 in user.sessions
    assert session2 in user.sessions


def test_session_belongs_to_user():
    user = User(email="alice@example.com")
    user_session = UserSession(device="Windows", browser="Chrome")

    user.sessions.append(user_session)

    assert user_session.user is user
