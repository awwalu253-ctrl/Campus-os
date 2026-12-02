import hashlib
import secrets
from datetime import datetime, timezone

from flask import current_app
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from app.extensions import db
from app.models import User, UserSession, TrustScore, StudentProfile
from app.core.security import hash_password, verify_password


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="campus-os-auth")


def _email_verification_serializer():
    return URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"],
        salt="campus-os-email-verification",
    )


def create_user(*, email: str, password: str, display_name: str, phone: str | None = None, email_verified: bool = True,) -> User:
    email = email.strip().lower()
    user = User(
        email=email,
        phone=phone or None,
        display_name=display_name.strip(),
        password_hash=hash_password(password),
        role="student",
        status="active",
        email_verified_at=(
            datetime.now(timezone.utc) if email_verified else None
        ),
    )
    user.trust = TrustScore()
    db.session.add(user)
    db.session.flush()  # get ID before optional profile creation
    return user


def authenticate(email: str, password: str) -> User | None:
    user = User.query.filter_by(email=email.strip().lower()).first()
    if not user or user.is_deleted or user.status != "active":
        return None
    if not verify_password(password, user.password_hash):
        return None
    user.last_login_at = datetime.now(timezone.utc)
    return user


def issue_reset_token(user: User) -> str:
    """Issue a new reset token and invalidate any previously issued token."""
    nonce = secrets.token_hex(32)
    user.password_reset_nonce = nonce

    password_fingerprint = hashlib.sha256(
        user.password_hash.encode("utf-8")
    ).hexdigest()

    return _serializer().dumps({
        "uid": user.id,
        "pwd": password_fingerprint,
        "nonce": nonce,
    })


def _get_reset_token_user(
    token: str,
    max_age: int = 3600,
) -> tuple[User, str] | None:
    try:
        data = _serializer().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None

    if not isinstance(data, dict):
        return None

    user_id = data.get("uid")
    supplied_fingerprint = data.get("pwd")
    supplied_nonce = data.get("nonce")

    if not user_id or not supplied_fingerprint or not supplied_nonce:
        return None

    user = db.session.get(User, user_id)

    if not user or user.is_deleted or user.status != "active":
        return None

    current_fingerprint = hashlib.sha256(
        user.password_hash.encode("utf-8")
    ).hexdigest()

    if not secrets.compare_digest(
        supplied_fingerprint,
        current_fingerprint,
    ):
        return None

    current_nonce = user.password_reset_nonce or ""

    if not secrets.compare_digest(supplied_nonce, current_nonce):
        return None

    return user, supplied_nonce


def validate_reset_token(token: str, max_age: int = 3600) -> User | None:
    """Validate a reset token without consuming it."""
    result = _get_reset_token_user(token, max_age=max_age)
    return result[0] if result else None


def consume_reset_token(token: str, max_age: int = 3600) -> User | None:
    """Atomically consume a reset token. Only one request can succeed."""
    result = _get_reset_token_user(token, max_age=max_age)

    if result is None:
        return None

    user, supplied_nonce = result
    replacement_nonce = secrets.token_hex(32)

    updated = User.query.filter(
        User.id == user.id,
        User.password_reset_nonce == supplied_nonce,
        User.password_hash == user.password_hash,
        User.status == "active",
        User.deleted_at.is_(None),
    ).update(
        {User.password_reset_nonce: replacement_nonce},
        synchronize_session=False,
    )

    if updated != 1:
        return None

    user.password_reset_nonce = replacement_nonce
    return user


def create_login_session(user, ip=None, user_agent=None):
    """Create a revocable login session and return its raw token."""
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    login_session = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        ip=(ip or "")[:64] or None,
        user_agent=(user_agent or "")[:255] or None,
    )
    db.session.add(login_session)
    db.session.flush()
    return token


def revoke_login_session(token):
    """Revoke one login session."""
    if not token:
        return False

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    login_session = UserSession.query.filter_by(
        token_hash=token_hash,
        revoked_at=None,
    ).first()

    if login_session is None:
        return False

    from datetime import datetime, timezone
    login_session.revoked_at = datetime.now(timezone.utc)
    return True


def revoke_all_login_sessions(user):
    """Revoke every active login session belonging to a user."""
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    active_sessions = UserSession.query.filter_by(
        user_id=user.id,
        revoked_at=None,
    ).all()

    for login_session in active_sessions:
        login_session.revoked_at = now

    return len(active_sessions)


def set_password(user: User, new_password: str) -> None:
    user.password_hash = hash_password(new_password)



def issue_email_verification_token(user: User) -> str:
    """Issue a new verification token and invalidate any previous token."""
    nonce = secrets.token_hex(32)
    user.email_verification_nonce = nonce

    email_fingerprint = hashlib.sha256(
        user.email.strip().lower().encode("utf-8")
    ).hexdigest()

    return _email_verification_serializer().dumps({
        "uid": user.id,
        "email": email_fingerprint,
        "nonce": nonce,
    })


def _get_email_verification_user(
    token: str,
    max_age: int = 86400,
) -> User | None:
    """Validate a verification token without consuming it."""
    try:
        payload = _email_verification_serializer().loads(
            token,
            max_age=max_age,
        )
    except (BadSignature, SignatureExpired, TypeError):
        return None

    if not isinstance(payload, dict):
        return None

    user = User.query.filter_by(id=payload.get("uid")).first()
    if (
        user is None
        or user.is_deleted
        or user.status != "active"
        or user.email_verified_at is not None
        or not user.email_verification_nonce
    ):
        return None

    expected_email = hashlib.sha256(
        user.email.strip().lower().encode("utf-8")
    ).hexdigest()

    supplied_email = payload.get("email", "")
    supplied_nonce = payload.get("nonce", "")

    if not isinstance(supplied_email, str) or not secrets.compare_digest(
        expected_email, supplied_email
    ):
        return None

    if not isinstance(supplied_nonce, str) or not secrets.compare_digest(
        user.email_verification_nonce, supplied_nonce
    ):
        return None

    return user


def validate_email_verification_token(
    token: str,
    max_age: int = 86400,
) -> User | None:
    """Check a verification token without consuming it."""
    return _get_email_verification_user(token, max_age=max_age)


def consume_email_verification_token(
    token: str,
    max_age: int = 86400,
) -> User | None:
    """Atomically verify an email address. A token can succeed only once."""
    user = _get_email_verification_user(token, max_age=max_age)
    if user is None:
        return None

    supplied_nonce = user.email_verification_nonce
    now = datetime.now(timezone.utc)

    updated = User.query.filter(
        User.id == user.id,
        User.email_verification_nonce == supplied_nonce,
        User.email_verified_at.is_(None),
        User.status == "active",
        User.deleted_at.is_(None),
    ).update(
        {
            User.email_verified_at: now,
            User.email_verification_nonce: None,
        },
        synchronize_session=False,
    )

    if updated != 1:
        return None

    db.session.expire_all()
    return User.query.filter_by(id=user.id).first()
