
def test_register_and_login(client, app, monkeypatch):
    from app.auth import services
    from app.extensions import db

    captured = {}

    def fake_send(recipient, code):
        captured["recipient"] = recipient
        captured["code"] = code
        return "test-email-id"

    monkeypatch.setattr(
        "app.auth.routes.send_verification_code_email",
        fake_send,
    )

    response = client.post("/auth/register", data={
        "display_name": "Awwalu Test",
        "email": "awwalu@example.com",
        "phone": "",
        "password": "supersecret123",
        "confirm": "supersecret123",
        "accept_terms": "y",
    }, follow_redirects=False)

    assert response.status_code in (302, 303)
    assert "/auth/verify-email" in response.headers["Location"]
    assert captured["recipient"] == "awwalu@example.com"

    code = captured["code"]
    assert len(code) == 6
    assert code.isascii()
    assert code.isdigit()

    with app.app_context():
        user = services.User.query.filter_by(
            email="awwalu@example.com"
        ).one()

        assert user.email_verified_at is None
        assert user.email_verification_nonce is not None
        assert user.email_verification_code_hash is not None
        assert user.email_verification_code_hash != code
        assert user.email_verification_expires_at is not None
        assert user.email_verification_sent_at is not None
        assert user.email_verification_attempts == 0
        user_id = user.id

    # An unverified user must not be allowed to sign in.
    response = client.post("/auth/login", data={
        "email": "awwalu@example.com",
        "password": "supersecret123",
    }, follow_redirects=False)

    assert response.status_code == 200

    # The verification page should load.
    response = client.get(
        "/auth/verify-email?email=awwalu%40example.com",
        follow_redirects=False,
    )
    assert response.status_code == 200

    # Submit the actual code sent by the mocked email provider.
    response = client.post("/auth/verify-email", data={
        "email": "awwalu@example.com",
        "code": code,
    }, follow_redirects=False)

    assert response.status_code in (302, 303)
    assert response.headers["Location"].endswith("/auth/login")

    with app.app_context():
        user = db.session.get(services.User, user_id)

        assert user.email_verified_at is not None
        assert user.email_verification_nonce is None
        assert user.email_verification_code_hash is None
        assert user.email_verification_expires_at is None
        assert user.email_verification_sent_at is None
        assert user.email_verification_attempts == 0

    # The verified user should now be able to sign in.
    response = client.post("/auth/login", data={
        "email": "awwalu@example.com",
        "password": "supersecret123",
    }, follow_redirects=False)

    assert response.status_code in (302, 303)
    assert "/onboarding" in response.headers["Location"]


def test_login_wrong_password(client):
    r = client.post("/auth/login", data={
        "email": "awwalu@example.com",
        "password": "nope",
    }, follow_redirects=False)
    assert b"Invalid" in r.data


def test_reset_token_becomes_invalid_after_password_change(app):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="reset-test@example.com",
            password="supersecret123",
            display_name="Reset Test",
        )
        db.session.commit()

        token = services.issue_reset_token(user)
        assert services.consume_reset_token(token) is not None

        services.set_password(user, "newsecurepassword123")
        db.session.commit()

        assert services.consume_reset_token(token) is None


def test_reset_token_rejects_invalid_token(app):
    from app.auth import services

    with app.app_context():
        assert services.consume_reset_token("not-a-valid-token") is None

def test_registration_rejects_invalid_email(client):
    response = client.post("/auth/register", data={
        "display_name": "Invalid Email",
        "email": "not-an-email",
        "phone": "",
        "password": "supersecret123",
        "confirm": "supersecret123",
        "accept_terms": "y",
    })

    assert response.status_code == 200
    assert b"Invalid email address" in response.data


def test_registration_rejects_short_password(client):
    response = client.post("/auth/register", data={
        "display_name": "Short Password",
        "email": "short-password@example.com",
        "phone": "",
        "password": "short123",
        "confirm": "short123",
        "accept_terms": "y",
    })

    assert response.status_code == 200
    assert b"at least 10 characters" in response.data


def test_registration_rejects_password_mismatch(client):
    response = client.post("/auth/register", data={
        "display_name": "Mismatch Test",
        "email": "mismatch@example.com",
        "phone": "",
        "password": "supersecret123",
        "confirm": "differentpassword",
        "accept_terms": "y",
    })

    assert response.status_code == 200
    assert b"Passwords must match" in response.data


def test_reset_token_rejects_expired_token(app):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="expired-reset@example.com",
            password="supersecret123",
            display_name="Expired Reset",
        )
        db.session.commit()

        token = services.issue_reset_token(user)

        assert services.consume_reset_token(token, max_age=-1) is None


