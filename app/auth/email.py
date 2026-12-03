import html

import resend
from flask import current_app
from resend.exceptions import ResendError


def send_password_reset_email(recipient: str, reset_url: str) -> str:
    api_key = current_app.config.get("RESEND_API_KEY")
    sender = current_app.config.get("MAIL_FROM")

    if not api_key:
        raise RuntimeError("Resend API key is not configured.")

    if not sender:
        raise RuntimeError("Email sender is not configured.")

    is_local = reset_url.startswith((
        "http://127.0.0.1:5000/auth/reset/",
        "http://localhost:5000/auth/reset/",
    ))

    if not reset_url.startswith("https://") and not is_local:
        raise RuntimeError("Password reset URL is invalid.")

    safe_url = html.escape(reset_url, quote=True)

    resend.api_key = api_key

    response = resend.Emails.send({
        "from": sender,
        "to": [recipient],
        "subject": "Reset your Campus OS password",
        "html": f"""
            <div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#172033;">
                <h2>Reset your Campus OS password</h2>
                <p>We received a request to reset your password.</p>
                <p>
                    <a href="{safe_url}"
                       style="display:inline-block;padding:12px 20px;
                              background:#2563eb;color:#ffffff;
                              text-decoration:none;border-radius:8px;">
                        Reset password
                    </a>
                </p>
                <p>This link expires in one hour.</p>
                <p>If you did not request this, you can ignore this email.</p>
                <p style="color:#64748b;font-size:13px;">
                    Campus OS
                </p>
            </div>
        """,
        "text": (
            "Reset your Campus OS password\n\n"
            f"Open this link to reset your password: {reset_url}\n\n"
            "This link expires in one hour. If you did not request "
            "this, you can ignore this email."
        ),
    })

    if not getattr(response, "id", None):
        raise RuntimeError("Resend did not return an email ID.")

    return response.id




def send_verification_code_email(recipient: str, code: str) -> str:
    api_key = current_app.config.get("RESEND_API_KEY")
    sender = current_app.config.get("MAIL_FROM")

    if not api_key:
        raise RuntimeError("Resend API key is not configured.")

    if not sender:
        raise RuntimeError("Email sender is not configured.")

    if len(code) != 6 or not code.isdigit():
        raise ValueError("Verification code must contain six digits.")

    resend.api_key = api_key

    response = resend.Emails.send({
        "from": sender,
        "to": [recipient],
        "subject": "Your Campus OS verification code",
        "html": f"""
            <div style="font-family:Arial,sans-serif;max-width:560px;
                        margin:auto;color:#172033;">
                <h2>Verify your Campus OS email</h2>
                <p>Enter this code in Campus OS to verify your email address:</p>
                <div style="margin:24px 0;padding:18px;
                            background:#f1f5f9;border-radius:12px;
                            text-align:center;">
                    <span style="font-size:32px;font-weight:700;
                                 letter-spacing:10px;color:#172033;">
                        {code}
                    </span>
                </div>
                <p>This code expires in <strong>5 minutes</strong>.</p>
                <p>If you did not create a Campus OS account, you can ignore this email.</p>
                <p style="color:#64748b;font-size:13px;">Campus OS</p>
            </div>
        """,
        "text": (
            "Verify your Campus OS email\n\n"
            f"Your verification code is: {code}\n\n"
            "This code expires in 5 minutes. "
            "If you did not create an account, you can ignore this email."
        ),
    })

    if not getattr(response, "id", None):
        raise RuntimeError("Resend did not return an email ID.")

    return response.id
