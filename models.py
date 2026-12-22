from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, select
from werkzeug.security import check_password_hash, generate_password_hash

from geo import LONGITUDE_WEIGHT, ORIGIN, distance_from_origin, distance_text, place_url, walking_url

db = SQLAlchemy()


def taipei_now():
    # Database datetimes are local Asia/Taipei wall times, without a timezone.
    return datetime.now(ZoneInfo("Asia/Taipei")).replace(tzinfo=None)


URGENT_WINDOW = timedelta(hours=3)
LOW_STOCK = 2


def time_left_text(target, now=None):
    """Human readable remaining time until a Taipei wall-clock datetime."""
    delta = target - (now or taipei_now())
    minutes = int(delta.total_seconds() // 60)
    if minutes <= 0:
        return "已截止"
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    if days:
        return f"還剩 {days} 天 {hours} 小時"
    if hours:
        return f"還剩 {hours} 小時 {mins} 分"
    return f"還剩 {mins} 分鐘"


def product_status_conditions(key):
    """SQL conditions for the status filters shared by store and admin lists."""
    now = taipei_now()
    if key == "selling":
        return [Product.status == "active", Product.stock > 0, Product.sale_end_datetime > now]
    if key == "soldout":
        return [Product.status == "active", Product.stock == 0, Product.sale_end_datetime > now]
    if key == "expired":
        return [Product.status == "active", Product.sale_end_datetime <= now]
    if key == "inactive":
        return [Product.status.in_(["inactive", "removed"])]
    return []


def nearest_first():
    """ORDER BY clauses: closest to the origin first, stores without a location last."""
    north = Store.latitude - ORIGIN["latitude"]
    east = Store.longitude - ORIGIN["longitude"]
    return Store.latitude.is_(None), north * north + east * east * LONGITUDE_WEIGHT


def renew_daily_products(now=None):
    """Roll simulated products (daily_stock set) over to their next daily batch once the current one ends.

    Products that shops manage themselves have no daily_stock and still expire for good.
    """
    now = now or taipei_now()
    ended = db.session.scalars(select(Product).where(
        Product.daily_stock.is_not(None), Product.sale_end_datetime <= now)).all()
    for product in ended:
        shift = timedelta(days=(now - product.sale_end_datetime) // timedelta(days=1) + 1)
        product.sale_end_datetime += shift
        product.expiration_datetime += shift
        product.stock = product.daily_stock
        product.stock_updated_at = now
    if ended:
        db.session.commit()
    return len(ended)


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(16), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=taipei_now)
    store = db.relationship("Store", back_populates="user", uselist=False)
    __table_args__ = (CheckConstraint("role IN ('store', 'admin')", name="ck_user_role"),)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Store(db.Model):
    __tablename__ = "stores"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    store_name = db.Column(db.String(100), nullable=False)
    contact_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(30), nullable=False)
    store_type = db.Column(db.String(30), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    business_hours = db.Column(db.String(150), nullable=False)
    latitude = db.Column(db.Numeric(9, 6, asdecimal=False), nullable=True)
    longitude = db.Column(db.Numeric(9, 6, asdecimal=False), nullable=True)
    approval_status = db.Column(db.String(16), nullable=False, default="pending")
    rejection_reason = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=taipei_now)
    user = db.relationship("User", back_populates="store")
    products = db.relationship("Product", back_populates="store")
    __table_args__ = (
        CheckConstraint("approval_status IN ('pending', 'approved', 'rejected')", name="ck_store_approval"),
    )

    @property
    def distance(self):
        """Straight-line metres from the origin, or None when the shop has not marked its location."""
        return distance_from_origin(self.latitude, self.longitude)

    @property
    def distance_label(self):
        return f"距{ORIGIN['short_name']} {distance_text(self.distance)}" if self.distance is not None else ""

    @property
    def place_url(self):
        return place_url(self.store_name, self.address)

    @property
    def walking_url(self):
        return walking_url(self.store_name, self.address)


class Category(db.Model):
    __tablename__ = "categories"
    id = db.Column(db.Integer, primary_key=True)
    category_name = db.Column(db.String(50), unique=True, nullable=False)
    products = db.relationship("Product", back_populates="category")


class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    store_id = db.Column(db.Integer, db.ForeignKey("stores.id"), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False, index=True)
    product_name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    image_path = db.Column(db.String(255), nullable=False)
    original_price = db.Column(db.Numeric(10, 2), nullable=False)
    discount_price = db.Column(db.Numeric(10, 2), nullable=False)
    stock = db.Column(db.Integer, nullable=False)
    expiration_datetime = db.Column(db.DateTime, nullable=False)
    sale_end_datetime = db.Column(db.DateTime, nullable=False, index=True)
    status = db.Column(db.String(16), nullable=False, default="active")
    # 模擬商品每天自動補回的庫存；NULL 表示由店家自行管理，截止後不會自動續期。
    daily_stock = db.Column(db.Integer, nullable=True)
    stock_updated_at = db.Column(db.DateTime, nullable=False, default=taipei_now)
    created_at = db.Column(db.DateTime, nullable=False, default=taipei_now)
    store = db.relationship("Store", back_populates="products")
    category = db.relationship("Category", back_populates="products")
    __table_args__ = (
        CheckConstraint("stock >= 0", name="ck_product_stock"),
        CheckConstraint("original_price > 0 AND discount_price >= 0 AND discount_price <= original_price", name="ck_product_price"),
        CheckConstraint("sale_end_datetime <= expiration_datetime", name="ck_product_dates"),
        CheckConstraint("status IN ('active', 'inactive', 'removed')", name="ck_product_status"),
    )

    @property
    def display_status(self):
        if self.status != "active":
            return "已下架"
        if self.sale_end_datetime <= taipei_now():
            return "已截止"
        return "售完" if self.stock == 0 else "販售中"

    @property
    def discount_percent(self):
        return round((1 - self.discount_price / self.original_price) * 100)

    @property
    def is_urgent(self):
        now = taipei_now()
        return (self.status == "active" and self.stock > 0
                and now < self.sale_end_datetime <= now + URGENT_WINDOW)

    @property
    def is_low_stock(self):
        return self.status == "active" and 0 < self.stock <= LOW_STOCK

    @property
    def is_expired(self):
        return self.sale_end_datetime <= taipei_now()

    @property
    def countdown(self):
        return time_left_text(self.sale_end_datetime)

    @property
    def savings(self):
        return self.original_price - self.discount_price
