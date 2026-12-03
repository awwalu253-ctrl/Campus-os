from urllib.parse import urlparse

from flask import (
    Blueprint, render_template, redirect, url_for, flash, request, current_app, session,
)
from flask_login import login_user, logout_user, login_required, current_user

from app.extensions import db, limiter
from app.auth.forms import (RegisterForm, LoginForm, ResetForm, ForgotForm, ResendVerificationForm, VerifyEmailForm)
from app.auth.email import send_password_reset_email, send_verification_code_email
from resend.exceptions import ResendError
from app.auth import services
from app.core.audit import log

bp = Blueprint("auth", __name__, url_prefix="/auth")


def _safe_next(target: str | None) -> str | None:
    """Only allow unambiguous, local absolute-path redirects."""
    if (
        not target
        or not target.startswith("/")
        or target.startswith("//")
        or "\\" in target
        or any(ord(char) < 32 for char in target)
    ):
        return None

    parsed = urlparse(target)
    if parsed.netloc or parsed.scheme:
        return None

    return target

@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("20 per hour", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("web.home"))

    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        phone = (form.phone.data or "").strip() or None

        if services.User.query.filter_by(email=email).first():
            flash("An account with that email already exists.", "error")
        elif phone and services.User.query.filter_by(phone=phone).first():
            flash("An account with that phone number already exists.", "error")
        else:
            try:
                user = services.create_user(
                    email=email,
                    password=form.password.data,
                    display_name=form.display_name.data,
                    phone=phone,
                    email_verified=False,
                )
                log(user.id, "user.register", "user", user.id)
                code, _cooldown = services.issue_email_verification_code(user)

                if code is None:
                    raise RuntimeError("Could not issue an email verification code.")

                db.session.commit()
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Registration failed")
                flash(
                    "Something went wrong creating your account. Please try again.",
                    "error",
                )
            else:
                try:
                    send_verification_code_email(user.email, code)
                except Exception:
                    current_app.logger.exception(
                        "Registration verification email delivery failed."
                    )

                flash(
                    "Your account has been created. Enter the six-digit verification "
                    "code sent to your email. The code expires in 5 minutes.",
                    "info",
                )
                return redirect(url_for("auth.verify_email", email=user.email))

    return render_template("pages/auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("30 per hour", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("web.home"))

    form = LoginForm()
    if form.validate_on_submit():
        user = services.authenticate(form.email.data, form.password.data)
        if not user:
            flash("Invalid email or password.", "error")
        elif user.email_verified_at is None:
            flash(
                "Please verify your email before signing in. "
                "Enter your verification code or request a new one.",
                "warning",
            )
        else:
            try:
                token = services.create_login_session(
                    user, request.remote_addr, request.user_agent.string
                )
                session.clear()
                session.permanent = form.remember.data
                session["campus_os_session_token"] = token

                if not login_user(user, remember=form.remember.data):
                    raise RuntimeError("Login session could not be established.")

                db.session.commit()
            except Exception:
                db.session.rollback()
                session.clear()
                current_app.logger.exception("Login failed while creating session")
                flash("Unable to sign in. Please try again.", "error")
                return render_template("pages/auth/login.html", form=form)

            nxt = _safe_next(request.args.get("next"))
            if nxt:
                return redirect(nxt)

            if user.role in ("platform_admin", "campus_admin", "moderator"):
                return redirect(url_for("admin.dashboard"))

            if not user.has_onboarded:
                return redirect(url_for("universities.onboarding"))

            return redirect(url_for("web.home"))

    return render_template("pages/auth/login.html", form=form)


@bp.route("/verify-email", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def verify_email():
    form = VerifyEmailForm()

    if request.method == "GET":
        form.email.data = request.args.get("email", "").strip().lower()

    if form.validate_on_submit():
        try:
            verified = services.verify_email_verification_code(
                form.email.data.strip().lower(),
                form.code.data.strip(),
            )

            # Commit even when verification fails, because incorrect
            # attempts must be persisted.
            db.session.commit()

        except Exception:
            db.session.rollback()
            current_app.logger.exception("Email verification failed.")
            flash("Unable to verify your email right now. Please try again.", "error")
            return render_template("pages/auth/verify_email.html", form=form)

        if verified:
            flash("Your email has been verified. You can now sign in.", "success")
            return redirect(url_for("auth.login"))

        flash(
            "That code is invalid, expired, or has reached its attempt limit. "
            "Request a new code and try again.",
            "error",
        )

    return render_template(
        "pages/auth/verify_email.html",
        form=form,
    )


@bp.route("/resend-verification", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def resend_verification():
    form = ResendVerificationForm()

    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        code = None

        try:
            user = (
                services.User.query
                .filter_by(email=email)
                .with_for_update()
                .first()
            )

            if (
                user
                and not user.is_deleted
                and user.status == "active"
                and user.email_verified_at is None
            ):
                code, _cooldown = services.issue_email_verification_code(user)

            # Commit before sending so a delivery failure doesn't undo
            # the newly issued code.
            db.session.commit()

            if code is not None:
                send_verification_code_email(user.email, code)

        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "Verification code resend failed."
            )

        flash(
            "If an active unverified account exists for that email, "
            "a verification code will be sent. If you recently requested "
            "one, wait 60 seconds before trying again.",
            "info",
        )
        return redirect(url_for("auth.resend_verification"))

    return render_template(
        "pages/auth/resend_verification.html",
        form=form,
    )


@bp.post("/logout")
@login_required
def logout():
    services.revoke_login_session(session.get("campus_os_session_token"))
    logout_user()
    session.pop("campus_os_session_token", None)
    db.session.commit()
    flash("Signed out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/forgot", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def forgot():
    form = ForgotForm()

    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = services.User.query.filter_by(email=email).first()

        if user and not user.is_deleted and user.status == "active":
            try:
                public_url = current_app.config.get("PUBLIC_BASE_URL", "")

                is_local = public_url.startswith((
                    "http://127.0.0.1:5000",
                    "http://localhost:5000",
                ))

                if not public_url.startswith("https://") and not is_local:
                    raise RuntimeError("PUBLIC_BASE_URL is not configured.")

                token = services.issue_reset_token(user)
                db.session.commit()

                reset_path = url_for("auth.reset", token=token)
                reset_url = f"{public_url}{reset_path}"

                send_password_reset_email(user.email, reset_url)

            except (ResendError, RuntimeError):
                current_app.logger.exception(
                    "Password reset email delivery failed."
                )

        flash(
            "If an account exists for that email, "
            "a password reset link will be sent shortly.",
            "info",
        )
        return redirect(url_for("auth.forgot"))

    return render_template("pages/auth/forgot.html", form=form)

@bp.route("/reset/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def reset(token):
    user = services.validate_reset_token(token)
    if not user:
        flash("That reset link is invalid or has expired.", "error")
        return redirect(url_for("auth.forgot"))

    form = ResetForm()
    if form.validate_on_submit():
        user = services.consume_reset_token(token)
        if not user:
            flash("That reset link is invalid or has expired.", "error")
            return redirect(url_for("auth.forgot"))

        services.set_password(user, form.password.data)
        services.revoke_all_login_sessions(user)
        log(user.id, "user.password_reset", "user", user.id)
        db.session.commit()
        flash("Password updated. Please sign in.", "info")
        return redirect(url_for("auth.login"))

    return render_template("pages/auth/reset.html", form=form, token=token)
