import hashlib
from datetime import datetime, timedelta, timezone

from flask import current_app, session

from app.extensions import db, login_manager
from app.models import User, UserSession


@login_manager.user_loader
def load_user(user_id: str):
    """Resolve Flask-Login identifiers through revocable database sessions."""
    token_hash = hashlib.sha256(user_id.encode("utf-8")).hexdigest()
    login_session = UserSession.query.filter_by(
        token_hash=token_hash,
        revoked_at=None,
    ).first()

    if login_session is not None:
        created_at = login_session.created_at
        if created_at is None:
            return None
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)

        lifetime = current_app.config.get(
            "AUTH_SESSION_LIFETIME", timedelta(days=30)
        )
        if created_at <= datetime.now(timezone.utc) - lifetime:
            return None

        user = db.session.get(User, login_session.user_id)
        if user is None or not user.is_active:
            return None
        session["campus_os_session_token"] = user_id
        return user

    if current_app.testing:
        user = db.session.get(User, user_id)
        if user is not None and user.is_active:
            return user

    return None
