from datetime import timedelta
from decimal import Decimal

import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import inspect, select, text
from werkzeug.security import check_password_hash, generate_password_hash

from images import prune_orphans
from models import Category, Product, Store, User, db, taipei_now
from real_data import REAL_STORES, batch_times, describe, discount_price

CATEGORIES = ["麵包烘焙", "便當熟食", "甜點", "飲品", "其他"]

# 示範站（DEMO_MODE）啟動時自動建立的管理員。這裡只放隨機長密碼的雜湊，密碼本身不進版本庫。
DEMO_ADMIN_EMAIL = "admin@example.com"
DEMO_ADMIN_PASSWORD_HASH = (
    "scrypt:32768:8:1$T9cNE5w6kVqboqEP$e6b85742a809cbf8eb673ac495520a890466"
    "ed3ad6243b0ff9b3c3c49c273da76c6df09f827ee6a75aa2ed2f4e071d33d7d68cc6fbf05c0bdc8543b32e85ba53"
)

# 示範站的四個主要店家帳號，同樣只放密碼雜湊；其餘門市沿用 DEMO_SHOP_PASSWORD。
DEMO_STORE_PASSWORD_HASHES = {
    "bakery@example.com": (
        "scrypt:32768:8:1$O7v3z8m5YyUFEYtC$cb7df7f86de1b6c389fd3091a317f80d1d91"
        "a28827483ee0808ad517bea3aaead2e9bfc6d416b29a1cd819967d4010b68df43d2aec702daac89b1ef83d1f3836"
    ),
    "bento@example.com": (
        "scrypt:32768:8:1$2eAkZBp7LUgVzRbM$bd17dd80bba24bbfdca81c090019162d5129"
        "c3ecd0c1fd8f2aca7d73a8c702c72703a568de4a71f23b4dbf9b7cbbd48f25c88917e71fe23e75eb5708d47fda94"
    ),
    "dessert@example.com": (
        "scrypt:32768:8:1$zJCUd0ULStbcSEyS$54fe332c6a987c1319e87e3bde77b61f9f95"
        "fd699838921304a8a543332f1586f7346b6dd0311bd27f7535c0cc0db218534ee27b5cbf8127e8aa968a6e56e53e"
    ),
    "pending@example.com": (
        "scrypt:32768:8:1$ahJQgZAr7iaCnYks$027cda649d9645a0c9511cff6767fae8ceb9"
        "bb0ae11872979d25b3e8e77234ba772364af676ebb4ae5dc7c046430ed96593ff14ea75e65c987070e4d5c77f1f8"
    ),
}

# 第一版之後才加入的欄位，由 upgrade-db 補到既有資料庫。
ADDED_COLUMNS = (
    ("stores", "rejection_reason", "VARCHAR(200)"),
    ("stores", "latitude", "NUMERIC(9, 6)"),
    ("stores", "longitude", "NUMERIC(9, 6)"),
    ("products", "daily_stock", "INTEGER"),
)

# 舊版 seed-demo 建立的虛擬店家；只有店名仍相同（沒有被改過）時才會被換掉。
VIRTUAL_STORES = {
    "bakery@example.com": "暖心麵包坊",
    "bento@example.com": "好食便當",
    "dessert@example.com": "甜甜時光",
    "pending@example.com": "待審核示範店",
}
VIRTUAL_DESCRIPTION = "此為虛擬展示商品，請勿前往購買。"


def require_categories():
    names = set(db.session.scalars(select(Category.category_name)))
    if not names.issuperset(CATEGORIES):
        raise click.ClickException("請先執行 flask --app app:create_app init-db。")


def apply_real_store(store, shop):
    """Fill a store row with real public data and add its simulated near-expiry batch."""
    for name in ("store_name", "store_type", "address", "phone", "business_hours", "latitude", "longitude"):
        setattr(store, name, shop[name])
    store.contact_name = "門市"
    store.approval_status = "approved" if shop.get("approved", True) else "pending"
    categories = {c.category_name: c for c in db.session.scalars(select(Category))}
    now = taipei_now()
    position = REAL_STORES.index(shop)
    for rank, (name, category, image, original, label, expires, stock) in enumerate(shop["products"]):
        sale_end, expiration = batch_times(shop["closes"], expires, now)
        # 各店第一項商品最新，首頁的四張卡片才會來自離起點最近的四間店。
        created = now - timedelta(minutes=rank * len(REAL_STORES) + position)
        db.session.add(Product(
            store=store, category=categories[category], product_name=name, image_path=image,
            description=describe(shop["program"], original, label), original_price=Decimal(original),
            discount_price=discount_price(shop["program"], original), stock=stock, daily_stock=stock,
            sale_end_datetime=sale_end, expiration_datetime=expiration, stock_updated_at=now, created_at=created))


def replace_virtual_stores():
    """Turn untouched fictional shops into real ones. Returns (password hash, shops replaced, products removed)."""
    shops = {shop["email"]: shop for shop in REAL_STORES}
    password_hash, replaced, removed = None, 0, 0
    for email, virtual_name in VIRTUAL_STORES.items():
        user = db.session.scalar(select(User).where(User.email == email))
        if not user or not user.store or user.store.store_name != virtual_name:
            continue
        for product in list(user.store.products):
            if product.description == VIRTUAL_DESCRIPTION:
                db.session.delete(product)
                removed += 1
        apply_real_store(user.store, shops[email])
        password_hash = password_hash or user.password_hash
        replaced += 1
    db.session.commit()
    return password_hash, replaced, removed


