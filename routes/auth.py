import time
from functools import wraps

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from geocode import GeocodeError, locate
from forms import LoginForm, PasswordChangeForm, RegisterForm
from models import Store, User, db

bp = Blueprint("auth", __name__)


@bp.before_app_request
def load_user():
    user_id = session.get("user_id")
    g.user = db.session.get(User, user_id) if user_id else None


def home_for(user):
    return url_for("admin.index" if user.role == "admin" else "store.dashboard")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user:
            flash("請先登入。", "error")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


def _attempts():
    return current_app.extensions.setdefault("login_attempts", {})


def _attempt_key(email):
    return f"{request.remote_addr}|{email}"


def _recent_failures(key):
    window = current_app.config.get("LOGIN_LOCK_SECONDS", 600)
    cutoff = time.monotonic() - window
    recent = [t for t in _attempts().get(key, []) if t > cutoff]
    _attempts()[key] = recent
    return recent


def login_locked(email):
    return len(_recent_failures(_attempt_key(email))) >= current_app.config.get("LOGIN_MAX_FAILURES", 5)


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
    if g.user:
        return redirect(home_for(g.user))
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
            try:
                found = locate(user.store.address)
            except GeocodeError:
                found = None  # 定位失敗不影響註冊，之後可在店家設定標示。
            if found:
                user.store.latitude, user.store.longitude = found["latitude"], found["longitude"]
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
    if g.user:
        return redirect(home_for(g.user))
    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if login_locked(email):
            flash("嘗試登入次數過多，請 10 分鐘後再試。", "error")
            return render_template("auth/login.html", form=form), 429
        user = db.session.scalar(select(User).where(User.email == email))
        if user and user.check_password(form.password.data):
            _attempts().pop(_attempt_key(email), None)
            session.clear()
            session["user_id"] = user.id
            return redirect(home_for(user))
        _attempts().setdefault(_attempt_key(email), []).append(time.monotonic())
        flash("Email 或密碼不正確。", "error")
    return render_template("auth/login.html", form=form)


@bp.post("/logout")
def logout():
    session.clear()
    flash("已登出。", "success")
    return redirect(url_for("public.index"))


@bp.route("/account/password", methods=["GET", "POST"])
@login_required
def password():
    form = PasswordChangeForm()
    if form.validate_on_submit():
        if not g.user.check_password(form.current_password.data):
            form.current_password.errors.append("目前密碼不正確。")
        elif form.current_password.data == form.new_password.data:
            form.new_password.errors.append("新密碼不可與目前密碼相同。")
        else:
            g.user.set_password(form.new_password.data)
            db.session.commit()
            flash("密碼已更新。", "success")
            return redirect(home_for(g.user))
    return render_template("auth/password.html", form=form)
