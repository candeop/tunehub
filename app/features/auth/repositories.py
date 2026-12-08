from datetime import datetime, timezone

from splent_framework.repositories.BaseRepository import BaseRepository

from app.features.auth.models import User, UserSession


class UserRepository(BaseRepository):
    def __init__(self):
        super().__init__(User)

    def create(self, commit: bool = True, **kwargs):
        password = kwargs.pop("password")
        instance = self.model(**kwargs)
        instance.set_password(password)
        self.session.add(instance)
        if commit:
            self.session.commit()
        else:
            self.session.flush()
        return instance

    def get_by_email(self, email: str):
        return self.model.query.filter_by(email=email).first()


class UserSessionRepository(BaseRepository):
    def __init__(self):
        super().__init__(UserSession)

    def get_by_token_hash(self, token_hash: str):
        return self.model.query.filter_by(token_hash=token_hash).first()

    # Método para obtener todas las sesiones activas de un usuario
    def get_active_by_user_id(self, user_id: int):
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        return (
            self.model.query.filter(
                self.model.user_id == user_id,
                self.model.revoked_at.is_(None),
                self.model.expires_at > now,
            )
            .order_by(self.model.last_activity.desc())
            .all()
        )

    # Método para obtener una sesión específica de un usuario
    def get_by_id_and_user_id(self, session_id: int, user_id: int):
        return self.model.query.filter_by(
            id=session_id,
            user_id=user_id,
        ).first()