def add_real_stores(password_hash):
    """Create an account, store and products for every real shop that has no account yet."""
    existing = set(db.session.scalars(select(User.email)))
    added = 0
    for shop in REAL_STORES:
        if shop["email"] in existing:
            continue
        store = Store(user=User(email=shop["email"], role="store", password_hash=password_hash))
        apply_real_store(store, shop)
        db.session.add(store)
        added += 1
    db.session.commit()
    return added


def apply_demo_store_passwords(shop_password):
    """Give the main demo shops their fixed passwords, unless the shop has changed its own."""
    changed = 0
    for email, password_hash in DEMO_STORE_PASSWORD_HASHES.items():
        user = db.session.scalar(select(User).where(User.email == email))
        if user and user.password_hash != password_hash and check_password_hash(user.password_hash, shop_password):
            user.password_hash = password_hash
            changed += 1
    db.session.commit()
    return changed


def register_commands(app):
    @app.cli.command("init-db")
    @with_appcontext
    def init_db():
        db.create_all()
        for name in CATEGORIES:
            if not db.session.scalar(select(Category).where(Category.category_name == name)):
                db.session.add(Category(category_name=name))
        db.session.commit()
        click.echo("資料表與基本分類已建立。")

    @app.cli.command("upgrade-db")
    @with_appcontext
    def upgrade_db():
        """Add columns introduced after the first release to an existing database."""
        db.create_all()
        inspector = inspect(db.engine)
        existing = {table: {c["name"] for c in inspector.get_columns(table)} for table, _, _ in ADDED_COLUMNS}
        missing = [item for item in ADDED_COLUMNS if item[1] not in existing[item[0]]]
        for table, column, kind in missing:
            db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {kind}"))
            db.session.commit()
            click.echo(f"已新增 {table}.{column} 欄位。")
        if not missing:
            click.echo("資料庫已是最新結構。")

    @app.cli.command("prune-uploads")
    @with_appcontext
    def prune_uploads():
        """Delete uploaded images that no product uses."""
        click.echo(f"已清除 {prune_orphans()} 張未使用的圖片。")

    @app.cli.command("create-admin")
    @click.option("--email", prompt="管理員 Email")
    @click.password_option(prompt="管理員密碼", confirmation_prompt=True)
    @with_appcontext
    def create_admin(email, password):
        from email_validator import EmailNotValidError, validate_email
        try:
            email = validate_email(email.strip(), check_deliverability=False).normalized.lower()
        except EmailNotValidError as exc:
            raise click.ClickException(str(exc)) from exc
        if len(password) < 10 or len(password) > 128:
            raise click.ClickException("密碼長度須為 10 至 128 字元。")
        if db.session.scalar(select(User.id).where(User.email == email)):
            raise click.ClickException("此 Email 已存在。")
        user = User(email=email, role="admin")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo("管理員帳號已建立。")

    @app.cli.command("seed-demo")
    @click.password_option(prompt="設定所有示範店家的密碼", confirmation_prompt=True)
    @with_appcontext
    def seed_demo(password):
        """Add the real shops around the campus (real_data.py) as demo accounts."""
        if not 10 <= len(password) <= 128:
            raise click.ClickException("密碼長度須為 10 至 128 字元。")
        require_categories()
        added = add_real_stores(generate_password_hash(password))
        click.echo(f"已加入 {added} 間真實門市，略過 {len(REAL_STORES) - added} 個已存在的帳號。庫存為模擬，每天自動續期。")

    @app.cli.command("use-real-stores")
    @with_appcontext
    def use_real_stores():
        """Replace the fictional shops of earlier versions, keeping their accounts and passwords."""
        require_categories()
        password_hash, replaced, removed = replace_virtual_stores()
        if not password_hash:
            raise click.ClickException("找不到舊版的虛擬示範店家；全新資料庫請改用 seed-demo。")
        added = add_real_stores(password_hash)
        click.echo(f"已把 {replaced} 間虛擬店家換成真實門市、移除 {removed} 項虛擬商品，並新增 {added} 間真實門市。")
        click.echo("原有帳號與密碼不變；新增的門市帳號沿用同一組示範密碼。")

    @app.cli.command("bootstrap")
    @click.pass_context
    def bootstrap(ctx):
        """Non-interactive first-run setup for cloud hosting; safe to run on every start.

        Reads DEMO_SHOP_PASSWORD, ADMIN_EMAIL and ADMIN_PASSWORD from the environment.
        """
        import os
        ctx.invoke(init_db)
        ctx.invoke(upgrade_db)
        shop_password = os.environ.get("DEMO_SHOP_PASSWORD", "")
        if shop_password:
            replace_virtual_stores()
            ctx.invoke(seed_demo, password=shop_password)
            if current_app.config.get("DEMO_MODE"):
                click.echo(f"已設定 {apply_demo_store_passwords(shop_password)} 個示範店家帳號的密碼。")
        if current_app.config.get("DEMO_MODE") and not db.session.scalar(select(User.id).where(User.email == DEMO_ADMIN_EMAIL)):
            db.session.add(User(email=DEMO_ADMIN_EMAIL, role="admin", password_hash=DEMO_ADMIN_PASSWORD_HASH))
            db.session.commit()
            click.echo("示範站管理員帳號已建立。")
        admin_email = os.environ.get("ADMIN_EMAIL", "")
        admin_password = os.environ.get("ADMIN_PASSWORD", "")
        if admin_email and admin_password:
            try:
                ctx.invoke(create_admin, email=admin_email, password=admin_password)
            except click.ClickException as exc:
                click.echo(f"略過管理員：{exc.message}")
