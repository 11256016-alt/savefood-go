from datetime import datetime
from zoneinfo import ZoneInfo

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def taipei_now():
    # Database datetimes are local Asia/Taipei wall times, without a timezone.
    return datetime.now(ZoneInfo("Asia/Taipei")).replace(tzinfo=None)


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
    approval_status = db.Column(db.String(16), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, nullable=False, default=taipei_now)
    user = db.relationship("User", back_populates="store")
    products = db.relationship("Product", back_populates="store")
    __table_args__ = (
        CheckConstraint("approval_status IN ('pending', 'approved', 'rejected')", name="ck_store_approval"),
    )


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