def test_reset_token_rejects_inactive_account(app):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="inactive-reset@example.com",
            password="supersecret123",
            display_name="Inactive Reset",
        )
        db.session.commit()

        token = services.issue_reset_token(user)
        user.status = "suspended"
        db.session.commit()

        assert services.consume_reset_token(token) is None

def test_login_normalizes_email_case(client, app):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        services.create_user(
            email="case-test@example.com",
            password="supersecret123",
            display_name="Case Test",
        )
        db.session.commit()

    response = client.post("/auth/login", data={
        "email": "CASE-TEST@EXAMPLE.COM",
        "password": "supersecret123",
    }, follow_redirects=False)

    assert response.status_code in (302, 303)
    assert "/onboarding" in response.headers["Location"]


def test_authenticate_rejects_suspended_and_deleted_users(app):
    from datetime import datetime, timezone
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        suspended = services.create_user(
            email="suspended-test@example.com",
            password="supersecret123",
            display_name="Suspended Test",
        )
        deleted = services.create_user(
            email="deleted-test@example.com",
            password="supersecret123",
            display_name="Deleted Test",
        )

        suspended.status = "suspended"
        deleted.deleted_at = datetime.now(timezone.utc)
        db.session.commit()

        assert services.authenticate(
            "suspended-test@example.com", "supersecret123"
        ) is None

        assert services.authenticate(
            "deleted-test@example.com", "supersecret123"
        ) is None


def test_safe_next_accepts_internal_path():
    from app.auth.routes import _safe_next

    assert _safe_next("/tasks") == "/tasks"
    assert _safe_next("/campus/map?view=all") == "/campus/map?view=all"


def test_safe_next_rejects_external_and_ambiguous_paths():
    from app.auth.routes import _safe_next

    assert _safe_next("https://evil.example") is None
    assert _safe_next("//evil.example") is None
    assert _safe_next(r"\evil.example") is None
    assert _safe_next(r"/\evil.example") is None
    assert _safe_next("https:\\evil.example") is None
    assert _safe_next("/tasks\r\nLocation: https://evil.example") is None



def test_user_loader_rejects_inactive_accounts(app):
    from datetime import datetime, timezone
    from app.auth import services
    from app.extensions import db
    from app.users import load_user

    with app.app_context():
        active = services.create_user(
            email="loader-active@example.com",
            password="supersecret123",
            display_name="Active User",
        )
        suspended = services.create_user(
            email="loader-suspended@example.com",
            password="supersecret123",
            display_name="Suspended User",
        )
        blocked = services.create_user(
            email="loader-blocked@example.com",
            password="supersecret123",
            display_name="Blocked User",
        )
        deleted = services.create_user(
            email="loader-deleted@example.com",
            password="supersecret123",
            display_name="Deleted User",
        )

        suspended.status = "suspended"
        blocked.status = "blocked"
        deleted.deleted_at = datetime.now(timezone.utc)
        db.session.commit()

        assert load_user(active.id) is active
        assert load_user(suspended.id) is None
        assert load_user(blocked.id) is None
        assert load_user(deleted.id) is None
        assert load_user("nonexistent-user-id") is None


def test_login_session_stores_only_token_hash_and_loads_user(app):
    import hashlib
    from app.auth import services
    from app.extensions import db
    from app.models import UserSession
    from app.users import load_user

    with app.test_request_context("/"):
        user = services.create_user(
            email="session-valid@example.com",
            password="supersecret123",
            display_name="Session User",
        )
        token = services.create_login_session(
            user, ip="127.0.0.1", user_agent="Test Browser"
        )
        db.session.commit()

        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        stored = UserSession.query.filter_by(token_hash=token_hash).one()

        assert stored.user_id == user.id
        assert stored.ip == "127.0.0.1"
        assert stored.user_agent == "Test Browser"
        assert stored.token_hash != token
        assert load_user(token).id == user.id


def test_user_loader_rejects_revoked_login_session(app):
    from app.auth import services
    from app.extensions import db
    from app.users import load_user

    with app.test_request_context("/"):
        user = services.create_user(
            email="session-revoked@example.com",
            password="supersecret123",
            display_name="Revoked Session",
        )
        token = services.create_login_session(user)
        db.session.commit()

        assert services.revoke_login_session(token) is True
        db.session.commit()

        assert load_user(token) is None


def test_user_loader_rejects_expired_login_session(app):
    from datetime import datetime, timedelta, timezone
    import hashlib
    from app.auth import services
    from app.extensions import db
    from app.models import UserSession
    from app.users import load_user

    with app.test_request_context("/"):
        user = services.create_user(
            email="session-expired@example.com",
            password="supersecret123",
            display_name="Expired Session",
        )
        token = services.create_login_session(user)
        db.session.commit()

        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        stored = UserSession.query.filter_by(token_hash=token_hash).one()
        stored.created_at = datetime.now(timezone.utc) - timedelta(days=31)
        db.session.commit()

        assert load_user(token) is None


