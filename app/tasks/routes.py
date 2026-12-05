
"""Tasks blueprint — authenticated, owner-scoped CRUD.

Every route requires login. Every task access filters by
(current_user.id, task_id) so ownership is enforced by the query itself.

Tasks linked to an accessible Study course return to that course after
editing, completing, reopening, or deleting. Personal tasks return to
the Tasks index.
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app.extensions import db
from app.tasks.forms import TaskForm
from app.tasks.models import Task


bp = Blueprint("tasks", __name__, url_prefix="/tasks")


def _get_owned_task(task_id):
    """Return the task if it belongs to current_user, otherwise 404."""
    task = Task.query.filter_by(
        id=task_id,
        user_id=current_user.id,
    ).first()

    if task is None:
        abort(404)

    return task


def _task_return_url(task):
    """Return to the linked course if it is still accessible.

    Personal tasks, archived courses, inaccessible courses, and users
    without a valid student profile return to the Tasks index.
    """
    if not task.course_id:
        return url_for("tasks.index")

    profile = current_user.profile

    if not profile or not profile.university_id:
        return url_for("tasks.index")

    # Import locally to avoid unnecessary circular imports.
    from app.study.models import StudyCourse

    course = StudyCourse.query.filter_by(
        id=task.course_id,
        user_id=current_user.id,
        university_id=profile.university_id,
        is_archived=False,
    ).first()

    if course is None:
        return url_for("tasks.index")

    return url_for(
        "study.course_detail",
        course_id=course.id,
    )


@bp.get("/")
@login_required
def index():
    """List the current user's tasks with Lagos-local date filters."""
    today = datetime.now(ZoneInfo("Africa/Lagos")).date()

    active_query = Task.query.filter_by(
        user_id=current_user.id,
        completed_at=None,
    )

    completed_query = Task.query.filter(
        Task.user_id == current_user.id,
        Task.completed_at.isnot(None),
    )

    # Summary counts always describe the complete task list,
    # not just the currently selected filter.
    summary = {
        "active": active_query.count(),
        "today": active_query.filter(
            Task.due_at == today,
        ).count(),
        "overdue": active_query.filter(
            Task.due_at.isnot(None),
            Task.due_at < today,
        ).count(),
        "completed": completed_query.count(),
    }

    selected_filter = (
        request.args.get("filter") or "all"
    ).strip().lower()

    if selected_filter not in {
        "all",
        "today",
        "upcoming",
        "overdue",
        "completed",
    }:
        selected_filter = "all"

    # Keep the legacy URL working:
    # /tasks/?show=all displays both active and completed tasks.
    legacy_show_all = (
        request.args.get("show") == "all"
        and "filter" not in request.args
    )

    if selected_filter == "completed":
        query = completed_query

    elif legacy_show_all:
        query = Task.query.filter_by(
            user_id=current_user.id,
        )

    else:
        query = active_query

        if selected_filter == "today":
            query = query.filter(
                Task.due_at == today,
            )

        elif selected_filter == "upcoming":
            query = query.filter(
                Task.due_at > today,
            )

        elif selected_filter == "overdue":
            query = query.filter(
                Task.due_at.isnot(None),
                Task.due_at < today,
            )

    tasks = query.order_by(
        Task.completed_at.is_(None).desc(),
        Task.due_at.is_(None).asc(),
        Task.due_at.asc(),
        Task.created_at.desc(),
    ).all()

    return render_template(
        "pages/tasks/index.html",
        tasks=tasks,
        summary=summary,
        selected_filter=selected_filter,
        today=today,
        show_completed=selected_filter == "completed",
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    """Create a personal task."""
    form = TaskForm()

    if form.validate_on_submit():
        task = Task(
            user_id=current_user.id,
            title=form.title.data.strip(),
            description=(form.description.data or "").strip() or None,
            due_at=form.due_at.data,
            due_time=form.due_time.data if form.due_at.data else None,
            reminder_minutes=form.reminder_minutes.data,
            category=form.category.data,
            priority=form.priority.data,
        )

        db.session.add(task)
        db.session.commit()

        flash("Task created.", "success")

        return redirect(_task_return_url(task))

    return render_template(
        "pages/tasks/new.html",
        form=form,
    )


@bp.route("/<task_id>/edit", methods=["GET", "POST"])
@login_required
def edit(task_id):
    """Display and update an owned task."""
    task = _get_owned_task(task_id)
    form = TaskForm(obj=task)

    if form.validate_on_submit():
        task.title = form.title.data.strip()
        task.description = (
            (form.description.data or "").strip() or None
        )
        task.due_at = form.due_at.data
        task.due_time = (
            form.due_time.data if form.due_at.data else None
        )
        task.reminder_minutes = form.reminder_minutes.data
        task.category = form.category.data
        task.priority = form.priority.data

        db.session.commit()

        flash("Task updated.", "success")

        return redirect(_task_return_url(task))

    return render_template(
        "pages/tasks/edit.html",
        form=form,
        task=task,
        return_url=_task_return_url(task),
    )


@bp.post("/<task_id>/complete")
@login_required
def complete(task_id):
    """Mark an owned task as complete.

    Idempotent: repeated requests do not overwrite the original
    completion timestamp.
    """
    task = _get_owned_task(task_id)

    if task.completed_at is None:
        task.completed_at = datetime.now(timezone.utc)
        db.session.commit()
        flash("Task completed.", "success")

    return redirect(_task_return_url(task))


@bp.post("/<task_id>/uncomplete")
@login_required
def uncomplete(task_id):
    """Reopen an owned task. Repeated requests are harmless."""
    task = _get_owned_task(task_id)

    if task.completed_at is not None:
        task.completed_at = None
        db.session.commit()
        flash("Task reopened.", "success")

    return redirect(_task_return_url(task))


@bp.post("/<task_id>/delete")
@login_required
def delete(task_id):
    """Permanently delete an owned task."""
    task = _get_owned_task(task_id)
    destination = _task_return_url(task)

    db.session.delete(task)
    db.session.commit()

    flash("Task deleted.", "info")
    return redirect(destination)
