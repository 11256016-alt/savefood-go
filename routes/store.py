from datetime import timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select
from wtforms.fields.choices import SelectChoice

from geocode import GeocodeError, locate, parse_address
from images import delete_image_if_unused, save_image
from forms import ActionForm, ProductForm, StoreSettingsForm
from models import Category, Product, db, product_status_conditions, taipei_now
from routes.auth import role_required

bp = Blueprint("store", __name__, url_prefix="/store")


def approved_store():
    store = g.user.store
    if not store or store.approval_status != "approved":
        abort(403)
    return store


def owned_product(product_id):
    product = db.get_or_404(Product, product_id)
    if not g.user.store or product.store_id != g.user.store.id:
        abort(403)
    return product


@bp.get("/")
@role_required("store")
def dashboard():
    store = g.user.store
    if not store:
        abort(403)
    products = db.session.scalars(select(Product).where(Product.store_id == store.id)
                                  .order_by(Product.sale_end_datetime.asc())).all()
    counts = {"total": len(products),
              "selling": sum(p.display_status == "販售中" for p in products),
              "sold_out": sum(p.display_status == "售完" for p in products),
              "expired": sum(p.status == "active" and p.is_expired for p in products)}
    alerts = {
        "urgent": [p for p in products if p.is_urgent],
        "low": [p for p in products if p.is_low_stock and not p.is_urgent and not p.is_expired],
        "expired": [p for p in products if p.status == "active" and p.is_expired],
    }
    return render_template("store/dashboard.html", store=store, counts=counts, alerts=alerts)


STATUS_FILTERS = {"": "全部", "selling": "販售中", "soldout": "已售完", "expired": "已截止", "inactive": "已下架"}


@bp.get("/products")
@role_required("store")
def products():
    store = g.user.store
    if not store:
        abort(403)
    status = request.args.get("status", "")
    if status not in STATUS_FILTERS:
        status = ""
    keyword = request.args.get("q", "").strip()[:100]
    query = select(Product).where(Product.store_id == store.id, *product_status_conditions(status))
    if keyword:
        query = query.where(Product.product_name.contains(keyword, autoescape=True))
    query = query.order_by(Product.created_at.desc(), Product.id.desc())
    pagination = db.paginate(query, per_page=8, error_out=False)
    return render_template("store/products.html", store=store, products=pagination.items, pagination=pagination,
                           action=ActionForm(), status=status, keyword=keyword, status_filters=STATUS_FILTERS)


@bp.post("/locate")
@role_required("store")
def locate_address():
    """Look up the coordinates of an address for the settings map; CSRF-protected like every other POST."""
    address = request.form.get("address", "").strip()[:255]
    if not parse_address(address):
        return {"status": "incomplete"}
    try:
        found = locate(address)
    except GeocodeError:
        return {"status": "unavailable"}
    return {"status": "found", **found} if found else {"status": "missing"}


def follow_address(store, old_address, old_latitude, old_longitude):
    """Move the pin when the address changed but the map did not (saved before the lookup finished, or no JavaScript)."""
    moved = (store.latitude, store.longitude) != (old_latitude, old_longitude)
    if moved or store.address == old_address or parse_address(store.address) == parse_address(old_address):
        return
    try:
        found = locate(store.address)
    except GeocodeError:
        found = None
    if found:
        store.latitude, store.longitude = found["latitude"], found["longitude"]
    elif store.latitude is not None:
        flash("地址已變更，但無法自動定位，請確認地圖上的位置是否正確。", "error")


@bp.route("/settings", methods=["GET", "POST"])
@role_required("store")
def settings():
    store = g.user.store
    if not store:
        abort(403)
    form = StoreSettingsForm(obj=store)
    if form.validate_on_submit():
        previous = (store.address, store.latitude, store.longitude)
        for name in ("store_name", "contact_name", "phone", "store_type", "address", "business_hours"):
            setattr(store, name, getattr(form, name).data.strip())
        location = (form.latitude.data, form.longitude.data)
        store.latitude, store.longitude = (None, None) if None in location else (round(n, 6) for n in location)
        follow_address(store, *previous)
        if store.approval_status == "rejected":
            store.approval_status = "pending"
            store.rejection_reason = None
            flash("店家資料已更新並重新送審，審核通過後即可上架商品。", "success")
        else:
            flash("店家資料已更新。", "success")
        db.session.commit()
        return redirect(url_for("store.settings"))
    return render_template("store/settings.html", form=form, store=store)


