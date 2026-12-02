
from types import SimpleNamespace

import pytest

from app.auth.email import send_password_reset_email


def test_send_password_reset_email_uses_resend(app, monkeypatch):
    app.config["RESEND_API_KEY"] = "test-api-key"
    app.config["MAIL_FROM"] = "Campus OS <onboarding@resend.dev>"

    captured = {}

    def fake_send(payload):
        captured.update(payload)
        return SimpleNamespace(id="test-email-id")

    monkeypatch.setattr("app.auth.email.resend.Emails.send", fake_send)

    with app.app_context():
        result = send_password_reset_email(
            "student@example.com",
            "https://campus-os-4alh.onrender.com/auth/reset/test-token",
        )

    assert result == "test-email-id"
    assert captured["from"] == "Campus OS <onboarding@resend.dev>"
    assert captured["to"] == ["student@example.com"]
    assert captured["subject"] == "Reset your Campus OS password"
    assert "https://campus-os-4alh.onrender.com/auth/reset/test-token" in captured["html"]
    assert "https://campus-os-4alh.onrender.com/auth/reset/test-token" in captured["text"]


def test_send_password_reset_email_rejects_missing_api_key(app):
    app.config["RESEND_API_KEY"] = ""
    app.config["MAIL_FROM"] = "Campus OS <onboarding@resend.dev>"

    with app.app_context():
        with pytest.raises(RuntimeError, match="API key"):
            send_password_reset_email(
                "student@example.com",
                "https://example.com/reset/test-token",
            )


def test_send_password_reset_email_rejects_http_url(app):
    app.config["RESEND_API_KEY"] = "test-api-key"
    app.config["MAIL_FROM"] = "Campus OS <onboarding@resend.dev>"

    with app.app_context():
        with pytest.raises(RuntimeError, match="invalid"):
            send_password_reset_email(
                "student@example.com",
                "http://example.com/reset/test-token",
            )


def test_send_password_reset_email_rejects_missing_email_id(app, monkeypatch):
    app.config["RESEND_API_KEY"] = "test-api-key"
    app.config["MAIL_FROM"] = "Campus OS <onboarding@resend.dev>"

    monkeypatch.setattr(
        "app.auth.email.resend.Emails.send",
        lambda payload: SimpleNamespace(id=None),
    )

    with app.app_context():
        with pytest.raises(RuntimeError, match="email ID"):
            send_password_reset_email(
                "student@example.com",
                "https://example.com/reset/test-token",
            )
