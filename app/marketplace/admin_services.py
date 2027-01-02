
"""Admin services for marketplace business profile review."""

from datetime import datetime, timezone

from sqlalchemy import select

from app.core.audit import log as audit_log
from app.extensions import db
from app.marketplace.models import BusinessProfile
from app.models.staff import StaffCampusAssignment


_REVIEWER_ROLES = {"campus_admin", "platform_admin"}


def _require_reviewer(user):
    if (
        not user
        or not user.is_authenticated
        or not user.is_active
        or user.role not in _REVIEWER_ROLES
    ):
        raise PermissionError("You cannot review business profiles.")


def _assigned_campus_ids(user):
    if user.role == "platform_admin":
        return None

    rows = db.session.execute(
        select(StaffCampusAssignment.campus_id).where(
            StaffCampusAssignment.user_id == user.id,
            StaffCampusAssignment.is_active.is_(True),
        )
    ).scalars().all()

    return set(rows)

def _require_business_access(business, reviewer):
    """Ensure the reviewer is authorized for this business's campus."""
    _require_reviewer(reviewer)

    if reviewer.role == "platform_admin":
        return

    if (
        business.campus_id is None
        or business.campus_id not in _assigned_campus_ids(reviewer)
    ):
        raise PermissionError(
            "You cannot review businesses outside your assigned campuses."
        )

def review_queue(reviewer, *, campus_id=None):
    """Return pending profiles the reviewer is authorized to review."""
    _require_reviewer(reviewer)

    stmt = (
        select(BusinessProfile)
        .where(BusinessProfile.status == "pending")
        .order_by(
            BusinessProfile.submitted_at.asc(),
            BusinessProfile.created_at.asc(),
        )
    )

    if reviewer.role == "platform_admin":
        if campus_id:
            stmt = stmt.where(BusinessProfile.campus_id == campus_id)

    else:
        assigned_ids = _assigned_campus_ids(reviewer)

        # Campus admins cannot review profiles without an assigned campus.
        if not assigned_ids:
            return []

        if campus_id:
            if campus_id not in assigned_ids:
                raise PermissionError("This campus is not assigned to you.")

            stmt = stmt.where(BusinessProfile.campus_id == campus_id)
        else:
            stmt = stmt.where(
                BusinessProfile.campus_id.in_(assigned_ids)
            )

    return list(db.session.execute(stmt).scalars().all())


def get_business_for_review(*, business_id, reviewer):
    """Return a pending profile only if the reviewer has campus access."""
    _require_reviewer(reviewer)

    business = db.session.execute(
        select(BusinessProfile).where(
            BusinessProfile.id == business_id,
            BusinessProfile.status == "pending",
        )
    ).scalar_one_or_none()

    if business is None:
        return None

    if reviewer.role == "platform_admin":
        return business

    if business.campus_id is None:
        return None

    if business.campus_id not in _assigned_campus_ids(reviewer):
        return None

    return business


def approve_business(*, business, reviewer):
    """Approve a pending business profile and record the decision."""
    _require_business_access(business, reviewer)

    if business.status != "pending":
        raise ValueError("This business is no longer awaiting review.")

    before = {
        "status": business.status,
        "rejection_reason": business.rejection_reason,
    }

    now = datetime.now(timezone.utc)

    business.status = "approved"
    business.reviewed_by = reviewer.id
    business.reviewed_at = now
    business.rejection_reason = None

    audit_log(
        reviewer.id,
        "marketplace_business_approved",
        "marketplace_business_profile",
        business.id,
        before=before,
        after={
            "status": business.status,
            "reviewed_by": reviewer.id,
            "reviewed_at": now.isoformat(),
        },
    )


def reject_business(*, business, reviewer, reason):
    """Reject a pending business profile with a mandatory reason."""
    _require_business_access(business, reviewer)

    if business.status != "pending":
        raise ValueError("This business is no longer awaiting review.")

    reason = (reason or "").strip()

    if not reason:
        raise ValueError("A rejection reason is required.")

    if len(reason) > 1000:
        raise ValueError("The rejection reason cannot exceed 1000 characters.")

    before = {
        "status": business.status,
        "rejection_reason": business.rejection_reason,
    }

    now = datetime.now(timezone.utc)

    business.status = "rejected"
    business.reviewed_by = reviewer.id
    business.reviewed_at = now
    business.rejection_reason = reason

    audit_log(
        reviewer.id,
        "marketplace_business_rejected",
        "marketplace_business_profile",
        business.id,
        before=before,
        after={
            "status": business.status,
            "reviewed_by": reviewer.id,
            "reviewed_at": now.isoformat(),
            "rejection_reason": reason,
        },
    )
