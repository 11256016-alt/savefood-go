from flask import Blueprint, abort, flash, redirect, render_template, url_for
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from forms import ActionForm
from models import Product, Store, db
from routes.auth import role_required

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/")
@role_required("admin")
def index():
    counts = {
        "stores": db.session.scalar(select(func.count(Store.id))),
        "pending": db.session.scalar(select(func.count(Store.id)).where(Store.approval_status == "pending")),
        "products": db.session.scalar(select(func.count(Product.id))),
    }
    return render_template("admin/index.html", counts=counts)


@bp.get("/stores")
@role_required("admin")
def stores():
    query = select(Store).options(joinedload(Store.user)).order_by(Store.created_at.desc(), Store.id.desc())
    pagination = db.paginate(query, per_page=8, error_out=False)
    return render_template("admin/stores.html", stores=pagination.items, pagination=pagination, action=ActionForm())


@bp.get("/products")
@role_required("admin")
def products():
    query = (select(Product).options(joinedload(Product.store), joinedload(Product.category))
             .order_by(Product.created_at.desc(), Product.id.desc()))
    pagination = db.paginate(query, per_page=8, error_out=False)
    return render_template("admin/products.html", products=pagination.items, pagination=pagination, action=ActionForm())


@bp.post("/stores/<int:store_id>/<decision>")
@role_required("admin")
def review(store_id, decision):
    if not ActionForm().validate_on_submit():
        abort(400)
    if decision not in ("approve", "reject"):
        abort(404)
    store = db.get_or_404(Store, store_id)
    store.approval_status = "approved" if decision == "approve" else "rejected"
    db.session.commit()
    flash("店家審核狀態已更新。", "success")
    return redirect(url_for("admin.stores"))


@bp.post("/products/<int:product_id>/remove")
@role_required("admin")
def remove(product_id):
    if not ActionForm().validate_on_submit():
        abort(400)
    product = db.get_or_404(Product, product_id)
    product.status = "removed"
    db.session.commit()
    flash("商品已由管理員下架。", "success")
    return redirect(url_for("admin.products"))