def test_password_change_revokes_all_login_sessions(app):
    from app.auth import services
    from app.extensions import db
    from app.users import load_user

    with app.test_request_context("/"):
        user = services.create_user(
            email="session-password-change@example.com",
            password="supersecret123",
            display_name="Password Change",
        )
        first_token = services.create_login_session(user)
        second_token = services.create_login_session(user)
        db.session.commit()

        revoked_count = services.revoke_all_login_sessions(user)
        db.session.commit()

        assert revoked_count == 2
        assert load_user(first_token) is None
        assert load_user(second_token) is None



def test_logout_revokes_database_login_session(client, app):
    from app.auth import services
    from app.extensions import db
    from app.models import UserSession

    with app.app_context():
        user = services.create_user(
            email="logout-test@example.com",
            password="supersecret123",
            display_name="Logout Test",
        )
        db.session.commit()
        user_id = user.id

    response = client.post("/auth/login", data={
        "email": "logout-test@example.com",
        "password": "supersecret123",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)

    with app.app_context():
        login_session = UserSession.query.filter_by(
            user_id=user_id,
            revoked_at=None,
        ).one()
        session_id = login_session.id

    response = client.post("/auth/logout", follow_redirects=False)
    assert response.status_code in (302, 303)

    with app.app_context():
        revoked_session = db.session.get(UserSession, session_id)
        assert revoked_session is not None
        assert revoked_session.revoked_at is not None


def test_forgot_password_sends_email_with_configured_public_url(
    client, app, monkeypatch
):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="forgot-test@example.com",
            password="supersecret123",
            display_name="Forgot Test",
        )
        db.session.commit()

    app.config["RESEND_API_KEY"] = "test-api-key"
    app.config["PUBLIC_BASE_URL"] = "https://campus-os-4alh.onrender.com"

    sent = {}

    def fake_send(recipient, reset_url):
        sent["recipient"] = recipient
        sent["reset_url"] = reset_url
        return "test-email-id"

    monkeypatch.setattr(
        "app.auth.routes.send_password_reset_email",
        fake_send,
    )

    response = client.post(
        "/auth/forgot",
        data={"email": "FORGOT-TEST@EXAMPLE.COM"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"If an account exists" in response.data
    assert sent["recipient"] == "forgot-test@example.com"
    assert sent["reset_url"].startswith(
        "https://campus-os-4alh.onrender.com/auth/reset/"
    )


def test_forgot_password_does_not_reveal_unknown_account(
    client, monkeypatch
):
    def unexpected_send(*args, **kwargs):
        raise AssertionError("No email should be sent for an unknown account.")

    monkeypatch.setattr(
        "app.auth.routes.send_password_reset_email",
        unexpected_send,
    )

    response = client.post(
        "/auth/forgot",
        data={"email": "unknown-user@example.com"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"If an account exists" in response.data


def test_forgot_password_handles_email_delivery_failure(
    client, app, monkeypatch
):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="forgot-failure@example.com",
            password="supersecret123",
            display_name="Forgot Failure",
        )
        db.session.commit()

    app.config["PUBLIC_BASE_URL"] = "https://campus-os-4alh.onrender.com"

    def failed_send(*args, **kwargs):
        raise RuntimeError("Simulated email provider failure.")

    monkeypatch.setattr(
        "app.auth.routes.send_password_reset_email",
        failed_send,
    )

    response = client.post(
        "/auth/forgot",
        data={"email": "forgot-failure@example.com"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"If an account exists" in response.data
    assert b"Simulated email provider failure" not in response.data


def test_remember_me_cookie_restores_revocable_login_session(client, app):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        services.create_user(
            email="remember-test@example.com",
            password="supersecret123",
            display_name="Remember Test",
        )
        db.session.commit()

    response = client.post("/auth/login", data={
        "email": "remember-test@example.com",
        "password": "supersecret123",
        "remember": "y",
    }, follow_redirects=False)

    assert response.status_code in (302, 303)

    remember_cookie = client.get_cookie("remember_token")
    assert remember_cookie is not None

    # A fresh client receives only the remember-me cookie.
    restored_client = app.test_client()
    restored_client.set_cookie("remember_token", remember_cookie.value)

    assert restored_client.get_cookie("session") is None

    response = restored_client.get("/tasks/")

    assert response.status_code == 200
    assert b"Sign in" not in response.data


def test_failed_remember_login_does_not_issue_remember_cookie(
    client, app, monkeypatch
):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        services.create_user(
            email="remember-failure@example.com",
            password="supersecret123",
            display_name="Remember Failure",
        )
        db.session.commit()

    def failed_commit():
        raise RuntimeError("Simulated database commit failure")

    monkeypatch.setattr(db.session, "commit", failed_commit)

    response = client.post("/auth/login", data={
        "email": "remember-failure@example.com",
        "password": "supersecret123",
        "remember": "y",
    }, follow_redirects=False)

    assert response.status_code == 200
    assert client.get_cookie("remember_token") is None


def test_new_reset_token_invalidates_previous_token(app):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="reset-latest@example.com",
            password="supersecret123",
            display_name="Reset Latest",
        )
        db.session.commit()

        first_token = services.issue_reset_token(user)
        db.session.commit()

        second_token = services.issue_reset_token(user)
        db.session.commit()

        assert services.validate_reset_token(first_token) is None
        assert services.validate_reset_token(second_token) is user


def test_reset_token_can_only_be_consumed_once(app):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="reset-once@example.com",
            password="supersecret123",
            display_name="Reset Once",
        )
        db.session.commit()

        token = services.issue_reset_token(user)
        db.session.commit()

        assert services.validate_reset_token(token) is user

        consumed_user = services.consume_reset_token(token)
        assert consumed_user is user

        db.session.commit()

        assert services.validate_reset_token(token) is None
        assert services.consume_reset_token(token) is None


def test_reset_route_get_does_not_consume_link_and_post_consumes_it(
    client, app
):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="reset-route-once@example.com",
            password="oldsecurepassword123",
            display_name="Reset Route Once",
        )
        db.session.commit()

        token = services.issue_reset_token(user)
        db.session.commit()

    reset_url = f"/auth/reset/{token}"

    get_response = client.get(reset_url)
    assert get_response.status_code == 200

    post_response = client.post(
        reset_url,
        data={
            "password": "newsecurepassword123",
            "confirm": "newsecurepassword123",
        },
        follow_redirects=False,
    )
    assert post_response.status_code in (302, 303)
    assert post_response.headers["Location"].endswith("/auth/login")

    with app.app_context():
        assert services.authenticate(
            "reset-route-once@example.com",
            "newsecurepassword123",
        ) is not None

        assert services.authenticate(
            "reset-route-once@example.com",
            "oldsecurepassword123",
        ) is None

    replay_response = client.post(
        reset_url,
        data={
            "password": "anothersecurepassword123",
            "confirm": "anothersecurepassword123",
        },
        follow_redirects=False,
    )
    assert replay_response.status_code in (302, 303)
    assert replay_response.headers["Location"].endswith("/auth/forgot")


def test_email_verification_locks_after_five_wrong_attempts(app):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="otp-attempts@example.com",
            password="supersecret123",
            display_name="OTP Attempts",
            email_verified=False,
        )

        code, cooldown = services.issue_email_verification_code(user)
        assert code is not None
        assert cooldown == 0
        wrong_code = f"{(int(code) + 1) % 1_000_000:06d}"
        db.session.commit()

        for attempt in range(5):
            assert services.verify_email_verification_code(
                user.email, wrong_code
            ) is False
            db.session.commit()

        db.session.refresh(user)
        assert user.email_verification_attempts == 5

        # Even the correct code must now be rejected.
        assert services.verify_email_verification_code(
            user.email, code
        ) is False
        db.session.commit()

        db.session.refresh(user)
        assert user.email_verification_attempts == 5
        assert user.email_verified_at is None

def test_email_verification_resend_cooldown_preserves_code(app):
    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="otp-cooldown@example.com",
            password="supersecret123",
            display_name="OTP Cooldown",
            email_verified=False,
        )

        first_code, cooldown = services.issue_email_verification_code(user)
        assert first_code is not None
        assert cooldown == 0
        db.session.commit()

        original_hash = user.email_verification_code_hash
        original_nonce = user.email_verification_nonce

        second_code, remaining = services.issue_email_verification_code(user)

        assert second_code is None
        assert 1 <= remaining <= 60
        assert user.email_verification_code_hash == original_hash
        assert user.email_verification_nonce == original_nonce


def test_email_verification_rejects_expired_code(app):
    from datetime import datetime, timedelta, timezone

    from app.auth import services
    from app.extensions import db

    with app.app_context():
        user = services.create_user(
            email="otp-expired@example.com",
            password="supersecret123",
            display_name="OTP Expired",
            email_verified=False,
        )

        code, _ = services.issue_email_verification_code(user)
        assert code is not None

        user.email_verification_expires_at = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
        )
        db.session.commit()

        assert services.verify_email_verification_code(
            user.email, code
        ) is False

        db.session.refresh(user)
        assert user.email_verified_at is None
        assert user.email_verification_attempts == 0