"""Repository-level tests for auth — UserRepository against the DB."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256

import pytest

from app.features.auth.repositories import UserRepository, UserSessionRepository

pytestmark = pytest.mark.repository


def _make_session(user, token, **kwargs):
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    data = {
        "user_id": user.id,
        "token_hash": sha256(token.encode()).hexdigest(),
        "device": "Windows",
        "browser": "Chrome",
        "ip_address": "127.0.0.1",
        "expires_at": now + timedelta(days=1),
    }

    data.update(kwargs)

    return UserSessionRepository().create(**data)


def test_get_by_email_returns_none_when_absent(test_app):
    with test_app.app_context():
        assert UserRepository().get_by_email("ghost@example.com") is None


def test_create_then_get_by_email(test_app):
    with test_app.app_context():
        repo = UserRepository()
        repo.create(email="dave@example.com", password="davepass")
        found = repo.get_by_email("dave@example.com")
        assert found is not None
        assert found.email == "dave@example.com"
        assert found.check_password("davepass") is True


def test_create_then_get_by_token_hash(test_app, clean_database):
    with test_app.app_context():
        user = UserRepository().create(
            email="session@example.com",
            password="secret",
        )

        created = _make_session(user, "token1")

        repo = UserSessionRepository()
        found = repo.get_by_token_hash(created.token_hash)

        assert found is not None
        assert found.id == created.id
        assert found.user_id == user.id
        assert found.device == "Windows"
        assert found.browser == "Chrome"
        assert found.ip_address == "127.0.0.1"
        assert found.created_at is not None
        assert found.last_activity is not None
        assert found.revoked_at is None


def test_get_by_token_hash_returns_none_when_absent(test_app, clean_database):
    with test_app.app_context():
        repo = UserSessionRepository()

        token_hash = sha256(b"unknown-token").hexdigest()

        assert repo.get_by_token_hash(token_hash) is None


def test_get_active_by_user_id(test_app, clean_database):
    with test_app.app_context():
        user = UserRepository().create(
            email="owner@example.com",
            password="secret",
        )

        other_user = UserRepository().create(
            email="other@example.com",
            password="secret",
        )

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        active1 = _make_session(user, "token1")
        active2 = _make_session(user, "token2")

        _make_session(user, "token3", revoked_at=now)

        _make_session(
            user,
            "token4",
            expires_at=now - timedelta(days=1),
        )

        _make_session(other_user, "token5")

        repo = UserSessionRepository()
        sessions = repo.get_active_by_user_id(user.id)

        assert len(sessions) == 2

        session_ids = {session.id for session in sessions}

        assert session_ids == {active1.id, active2.id}


def test_active_sessions_ordered_by_last_activity(test_app, clean_database):
    with test_app.app_context():
        user = UserRepository().create(
            email="order@example.com",
            password="secret",
        )

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        old_session = _make_session(
            user,
            "token1",
            last_activity=now - timedelta(hours=2),
        )

        recent_session = _make_session(
            user,
            "token2",
            last_activity=now,
        )

        repo = UserSessionRepository()
        sessions = repo.get_active_by_user_id(user.id)

        assert len(sessions) == 2
        assert sessions[0].id == recent_session.id
        assert sessions[1].id == old_session.id


def test_get_by_id_and_user_id(test_app, clean_database):
    with test_app.app_context():
        user = UserRepository().create(
            email="owner@example.com",
            password="secret",
        )

        other_user = UserRepository().create(
            email="other@example.com",
            password="secret",
        )

        created = _make_session(user, "token1")

        repo = UserSessionRepository()

        found = repo.get_by_id_and_user_id(created.id, user.id)

        assert found is not None
        assert found.id == created.id

        assert repo.get_by_id_and_user_id(created.id, other_user.id) is None
