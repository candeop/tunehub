"""Service-level tests for auth — exercise services + repos with a real DB."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from unittest.mock import patch

import pytest
from flask import session
from sqlalchemy.exc import OperationalError

from app.features.auth.repositories import UserRepository
from app.features.auth.services import AuthenticationService

pytestmark = pytest.mark.service


def test_email_available_for_unused_address(test_app):
    with test_app.app_context():
        service = AuthenticationService()
        assert service.is_email_available("ghost@example.com") is True


def test_create_with_profile_persists_user(test_app):
    with test_app.app_context():
        service = AuthenticationService()
        user = service.create_with_profile(
            email="bob@example.com",
            password="bobpass",
            name="Bob",
            surname="Smith",
        )
        assert user.id is not None
        assert service.is_email_available("bob@example.com") is False


def _create_test_session(service, user, lifetime=timedelta(days=1)):
    return service.create_session(
        user=user,
        device="Computer - Windows",
        browser="Chrome",
        ip_address="127.0.0.1",
        lifetime=lifetime,
    )


def test_create_session(test_app, clean_database):
    with test_app.app_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="session@example.com",
            password="secret",
        )

        token = _create_test_session(service, user)
        user_session = service.get_valid_session(token)

        assert token.startswith("s:")
        assert user_session is not None
        assert user_session.user_id == user.id
        assert user_session.device == "Computer - Windows"
        assert user_session.browser == "Chrome"
        assert user_session.ip_address == "127.0.0.1"
        assert user_session.revoked_at is None
        assert user_session.expires_at > user_session.created_at

        assert user_session.token_hash == sha256(token.encode()).hexdigest()
        assert user_session.token_hash != token


def test_create_independent_sessions(test_app, clean_database):
    with test_app.app_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="multiple@example.com",
            password="secret",
        )

        token1 = _create_test_session(service, user)
        token2 = _create_test_session(service, user)

        session1 = service.get_valid_session(token1)
        session2 = service.get_valid_session(token2)

        assert token1 != token2
        assert session1.id != session2.id
        assert session1.user_id == session2.user_id


def test_revoke_session(test_app, clean_database):
    with test_app.app_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="revoke@example.com",
            password="secret",
        )

        token1 = _create_test_session(service, user)
        token2 = _create_test_session(service, user)

        session1 = service.get_valid_session(token1)

        service.revoke_session(session1)

        assert session1.revoked_at is not None
        assert service.get_valid_session(token1) is None
        assert service.get_valid_session(token2) is not None


def test_expired_session_is_invalid(test_app, clean_database):
    with test_app.app_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="expired@example.com",
            password="secret",
        )

        token = _create_test_session(
            service,
            user,
            lifetime=timedelta(days=-1),
        )

        assert service.get_valid_session(token) is None


@pytest.mark.parametrize(
    "token",
    [None, "", "1", "invalid-token", "s:nonexistent"],
)
def test_invalid_session_token(test_app, token):
    with test_app.app_context():
        service = AuthenticationService()

        assert service.get_valid_session(token) is None


def test_update_session_activity(test_app, clean_database):
    with test_app.app_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="activity@example.com",
            password="secret",
        )

        token = _create_test_session(service, user)
        user_session = service.get_valid_session(token)

        user_session.last_activity = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)

        service.user_session_repository.session.commit()

        previous_activity = user_session.last_activity

        service.update_session_activity(user_session)

        assert user_session.last_activity > previous_activity

        updated_activity = user_session.last_activity

        service.update_session_activity(user_session)

        assert user_session.last_activity == updated_activity


def test_get_session_metadata(test_app):
    with test_app.test_request_context(
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            )
        },
        environ_overrides={"REMOTE_ADDR": "192.0.2.10"},
    ):
        metadata = AuthenticationService.get_session_metadata()

        assert metadata["device"] == "Computer - Windows"
        assert metadata["browser"] == "Chrome"
        assert metadata["ip_address"] == "192.0.2.10"


@pytest.mark.parametrize(
    "operation",
    ["revoke_session", "update_session_activity"],
)
def test_session_operation_retries(test_app, clean_database, operation):
    with test_app.app_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="retry@example.com",
            password="secret",
        )

        token = _create_test_session(service, user)
        user_session = service.get_valid_session(token)

        db_session = service.user_session_repository.session

        user_session.last_activity = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)

        db_session.commit()

        previous_activity = user_session.last_activity
        original_execute = db_session.execute

        def execute_with_conflict(*args, **kwargs):
            if mocked_execute.call_count == 1:
                raise OperationalError(
                    None,
                    None,
                    Exception(1020, "Record has changed"),
                )

            return original_execute(*args, **kwargs)

        with (
            patch.object(
                db_session,
                "execute",
                side_effect=execute_with_conflict,
            ) as mocked_execute,
            patch.object(
                db_session,
                "rollback",
                wraps=db_session.rollback,
            ) as mocked_rollback,
        ):
            getattr(service, operation)(user_session)

            assert mocked_execute.call_count == 2
            assert mocked_rollback.call_count == 1

        if operation == "revoke_session":
            assert service.get_valid_session(token) is None
        else:
            assert user_session.last_activity > previous_activity


def test_revoke_session_retry_limit(test_app, clean_database):
    with test_app.app_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="retry-limit@example.com",
            password="secret",
        )

        token = _create_test_session(service, user)
        user_session = service.get_valid_session(token)

        db_session = service.user_session_repository.session

        error = OperationalError(
            None,
            None,
            Exception(1020, "Record has changed"),
        )

        with (
            patch.object(
                db_session,
                "execute",
                side_effect=error,
            ) as mocked_execute,
            patch.object(
                db_session,
                "rollback",
                wraps=db_session.rollback,
            ) as mocked_rollback,
        ):
            with pytest.raises(OperationalError):
                service.revoke_session(user_session)

            assert mocked_execute.call_count == 3
            assert mocked_rollback.call_count == 3

        assert service.get_valid_session(token) is not None


def test_get_current_session(test_app, clean_database):
    with test_app.test_request_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="current-session@example.com",
            password="secret",
        )

        assert service.start_session(user) is True

        token = session.get("_user_id")

        current_session = service.get_current_session()
        expected_session = service.get_valid_session(token)

        assert current_session is not None
        assert current_session.id == expected_session.id
        assert current_session.user_id == user.id


def test_get_active_sessions(test_app, clean_database):
    with test_app.test_request_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="active-sessions@example.com",
            password="secret",
        )

        other_user = UserRepository().create(
            email="another-user@example.com",
            password="secret",
        )

        assert service.start_session(user) is True

        current_session = service.get_current_session()

        other_token = _create_test_session(service, user)
        other_session = service.get_valid_session(other_token)

        expired_token = _create_test_session(
            service,
            user,
            lifetime=timedelta(days=-1),
        )

        revoked_token = _create_test_session(service, user)
        service.revoke_session(service.get_valid_session(revoked_token))

        _create_test_session(service, other_user)

        sessions = service.get_active_sessions()

        assert len(sessions) == 2

        sessions_by_id = {item["id"]: item for item in sessions}

        assert set(sessions_by_id) == {
            current_session.id,
            other_session.id,
        }

        assert sessions_by_id[current_session.id]["is_current"] is True
        assert sessions_by_id[other_session.id]["is_current"] is False

        assert service.get_valid_session(expired_token) is None
        assert service.get_valid_session(revoked_token) is None

        for item in sessions:
            assert "token_hash" not in item
            assert "token" not in item


def test_revoke_other_session(test_app, clean_database):
    with test_app.test_request_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="revoke-other@example.com",
            password="secret",
        )

        assert service.start_session(user) is True

        current_token = session.get("_user_id")

        token = _create_test_session(service, user)
        other_session = service.get_valid_session(token)

        result = service.revoke_other_session(other_session.id)

        assert result == "revoked"
        assert service.get_valid_session(token) is None
        assert service.get_valid_session(current_token) is not None


def test_cannot_revoke_current_session(test_app, clean_database):
    with test_app.test_request_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="protect-current@example.com",
            password="secret",
        )

        assert service.start_session(user) is True

        current_session = service.get_current_session()
        current_token = session.get("_user_id")

        result = service.revoke_other_session(current_session.id)

        assert result == "current_session"
        assert service.get_valid_session(current_token) is not None


def test_cannot_revoke_another_users_session(test_app, clean_database):
    with test_app.test_request_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="owner@example.com",
            password="secret",
        )

        other_user = UserRepository().create(
            email="other-owner@example.com",
            password="secret",
        )

        assert service.start_session(user) is True

        token = _create_test_session(service, other_user)
        other_session = service.get_valid_session(token)

        result = service.revoke_other_session(other_session.id)

        assert result == "not_found"
        assert service.get_valid_session(token) is not None


def test_revoke_other_sessions(test_app, clean_database):
    with test_app.test_request_context():
        service = AuthenticationService()

        user = UserRepository().create(
            email="revoke-all@example.com",
            password="secret",
        )

        other_user = UserRepository().create(
            email="unaffected@example.com",
            password="secret",
        )

        assert service.start_session(user) is True

        current_token = session.get("_user_id")

        token1 = _create_test_session(service, user)
        token2 = _create_test_session(service, user)

        foreign_token = _create_test_session(
            service,
            other_user,
        )

        revoked_count = service.revoke_other_sessions()

        assert revoked_count == 2

        assert service.get_valid_session(token1) is None
        assert service.get_valid_session(token2) is None

        assert service.get_valid_session(current_token) is not None
        assert service.get_valid_session(foreign_token) is not None

        assert service.revoke_other_sessions() == 0
