from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe

from flask import current_app, g, request, session
from flask_login import current_user, login_user, logout_user
from splent_framework.services.BaseService import BaseService
from sqlalchemy import update
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from user_agents import parse

from app.features.auth.models import User, UserSession
from app.features.auth.repositories import UserRepository, UserSessionRepository
from app.features.profile.models import UserProfile
from app.features.profile.repositories import UserProfileRepository
from app.storage import user_temp_folder


class AuthenticationService(BaseService):
    def __init__(self):
        super().__init__(UserRepository())
        self.user_profile_repository = UserProfileRepository()
        self.user_session_repository = UserSessionRepository()

    def login(self, email, password, remember=False):
        user = self.repository.get_by_email(email)

        if user is not None and user.check_password(password):
            return self.start_session(user, remember=remember)

        return False

    def change_password(self, user_id: int, current_password: str, new_password: str) -> str:
        db_session = self.repository.session

        try:
            current_session = self.get_current_session()

            if current_session is None or current_session.user_id != user_id:
                return "unauthenticated"

            user = db_session.get(User, user_id, populate_existing=True, with_for_update=True)

            if user is None or not user.check_password(current_password):
                db_session.rollback()
                return "invalid_current_password"

            if new_password == current_password:
                db_session.rollback()
                return "same_password"

            user.set_password(new_password)
            self._mark_other_sessions_revoked(db_session, user_id, current_session.id)
            db_session.commit()
        except SQLAlchemyError:
            db_session.rollback()
            raise

        return "changed"

    def is_email_available(self, email: str) -> bool:
        return self.repository.get_by_email(email) is None

    def create_with_profile(self, **kwargs):
        try:
            email = kwargs.pop("email", None)
            password = kwargs.pop("password", None)
            name = kwargs.pop("name", None)
            surname = kwargs.pop("surname", None)

            if not email:
                raise ValueError("Email is required.")
            if not password:
                raise ValueError("Password is required.")
            if not name:
                raise ValueError("Name is required.")
            if not surname:
                raise ValueError("Surname is required.")

            user_data = {"email": email, "password": password}

            profile_data = {
                "name": name,
                "surname": surname,
            }

            user = self.create(commit=False, **user_data)
            profile_data["user_id"] = user.id
            self.user_profile_repository.create(**profile_data)
            self.repository.session.commit()
        except Exception as exc:
            self.repository.session.rollback()
            raise exc
        return user

    def get_authenticated_user(self) -> User | None:
        if current_user.is_authenticated:
            return current_user
        return None

    def get_authenticated_user_profile(self) -> UserProfile | None:
        if current_user.is_authenticated:
            return current_user.profile
        return None

    def temp_folder_by_user(self, user: User) -> str:
        return user_temp_folder(user.id)

    @staticmethod
    def hash_session_token(token: str) -> str:
        return sha256(token.encode()).hexdigest()

    def create_session(
        self,
        user: User,
        device: str,
        browser: str,
        ip_address: str,
        lifetime: timedelta,
    ) -> str:
        token = "s:" + token_urlsafe(32)
        token_hash = self.hash_session_token(token)

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        self.user_session_repository.create(
            user_id=user.id,
            token_hash=token_hash,
            device=device,
            browser=browser,
            ip_address=ip_address,
            created_at=now,
            last_activity=now,
            expires_at=now + lifetime,
        )

        return token

    @staticmethod
    def get_session_metadata() -> dict:
        user_agent = parse(request.headers.get("User-Agent", ""))

        if user_agent.is_tablet:
            device = "Tablet"
        elif user_agent.is_mobile:
            device = "Mobile"
        elif user_agent.is_pc:
            device = "Computer"
        else:
            device = "Unknown"

        operating_system = user_agent.os.family
        browser = user_agent.browser.family
        ip_address = request.remote_addr or "Unknown"

        return {
            "device": f"{device} - {operating_system}"[:128],
            "browser": browser[:128],
            "ip_address": ip_address,
        }

    def start_session(self, user: User, remember: bool = False) -> bool:
        if not user.is_active:
            return False

        metadata = self.get_session_metadata()

        if remember:
            lifetime = current_app.config.get(
                "REMEMBER_COOKIE_DURATION",
                timedelta(days=365),
            )
            if isinstance(lifetime, int):
                lifetime = timedelta(seconds=lifetime)
        else:
            lifetime = current_app.permanent_session_lifetime

        token = self.create_session(
            user=user,
            lifetime=lifetime,
            **metadata,
        )

        g.auth_session_token = token

        try:
            logged_in = login_user(
                user,
                remember=remember,
                duration=lifetime if remember else None,
            )

            if logged_in and not remember:
                session["_remember"] = "clear"
                session.pop("_remember_seconds", None)

            return logged_in

        finally:
            g.pop("auth_session_token", None)

    def get_valid_session(self, token: str) -> UserSession | None:
        if not isinstance(token, str) or not token.startswith("s:"):
            return None

        token_hash = self.hash_session_token(token)

        user_session = self.user_session_repository.get_by_token_hash(token_hash)

        if user_session is None:
            return None

        if user_session.revoked_at is not None:
            return None

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        if user_session.expires_at <= now:
            return None

        return user_session

    def update_session_activity(self, user_session: UserSession) -> bool:
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        if now - user_session.last_activity < timedelta(minutes=1):
            return False

        session_id = user_session.id
        db_session = self.user_session_repository.session
        max_attempts = 3

        for attempt in range(max_attempts):
            try:
                now = datetime.now(timezone.utc).replace(tzinfo=None)

                statement = (
                    update(UserSession)
                    .where(
                        UserSession.id == session_id,
                        UserSession.revoked_at.is_(None),
                        UserSession.expires_at > now,
                        UserSession.last_activity <= now - timedelta(minutes=1),
                    )
                    .values(last_activity=now)
                )

                db_session.execute(statement)
                db_session.commit()
                return True

            except OperationalError as exc:
                db_session.rollback()

                error_code = exc.orig.args[0]

                if error_code not in (1020, 1205, 1213):
                    raise

                if attempt == max_attempts - 1:
                    raise

            except SQLAlchemyError:
                db_session.rollback()
                raise

        return False

    def revoke_session(self, user_session: UserSession) -> None:
        session_id = user_session.id
        db_session = self.user_session_repository.session
        max_attempts = 3

        for attempt in range(max_attempts):
            try:
                now = datetime.now(timezone.utc).replace(tzinfo=None)

                statement = (
                    update(UserSession)
                    .where(
                        UserSession.id == session_id,
                        UserSession.revoked_at.is_(None),
                    )
                    .values(revoked_at=now)
                )

                db_session.execute(statement)
                db_session.commit()
                return

            except OperationalError as exc:
                db_session.rollback()

                error_code = exc.orig.args[0]

                if error_code not in (1020, 1205, 1213):
                    raise

                if attempt == max_attempts - 1:
                    raise

            except SQLAlchemyError:
                db_session.rollback()
                raise

    def logout(self) -> None:
        if current_user.is_authenticated:
            token = session.get("_user_id")

            user_session = self.get_valid_session(token)

            if user_session is not None:
                self.revoke_session(user_session)

        logout_user()

    def get_current_session(self) -> UserSession | None:
        if not current_user.is_authenticated:
            return None

        token = session.get("_user_id")

        user_session = self.get_valid_session(token)

        if user_session is None:
            return None

        if user_session.user_id != current_user.id:
            return None

        return user_session

    def get_active_sessions(self) -> list[dict] | None:
        current_session = self.get_current_session()

        if current_session is None:
            return None

        sessions = self.user_session_repository.get_active_by_user_id(current_session.user_id)

        return [
            {
                "id": user_session.id,
                "device": user_session.device,
                "browser": user_session.browser,
                "ip_address": user_session.ip_address,
                "created_at": user_session.created_at.replace(tzinfo=timezone.utc).isoformat(),
                "last_activity": user_session.last_activity.replace(tzinfo=timezone.utc).isoformat(),
                "expires_at": user_session.expires_at.replace(tzinfo=timezone.utc).isoformat(),
                "is_current": user_session.id == current_session.id,
            }
            for user_session in sessions
        ]

    def revoke_other_session(self, session_id: int) -> str:
        current_session = self.get_current_session()

        if current_session is None:
            return "unauthenticated"

        user_session = self.user_session_repository.get_by_id_and_user_id(
            session_id,
            current_session.user_id,
        )

        if user_session is None:
            return "not_found"

        if user_session.id == current_session.id:
            return "current_session"

        self.revoke_session(user_session)

        return "revoked"

    @staticmethod
    def _mark_other_sessions_revoked(db_session, user_id: int, current_session_id: int) -> int:
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        statement = (
            update(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.id != current_session_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .values(revoked_at=now)
        )

        return db_session.execute(statement).rowcount

    def revoke_other_sessions(self) -> int | None:
        current_session = self.get_current_session()

        if current_session is None:
            return None

        user_id = current_session.user_id
        current_session_id = current_session.id

        db_session = self.user_session_repository.session
        max_attempts = 3

        for attempt in range(max_attempts):
            try:

                revoked_count = self._mark_other_sessions_revoked(db_session, user_id, current_session_id)

                db_session.commit()

                return revoked_count

            except OperationalError as exc:
                db_session.rollback()

                error_code = exc.orig.args[0]

                if error_code not in (1020, 1205, 1213):
                    raise

                if attempt == max_attempts - 1:
                    raise

            except SQLAlchemyError:
                db_session.rollback()
                raise
