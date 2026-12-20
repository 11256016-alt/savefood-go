import uuid
import warnings
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, url_for
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from wtforms.fields.choices import SelectChoice

from forms import ActionForm, ProductForm, StoreSettingsForm
from models import Category, Product, db, taipei_now
from routes.auth import role_required

bp = Blueprint("store", __name__, url_prefix="/store")
Image.MAX_IMAGE_PIXELS = 16_000_000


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


def save_image(file):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(file.stream) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("圖片內容格式不受支援。")
                image.load()
                image.thumbnail((2000, 2000))
                image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("圖片無效、損毀或尺寸過大。") from exc
    filename = f"{uuid.uuid4().hex}.png"
    folder = Path(current_app.static_folder) / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    image.save(folder / filename, "PNG", optimize=True)
    return f"uploads/{filename}"


@bp.get("/")
@role_required("store")
def dashboard():
    store = g.user.store
    if not store:
        abort(403)
    products = db.session.scalars(select(Product).where(Product.store_id == store.id)
                                  .order_by(Product.created_at.desc())).all()
    counts = {"total": len(products),
              "selling": sum(p.display_status == "販售中" for p in products),
              "sold_out": sum(p.display_status == "售完" for p in products)}
    return render_template("store/dashboard.html", store=store, counts=counts)


@bp.get("/products")
@role_required("store")
def products():
    store = g.user.store
    if not store:
        abort(403)
    query = select(Product).where(Product.store_id == store.id).order_by(Product.created_at.desc(), Product.id.desc())
    pagination = db.paginate(query, per_page=8, error_out=False)
    return render_template("store/products.html", store=store, products=pagination.items,
                           pagination=pagination, action=ActionForm())


@bp.route("/settings", methods=["GET", "POST"])
@role_required("store")
def settings():
    store = g.user.store
    if not store:
        abort(403)
    form = StoreSettingsForm(obj=store)
    if form.validate_on_submit():
        for name in ("store_name", "contact_name", "phone", "store_type", "address", "business_hours"):
            setattr(store, name, getattr(form, name).data.strip())
        db.session.commit()
        flash("店家資料已更新。", "success")
        return redirect(url_for("store.settings"))
    return render_template("store/settings.html", form=form, store=store)


@bp.route("/products/new", methods=["GET", "POST"])
@role_required("store")
def create():
    store = approved_store()
    return product_form(store)


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@role_required("store")
def edit(product_id):
    approved_store()
    product = owned_product(product_id)
    if product.status == "removed":
        flash("此商品已由管理員下架，無法編輯或重新上架。", "error")
        return redirect(url_for("store.products"))
    return product_form(g.user.store, product)


def product_form(store, product=None):
    form = ProductForm(obj=product)
    form.category_id.choices = [SelectChoice(str(c.id), c.category_name) for c in db.session.scalars(select(Category).order_by(Category.id)).all()]
    if form.validate_on_submit():
        if not product and not form.image.data:
            form.image.errors.append("請上傳商品照片。")
        else:
            image_path = product.image_path if product else None
            if form.image.data:
                try:
                    image_path = save_image(form.image.data)
                except ValueError as exc:
                    form.image.errors.append(str(exc))
                    return render_template("store/product_form.html", form=form, product=product)
            if not product:
                product = Product(store_id=store.id, image_path=image_path)
                db.session.add(product)
            previous_stock = product.stock
            for name in ("product_name", "category_id", "description", "original_price", "discount_price",
                         "stock", "expiration_datetime", "sale_end_datetime"):
                setattr(product, name, getattr(form, name).data)
            product.image_path = image_path
            if previous_stock != product.stock:
                product.stock_updated_at = taipei_now()
            db.session.commit()
            flash("商品已儲存。", "success")
            return redirect(url_for("store.products"))
    return render_template("store/product_form.html", form=form, product=product)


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
