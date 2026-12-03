
import hashlib
import hmac
import secrets
from datetime import datetime, timezone, timedelta

from flask import current_app
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from app.extensions import db
from app.models import User, UserSession, TrustScore, StudentProfile
from app.core.security import hash_password, verify_password


def _serializer():
    return URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"],
        salt="campus-os-auth",
    )


def _email_verification_serializer():
    return URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"],
        salt="campus-os-email-verification",
    )


def create_user(
    *,
    email: str,
    password: str,
    display_name: str,
    phone: str | None = None,
    email_verified: bool = True,
) -> User:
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
    db.session.flush()

    return user


def authenticate(email: str, password: str) -> User | None:
    user = User.query.filter_by(
        email=email.strip().lower()
    ).first()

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


def validate_reset_token(
    token: str,
    max_age: int = 3600,
) -> User | None:
    """Validate a reset token without consuming it."""
    result = _get_reset_token_user(token, max_age=max_age)
    return result[0] if result else None


def consume_reset_token(
    token: str,
    max_age: int = 3600,
) -> User | None:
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

    login_session.revoked_at = datetime.now(timezone.utc)
    return True


def revoke_all_login_sessions(user):
    """Revoke every active login session belonging to a user."""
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


# ---------------------------------------------------------
# EMAIL VERIFICATION
# ---------------------------------------------------------

def _verification_code_hash(
    user_id: str,
    nonce: str,
    code: str,
) -> str:
    """Create a keyed hash so database-only leaks don't expose OTPs."""
    secret = str(current_app.config["SECRET_KEY"]).encode("utf-8")
    message = f"{user_id}:{nonce}:{code}".encode("utf-8")

    return hmac.new(
        secret,
        message,
        hashlib.sha256,
    ).hexdigest()


def _as_utc(value: datetime) -> datetime:
    """Normalize database datetimes for safe UTC comparisons."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def issue_email_verification_code(
    user: User,
) -> tuple[str | None, int]:
    """
    Issue a six-digit verification code.

    Returns:
        (code, 0) when issued.
        (None, seconds_remaining) when cooldown is active.
    """
    now = datetime.now(timezone.utc)

    if user.email_verification_sent_at:
        sent_at = _as_utc(user.email_verification_sent_at)
        cooldown_until = sent_at + timedelta(seconds=60)

        if now < cooldown_until:
            remaining = max(
                1,
                int((cooldown_until - now).total_seconds()) + 1,
            )
            return None, remaining

    code = f"{secrets.randbelow(1_000_000):06d}"
    nonce = secrets.token_hex(32)

    user.email_verification_nonce = nonce
    user.email_verification_code_hash = _verification_code_hash(
        str(user.id),
        nonce,
        code,
    )
    user.email_verification_expires_at = now + timedelta(minutes=5)
    user.email_verification_sent_at = now
    user.email_verification_attempts = 0

    return code, 0


def verify_email_verification_code(
    email: str,
    code: str,
) -> bool:
    """
    Verify a six-digit code once.

    Incorrect attempts are persisted. A successful verification clears
    all OTP state and marks the email as verified.
    """

    # Reject malformed codes before performing a database query.
    if (
        not isinstance(code, str)
        or len(code) != 6
        or not code.isascii()
        or not code.isdigit()
    ):
        return False

    if not isinstance(email, str) or not email.strip():
        return False

    user = (
        User.query
        .filter_by(email=email.strip().lower())
        .with_for_update()
        .first()
    )

    if (
        user is None
        or user.is_deleted
        or user.status != "active"
        or user.email_verified_at is not None
        or not user.email_verification_nonce
        or not user.email_verification_code_hash
        or not user.email_verification_expires_at
    ):
        return False

    if user.email_verification_attempts >= 5:
        return False

    now = datetime.now(timezone.utc)
    expires_at = _as_utc(user.email_verification_expires_at)

    if now >= expires_at:
        return False

    expected_hash = _verification_code_hash(
        str(user.id),
        user.email_verification_nonce,
        code,
    )

    if not hmac.compare_digest(
        user.email_verification_code_hash,
        expected_hash,
    ):
        user.email_verification_attempts += 1
        return False

    # Successful verification.
    user.email_verified_at = now
    user.email_verification_nonce = None
    user.email_verification_code_hash = None
    user.email_verification_expires_at = None
    user.email_verification_sent_at = None
    user.email_verification_attempts = 0

    return True
