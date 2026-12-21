from datetime import timedelta
from decimal import Decimal

import click
from flask.cli import with_appcontext
from sqlalchemy import select

from images import prune_orphans
from models import Category, Product, Store, User, db, taipei_now

CATEGORIES = ["麵包烘焙", "便當熟食", "甜點", "飲品", "其他"]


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
        from sqlalchemy import inspect, text
        db.create_all()
        columns = {c["name"] for c in inspect(db.engine).get_columns("stores")}
        if "rejection_reason" not in columns:
            db.session.execute(text("ALTER TABLE stores ADD COLUMN rejection_reason VARCHAR(200)"))
            db.session.commit()
            click.echo("已新增 stores.rejection_reason 欄位。")
        else:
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
    @click.password_option(prompt="設定所有展示店家的密碼", confirmation_prompt=True)
    @with_appcontext
    def seed_demo(password):
        if not 10 <= len(password) <= 128:
            raise click.ClickException("密碼長度須為 10 至 128 字元。")
        categories = {c.category_name: c for c in db.session.scalars(select(Category)).all()}
        if not all(name in categories for name in CATEGORIES):
            raise click.ClickException("請先執行 flask --app app:create_app init-db。")
        examples = [
            ("bakery@example.com", "暖心麵包坊", "麵包店", "臺北市中正區示範路 10 號", "麵包烘焙",
             [("奶油可頌", "65", "39", 6), ("菠蘿麵包", "40", "25", 4), ("厚片吐司", "80", "49", 3)], "images/bread.svg"),
            ("bento@example.com", "好食便當", "便當店", "臺北市大安區示範街 20 號", "便當熟食",
             [("香煎雞腿便當", "120", "79", 5), ("排骨便當", "110", "69", 2), ("蔬食便當", "100", "60", 0)], "images/meal.svg"),
            ("dessert@example.com", "甜甜時光", "甜點店", "新北市板橋區示範路 30 號", "甜點",
             [("草莓蛋糕", "160", "99", 2), ("焦糖布丁", "70", "45", 5), ("起司蛋糕", "130", "79", 3)], "images/dessert.svg"),
            ("pending@example.com", "待審核示範店", "咖啡廳", "臺北市示範區示範街 1 號", "飲品", [], "images/meal.svg"),
        ]
        now = taipei_now()
        for email, name, kind, address, category, products, image in examples:
            if db.session.scalar(select(User.id).where(User.email == email)):
                click.echo(f"略過已存在帳號：{email}")
                continue
            user = User(email=email, role="store")
            user.set_password(password)
            store = Store(user=user, store_name=name, contact_name="示範聯絡人", phone="02-0000-0000",
                          store_type=kind, address=address, business_hours="每日 10:00–20:00",
                          approval_status="approved" if products else "pending")
            db.session.add(store)
            for title, original, discount, stock in products:
                db.session.add(Product(store=store, category=categories[category], product_name=title,
                    description="此為虛擬展示商品，請勿前往購買。", image_path=image,
                    original_price=Decimal(original), discount_price=Decimal(discount), stock=stock,
                    expiration_datetime=now + timedelta(days=3),
                    sale_end_datetime=now + timedelta(days=2), stock_updated_at=now))
        db.session.commit()
        click.echo("示範資料已建立；既有帳號不會被覆蓋。請勿作為真實店家資料。")

    @app.cli.command("bootstrap")
    @click.pass_context
    def bootstrap(ctx):
        """Non-interactive first-run setup for cloud hosting; safe to run on every start.

        Reads DEMO_SHOP_PASSWORD, ADMIN_EMAIL and ADMIN_PASSWORD from the environment.
        """
        import os
        ctx.invoke(init_db)
        shop_password = os.environ.get("DEMO_SHOP_PASSWORD", "")
        if shop_password:
            ctx.invoke(seed_demo, password=shop_password)
        admin_email = os.environ.get("ADMIN_EMAIL", "")
        admin_password = os.environ.get("ADMIN_PASSWORD", "")
        if admin_email and admin_password:
            try:
                ctx.invoke(create_admin, email=admin_email, password=admin_password)
            except click.ClickException as exc:
                click.echo(f"略過管理員：{exc.message}")
