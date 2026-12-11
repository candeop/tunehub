from flask import jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf, validate_csrf
from splent_framework.utils.form_helpers import form_error, form_success
from wtforms.validators import ValidationError

from app.features.auth.services import AuthenticationService
from app.features.profile import profile_bp
from app.features.profile.forms import UserProfileForm
from app.features.profile.services import UserProfileService

authentication_service = AuthenticationService()
user_profile_service = UserProfileService()


@profile_bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    profile = authentication_service.get_authenticated_user_profile()
    if not profile:
        return redirect(url_for("public.index"))

    # obj=profile prefills the form on GET; on POST it backfills any field
    # absent from the submitted data, so a partial edit keeps stored values.
    form = UserProfileForm(obj=profile)
    if request.method == "POST":
        result, errors = user_profile_service.update_profile(profile.id, form)
        if errors:
            return form_error("profile/edit.html", form, errors)
        return form_success("profile.edit_profile", "Profile updated successfully")

    return render_template("profile/edit.html", form=form)


@profile_bp.route("/profile/summary")
@login_required
def my_profile():
    page = request.args.get("page", 1, type=int)
    summary = user_profile_service.summary_for_user(current_user.id, page)
    return render_template(
        "profile/summary.html",
        user_profile=current_user.profile,
        user=current_user,
        **summary,
    )


@profile_bp.route("/profile/sessions", methods=["GET"])
@login_required
def get_sessions():
    sessions = authentication_service.get_active_sessions()

    if sessions is None:
        return jsonify({"error": "Invalid session"}), 401

    response = jsonify(
        {
            "sessions": sessions,
            "csrf_token": generate_csrf(),
        }
    )
    response.headers["Cache-Control"] = "no-store"

    return response, 200


@profile_bp.route("/profile/sessions/<int:session_id>/revoke", methods=["POST"])
@login_required
def revoke_session(session_id):
    try:
        validate_csrf(request.headers.get("X-CSRFToken"))
    except ValidationError:
        return jsonify({"error": "Invalid CSRF token"}), 400

    result = authentication_service.revoke_other_session(session_id)

    if result == "unauthenticated":
        return jsonify({"error": "Invalid session"}), 401

    if result == "not_found":
        return jsonify({"error": "Session not found"}), 404

    if result == "current_session":
        return jsonify({"error": "Cannot revoke current session"}), 409

    return jsonify({"message": "Session revoked successfully"}), 200


@profile_bp.route("/profile/sessions/revoke-others", methods=["POST"])
@login_required
def revoke_other_sessions():
    try:
        validate_csrf(request.headers.get("X-CSRFToken"))
    except ValidationError:
        return jsonify({"error": "Invalid CSRF token"}), 400

    revoked_count = authentication_service.revoke_other_sessions()

    if revoked_count is None:
        return jsonify({"error": "Invalid session"}), 401

    return (
        jsonify(
            {
                "message": "Other sessions revoked successfully",
                "revoked_count": revoked_count,
            }
        ),
        200,
    )


@profile_bp.route("/profile/sessions/manage")
@login_required
def manage_sessions():
    return render_template("profile/sessions.html")
