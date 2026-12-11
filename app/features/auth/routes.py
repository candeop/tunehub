from flask import redirect, render_template, request, url_for
from flask_login import current_user

from app.features.auth import auth_bp
from app.features.auth.forms import LoginForm, SignupForm
from app.features.auth.services import AuthenticationService
from app.features.profile.services import UserProfileService

authentication_service = AuthenticationService()
user_profile_service = UserProfileService()


@auth_bp.route("/signup/", methods=["GET", "POST"])
def show_signup_form():
    if current_user.is_authenticated:
        return redirect(url_for("public.index"))

    form = SignupForm()
    if form.validate_on_submit():
        email = form.email.data
        if not authentication_service.is_email_available(email):
            form.email.errors.append("This email is already in use.")
            return render_template("auth/signup_form.html", form=form)

        user = authentication_service.create_with_profile(**form.data)

        if not authentication_service.start_session(user, remember=True):
            return redirect(url_for("auth.login"))

        return redirect(url_for("public.index"))

    return render_template("auth/signup_form.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("public.index"))

    form = LoginForm()
    if request.method == "POST" and form.validate_on_submit():
        if authentication_service.login(
            form.email.data,
            form.password.data,
            remember=form.remember_me.data,
        ):
            return redirect(url_for("public.index"))
        return render_template(
            "auth/login_form.html",
            form=form,
            error="Incorrect email or password.",
        )

    return render_template("auth/login_form.html", form=form)


@auth_bp.route("/logout")
def logout():
    authentication_service.logout()
    return redirect(url_for("public.index"))
