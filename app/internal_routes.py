"""Authenticated internal endpoints for scheduled jobs."""

import hmac
import os

from flask import Blueprint, current_app, jsonify, request
from app.extensions import csrf, db

bp = Blueprint("internal", __name__, url_prefix="/internal")


@bp.post("/run-timed-reminders")
@csrf.exempt
def run_timed_reminders():
    expected = os.getenv("SCHEDULER_SECRET", "")

    if not expected:
        return jsonify(error="Scheduler not configured"), 503

    supplied = request.headers.get("Authorization", "")

    if not hmac.compare_digest(supplied, f"Bearer {expected}"):
        return jsonify(error="Unauthorized"), 401

    try:
        from app.tasks.services import send_timed_task_reminders

        result = send_timed_task_reminders()
        return jsonify(status="ok", result=result), 200

    except Exception:
        db.session.rollback()
        current_app.logger.exception("Timed reminder scheduler endpoint failed.")
        return jsonify(error="Scheduled job failed"), 500

    finally:
        db.session.remove()
