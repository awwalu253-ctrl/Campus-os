"""Run Campus OS scheduled jobs without a Celery broker."""

import argparse
import logging
import os
import sys

from app import create_app
from app.extensions import db


logger = logging.getLogger("campus_os.scheduled")


def run_job(job: str) -> dict:
    """Run one scheduled service inside the production Flask context."""

    app = create_app("production")

    with app.app_context():
        try:
            if job == "pulse":
                from app.pulse.services import sweep_expired
                result = sweep_expired()

            elif job == "reminders":
                from app.tasks.services import send_task_reminders
                result = send_task_reminders()

            elif job == "deadline-reminders":
                from app.tasks.services import send_timed_task_reminders
                result = send_timed_task_reminders()

            else:
                raise ValueError(f"Unsupported scheduled job: {job}")

            logger.info("Scheduled job '%s' completed: %s", job, result)
            return result

        except Exception:
            db.session.rollback()
            logger.exception("Scheduled job '%s' failed.", job)
            raise

        finally:
            db.session.remove()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Campus OS scheduled maintenance jobs."
    )
    parser.add_argument(
        "job",
        choices=("pulse", "reminders", "deadline-reminders"),
        help="The scheduled job to execute.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    required = ("DATABASE_URL", "SECRET_KEY")
    missing = [name for name in required if not os.getenv(name)]

    if missing:
        logger.error(
            "Missing required environment variables: %s",
            ", ".join(missing),
        )
        return 1

    if (
        os.getenv("PUSH_ENABLED", "true").lower() in ("1", "true", "yes", "on")
        and not os.getenv("VAPID_PRIVATE_KEY")
    ):
        logger.warning(
            "PUSH_ENABLED is true but VAPID_PRIVATE_KEY is missing. "
            "Notifications may be created without Web Push delivery."
        )

    try:
        run_job(args.job)
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(main())