@bp.route("/products/new", methods=["GET", "POST"])
@role_required("store")
def create():
    store = approved_store()
    return product_form(store)


@bp.route("/products/<int:product_id>/duplicate", methods=["GET", "POST"])
@role_required("store")
def duplicate(product_id):
    store = approved_store()
    source = owned_product(product_id)
    return product_form(store, source=source)


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@role_required("store")
def edit(product_id):
    approved_store()
    product = owned_product(product_id)
    if product.status == "removed":
        flash("此商品已由管理員下架，無法編輯或重新上架。", "error")
        return redirect(url_for("store.products"))
    return product_form(g.user.store, product)


def default_times():
    sale_end = (taipei_now() + timedelta(hours=4)).replace(second=0, microsecond=0)
    return sale_end, sale_end + timedelta(days=1)


def product_form(store, product=None, source=None):
    form = ProductForm(obj=product or source)
    form.category_id.choices = [SelectChoice(str(c.id), c.category_name) for c in db.session.scalars(select(Category).order_by(Category.id)).all()]
    if not product and request.method == "GET":
        form.sale_end_datetime.data, form.expiration_datetime.data = default_times()
        if source:
            form.product_name.data = source.product_name
    template = "store/product_form.html"
    if form.validate_on_submit():
        if not product and not source and not form.image.data:
            form.image.errors.append("請上傳商品照片。")
        else:
            fallback = product.image_path if product else source.image_path if source else None
            image_path = fallback
            if form.image.data:
                try:
                    image_path = save_image(form.image.data)
                except ValueError as exc:
                    form.image.errors.append(str(exc))
                    return render_template(template, form=form, product=product, source=source)
            if not product:
                product = Product(store_id=store.id, image_path=image_path)
                db.session.add(product)
            previous_stock = product.stock
            for name in ("product_name", "category_id", "description", "original_price", "discount_price",
                         "stock", "expiration_datetime", "sale_end_datetime"):
                setattr(product, name, getattr(form, name).data)
            replaced = product.image_path if product.image_path != image_path else None
            product.image_path = image_path
            if previous_stock != product.stock:
                product.stock_updated_at = taipei_now()
                if product.daily_stock is not None and product.stock:
                    product.daily_stock = product.stock
            db.session.commit()
            if replaced:
                delete_image_if_unused(replaced)
            flash("商品已儲存。", "success")
            return redirect(url_for("store.products"))
    return render_template(template, form=form, product=product, source=source)


@bp.post("/products/<int:product_id>/<action>")
@role_required("store")
def product_action(product_id, action):
    approved_store()
    product = owned_product(product_id)
    if not ActionForm().validate_on_submit():
        abort(400)
    if product.status == "removed":
        abort(403)
    if action == "sold-out":
        product.stock = 0
        product.stock_updated_at = taipei_now()
    elif action in ("stock-add", "stock-sub"):
        product.stock = min(product.stock + 1, 9999) if action == "stock-add" else max(product.stock - 1, 0)
        product.stock_updated_at = taipei_now()
    elif action == "delete":
        old_image = product.image_path
        db.session.delete(product)
        db.session.commit()
        delete_image_if_unused(old_image)
        flash("商品已刪除。", "success")
        return redirect(url_for("store.products"))
    elif action == "unpublish":
        product.status = "inactive"
    elif action == "publish":
        if product.sale_end_datetime <= taipei_now() or product.expiration_datetime <= taipei_now():
            flash("販售期限已截止，請先編輯商品時間。", "error")
            return redirect(url_for("store.products"))
        product.status = "active"
    else:
        abort(404)
    db.session.commit()
    flash("商品狀態已更新。", "success")
    return redirect(url_for("store.products"))
