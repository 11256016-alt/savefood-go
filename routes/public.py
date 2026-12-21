import re
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, render_template, request
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from forms import STORE_TYPES
from models import URGENT_WINDOW, Category, Product, Store, db, taipei_now

bp = Blueprint("public", __name__)


def public_product_conditions():
    now = taipei_now()
    return (Store.approval_status == "approved", Product.status == "active",
            Product.sale_end_datetime > now, Product.expiration_datetime > now)


def public_products():
    return (select(Product).join(Store).options(joinedload(Product.store), joinedload(Product.category))
            .where(*public_product_conditions()))


CATEGORY_ICONS = {"麵包烘焙": "🥐", "便當熟食": "🍱", "甜點": "🍰", "飲品": "🥤", "其他": "🧺"}
SORTS = {"": "最新上架", "deal": "優惠優先", "price": "價格由低到高", "ending": "即將截止"}


def parse_price(raw):
    try:
        value = Decimal(raw.strip())
    except (InvalidOperation, AttributeError):
        return None
    return value if value.is_finite() and 0 < value < Decimal("100000000") else None


def store_area(address):
    match = re.match(r"^\s*(?:\d{3}(?:\d{2,3})?\s*)?([\u4e00-\u9fff]{2,3}[縣市])"
                     r"(?:\s*([\u4e00-\u9fff]{1,4}[區鄉鎮市]))?", address)
    return "".join(part for part in match.groups() if part) if match else "地區未能辨識"


@bp.get("/")
def index():
    latest = db.session.scalars(public_products().order_by(Product.created_at.desc(), Product.id.desc()).limit(4)).all()
    now = taipei_now()
    ending = db.session.scalars(
        public_products().where(Product.stock > 0, Product.sale_end_datetime <= now + URGENT_WINDOW)
        .order_by(Product.sale_end_datetime.asc(), Product.id.desc()).limit(4)).all()
    counts = dict(db.session.execute(
        select(Product.category_id, func.count(Product.id)).join(Store)
        .where(*public_product_conditions(), Product.stock > 0).group_by(Product.category_id)).all())
    categories = db.session.scalars(select(Category).order_by(Category.id)).all()
    totals = {
        "stores": db.session.scalar(select(func.count(Store.id)).where(Store.approval_status == "approved")),
        "products": sum(counts.values()),
    }
    return render_template("public/index.html", latest=latest, ending=ending, categories=categories,
                           category_counts=counts, totals=totals, category_icons=CATEGORY_ICONS)


@bp.get("/products")
def products():
    query = public_products()
    keyword = request.args.get("q", "").strip()[:100]
    area = request.args.get("area", "").strip()[:100]
    category_id = request.args.get("category", type=int)
    store_type = request.args.get("type", "").strip()
    max_price = parse_price(request.args.get("max_price", ""))
    in_stock = request.args.get("instock") == "1"
    sort = request.args.get("sort", "")
    if sort not in SORTS:
        sort = ""
    if keyword:
        query = query.where(Product.product_name.contains(keyword, autoescape=True)
                            | Store.store_name.contains(keyword, autoescape=True))
    if area:
        query = query.where(Store.address.contains(area, autoescape=True))
    if category_id:
        query = query.where(Product.category_id == category_id)
    if store_type:
        query = query.where(Store.store_type == store_type)
    if max_price is not None:
        query = query.where(Product.discount_price <= max_price)
    if in_stock or sort == "deal":
        query = query.where(Product.stock > 0)
    sold_last = (Product.stock == 0).asc()
    if sort == "deal":
        query = query.order_by((Product.discount_price / Product.original_price).asc(), Product.id.desc())
    elif sort == "price":
        query = query.order_by(sold_last, Product.discount_price.asc(), Product.id.desc())
    elif sort == "ending":
        query = query.order_by(sold_last, Product.sale_end_datetime.asc(), Product.id.desc())
    else:
        query = query.order_by(Product.created_at.desc(), Product.id.desc())
    pagination = db.paginate(query, per_page=8, error_out=False)
    categories = db.session.scalars(select(Category).order_by(Category.id)).all()
    active = any((keyword, area, category_id, store_type, max_price is not None, in_stock, sort))
    return render_template("public/products.html", products=pagination.items, pagination=pagination,
                           categories=categories, store_types=STORE_TYPES, sorts=SORTS, active_filters=active,
                           max_price=request.args.get("max_price", "") if max_price is not None else "")


@bp.get("/stores")
def stores():
    area = request.args.get("area", "").strip()[:100]
    query = select(Store).where(Store.approval_status == "approved")
    if area:
        query = query.where(Store.address.contains(area, autoescape=True))
    pagination = db.paginate(query.order_by(Store.created_at.desc(), Store.id.desc()), per_page=8, error_out=False)
    store_ids = [store.id for store in pagination.items]
    counts = dict(db.session.execute(
        select(Product.store_id, func.count(Product.id)).join(Store)
        .where(*public_product_conditions(), Product.stock > 0, Product.store_id.in_(store_ids))
        .group_by(Product.store_id)
    ).all())
    return render_template("public/stores.html", stores=pagination.items, pagination=pagination, area=area,
                           counts=counts, store_area=store_area)


@bp.get("/merchant")
def merchant():
    return render_template("public/merchant.html")


@bp.get("/products/<int:product_id>")
def product(product_id):
    item = db.session.scalar(public_products().where(Product.id == product_id))
    if not item:
        abort(404)
    others = db.session.scalars(
        public_products().where(Product.store_id == item.store_id, Product.id != item.id, Product.stock > 0)
        .order_by(Product.created_at.desc(), Product.id.desc()).limit(4)).all()
    return render_template("public/product.html", product=item, others=others)


@bp.get("/stores/<int:store_id>")
def store(store_id):
    store = db.get_or_404(Store, store_id)
    if store.approval_status != "approved":
        abort(404)
    query = (public_products().where(Store.id == store_id, Product.stock > 0)
             .order_by(Product.created_at.desc(), Product.id.desc()))
    pagination = db.paginate(query, per_page=8, error_out=False)
    return render_template("public/store.html", store=store, products=pagination.items, pagination=pagination)
