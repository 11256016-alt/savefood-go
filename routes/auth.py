from functools import wraps

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from forms import LoginForm, RegisterForm
from models import Store, User, db

bp = Blueprint("auth", __name__)


@bp.before_app_request
def load_user():
    user_id = session.get("user_id")
    g.user = db.session.get(User, user_id) if user_id else None


def role_required(role):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user:
                flash("請先登入。", "error")
                return redirect(url_for("auth.login"))
            if g.user.role != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


@bp.route("/register", methods=["GET", "POST"])
def register():
    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if db.session.scalar(select(User.id).where(User.email == email)):
            form.email.errors.append("此 Email 已註冊。")
        else:
            user = User(email=email, role="store")
            user.set_password(form.password.data)
            user.store = Store(store_name=form.store_name.data.strip(), contact_name=form.contact_name.data.strip(),
                               phone=form.phone.data.strip(), store_type=form.store_type.data,
                               address=form.address.data.strip(), business_hours=form.business_hours.data.strip())
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                form.email.errors.append("此 Email 已註冊。")
            else:
                flash("註冊成功！登入後可查看審核進度。", "success")
                return redirect(url_for("auth.login"))
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        user = db.session.scalar(select(User).where(User.email == form.email.data.strip().lower()))
        if user and user.check_password(form.password.data):
            session.clear()
            session["user_id"] = user.id
            return redirect(url_for("admin.index" if user.role == "admin" else "store.dashboard"))
        flash("Email 或密碼不正確。", "error")
    return render_template("auth/login.html", form=form)


@bp.post("/logout")
def logout():
    session.clear()
    flash("已登出。", "success")
    return redirect(url_for("public.index"))
