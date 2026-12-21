from datetime import timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from forms import ActionForm
from models import Product, Store, User, db, product_status_conditions, taipei_now
from routes.auth import role_required

bp = Blueprint("admin", __name__, url_prefix="/admin")

STORE_STATUS = {"": "全部", "pending": "待審核", "approved": "已通過", "rejected": "已拒絕"}
PRODUCT_STATUS = {"": "全部", "selling": "販售中", "soldout": "已售完", "expired": "已截止", "inactive": "已下架"}


def back_to(endpoint):
    """Return to the same filtered list after an action."""
    target = request.form.get("next", "")
    if target.startswith("/admin/") and not target.startswith("//"):
        return redirect(target)
    return redirect(url_for(endpoint))


@bp.get("/")
@role_required("admin")
def index():
    today = taipei_now().replace(hour=0, minute=0, second=0, microsecond=0)
    counts = {
        "stores": db.session.scalar(select(func.count(Store.id))),
        "pending": db.session.scalar(select(func.count(Store.id)).where(Store.approval_status == "pending")),
        "products": db.session.scalar(select(func.count(Product.id))),
        "selling": db.session.scalar(select(func.count(Product.id)).join(Store).where(
            Store.approval_status == "approved", *product_status_conditions("selling"))),
        "removed": db.session.scalar(select(func.count(Product.id)).where(Product.status == "removed")),
        "new_week": db.session.scalar(select(func.count(Product.id)).where(Product.created_at >= today - timedelta(days=6))),
    }
    pending = db.session.scalars(select(Store).options(joinedload(Store.user)).where(Store.approval_status == "pending")
                                 .order_by(Store.created_at.asc()).limit(5)).all()
    return render_template("admin/index.html", counts=counts, pending=pending, action=ActionForm())


@bp.get("/stores")
@role_required("admin")
def stores():
    status = request.args.get("status", "")
    if status not in STORE_STATUS:
        status = ""
    keyword = request.args.get("q", "").strip()[:100]
    query = select(Store).options(joinedload(Store.user)).join(User)
    if status:
        query = query.where(Store.approval_status == status)
    if keyword:
        query = query.where(Store.store_name.contains(keyword, autoescape=True)
                            | User.email.contains(keyword, autoescape=True)
                            | Store.address.contains(keyword, autoescape=True))
    query = query.order_by(Store.created_at.desc(), Store.id.desc())
    pagination = db.paginate(query, per_page=8, error_out=False)
    return render_template("admin/stores.html", stores=pagination.items, pagination=pagination, action=ActionForm(),
                           status=status, keyword=keyword, status_filters=STORE_STATUS)


@bp.get("/products")
@role_required("admin")
def products():
    status = request.args.get("status", "")
    if status not in PRODUCT_STATUS:
        status = ""
    keyword = request.args.get("q", "").strip()[:100]
    query = (select(Product).join(Store).options(joinedload(Product.store), joinedload(Product.category))
             .where(*product_status_conditions(status)))
    if keyword:
        query = query.where(Product.product_name.contains(keyword, autoescape=True)
                            | Store.store_name.contains(keyword, autoescape=True))
    query = query.order_by(Product.created_at.desc(), Product.id.desc())
    pagination = db.paginate(query, per_page=8, error_out=False)
    return render_template("admin/products.html", products=pagination.items, pagination=pagination,
                           action=ActionForm(), status=status, keyword=keyword, status_filters=PRODUCT_STATUS)


@bp.post("/stores/<int:store_id>/<decision>")
@role_required("admin")
def review(store_id, decision):
    if not ActionForm().validate_on_submit():
        abort(400)
    if decision not in ("approve", "reject"):
        abort(404)
    store = db.get_or_404(Store, store_id)
    if decision == "reject":
        reason = " ".join(request.form.get("reason", "").split())[:200]
        if not reason:
            flash("拒絕店家申請時，請填寫理由讓店家知道如何修正。", "error")
            return back_to("admin.stores")
        store.approval_status = "rejected"
        store.rejection_reason = reason
    else:
        store.approval_status = "approved"
        store.rejection_reason = None
    db.session.commit()
    flash(f"已{'通過' if decision == 'approve' else '拒絕'}「{store.store_name}」的申請。", "success")
    return back_to("admin.stores")


@bp.post("/products/<int:product_id>/remove")
@role_required("admin")
def remove(product_id):
    if not ActionForm().validate_on_submit():
        abort(400)
    product = db.get_or_404(Product, product_id)
    product.status = "removed"
    db.session.commit()
    flash("商品已由管理員下架。", "success")
    return back_to("admin.products")


@bp.post("/products/<int:product_id>/restore")
@role_required("admin")
def restore(product_id):
    if not ActionForm().validate_on_submit():
        abort(400)
    product = db.get_or_404(Product, product_id)
    if product.status == "removed":
        product.status = "inactive"
        db.session.commit()
        flash("已解除管理員下架；商品目前為店家下架狀態，由店家決定是否重新上架。", "success")
    return back_to("admin.products")
