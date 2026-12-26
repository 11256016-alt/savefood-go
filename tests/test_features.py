from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from models import Category, Product, Store, User, db, taipei_now, time_left_text
from test_mvp import app, client, login, logout, register, token  # noqa: F401  (shared fixtures)


def make_store(email="shop@example.com", approved=True):
    user = User(email=email, role="store")
    user.set_password("password-123")
    store = Store(user=user, store_name="功能測試店", contact_name="甲", phone="02-1111-2222", store_type="麵包店",
                  address="臺北市大安區測試路 1 號", business_hours="10:00–20:00",
                  approval_status="approved" if approved else "pending")
    db.session.add(store)
    db.session.commit()
    return store


def add_product(store, name, price="50", stock=3, hours=48, status="active"):
    now = taipei_now()
    product = Product(store_id=store.id, category_id=db.session.scalar(select(Category.id)), product_name=name,
                      description="說明", image_path="images/bread.svg", original_price=Decimal("100"),
                      discount_price=Decimal(price), stock=stock, status=status,
                      sale_end_datetime=now + timedelta(hours=hours), expiration_datetime=now + timedelta(hours=hours + 24))
    db.session.add(product)
    db.session.commit()
    return product.id


def test_time_left_text():
    now = taipei_now()
    assert time_left_text(now - timedelta(minutes=1), now) == "已截止"
    assert time_left_text(now + timedelta(minutes=30, seconds=30), now) == "還剩 30 分鐘"
    assert time_left_text(now + timedelta(hours=2, minutes=5, seconds=30), now) == "還剩 2 小時 5 分"
    assert time_left_text(now + timedelta(days=1, hours=3, minutes=1), now) == "還剩 1 天 3 小時"


def test_login_is_locked_after_repeated_failures(client, app):
    with app.app_context():
        make_store()
    for _ in range(5):
        assert login(client, "shop@example.com", "wrong-password").status_code == 200
    locked = login(client, "shop@example.com", "password-123")
    assert locked.status_code == 429 and "次數過多" in locked.get_data(as_text=True)


def test_successful_login_resets_failure_count(client, app):
    with app.app_context():
        make_store()
    for _ in range(4):
        login(client, "shop@example.com", "wrong-password")
    assert login(client, "shop@example.com").status_code == 302
    logout(client)
    for _ in range(4):
        login(client, "shop@example.com", "wrong-password")
    assert login(client, "shop@example.com").status_code == 302


def test_logged_in_user_skips_login_page_and_password_change(client, app):
    with app.app_context():
        make_store()
    assert client.get("/account/password").status_code == 302
    login(client, "shop@example.com")
    assert client.get("/login").location.endswith("/store/")
    csrf = token(client, "/account/password")
    bad = client.post("/account/password", data={"csrf_token": csrf, "current_password": "nope-nope-nope",
                                                 "new_password": "brand-new-pass-1", "confirm": "brand-new-pass-1"})
    assert "目前密碼不正確" in bad.get_data(as_text=True)
    same = client.post("/account/password", data={"csrf_token": csrf, "current_password": "password-123",
                                                  "new_password": "password-123", "confirm": "password-123"})
    assert "不可與目前密碼相同" in same.get_data(as_text=True)
    ok = client.post("/account/password", data={"csrf_token": csrf, "current_password": "password-123",
                                                "new_password": "brand-new-pass-1", "confirm": "brand-new-pass-1"})
    assert ok.status_code == 302
    logout(client)
    assert login(client, "shop@example.com", "password-123").status_code == 200
    assert login(client, "shop@example.com", "brand-new-pass-1").status_code == 302


def test_product_filters_and_sorts(client, app):
    with app.app_context():
        store = make_store()
        add_product(store, "便宜貨", price="20", hours=30)
        add_product(store, "貴一點", price="80", hours=10)
        add_product(store, "已售完品", price="10", stock=0, hours=5)
    names = lambda html: [n for n in ("便宜貨", "貴一點", "已售完品") if n in html]
    html = client.get("/products?sort=price").get_data(as_text=True)
    assert html.index("便宜貨") < html.index("貴一點") < html.index("已售完品")
    html = client.get("/products?sort=ending").get_data(as_text=True)
    assert html.index("貴一點") < html.index("便宜貨")
    assert names(client.get("/products?instock=1").get_data(as_text=True)) == ["便宜貨", "貴一點"] or \
        set(names(client.get("/products?instock=1").get_data(as_text=True))) == {"便宜貨", "貴一點"}
    assert set(names(client.get("/products?max_price=30").get_data(as_text=True))) == {"便宜貨", "已售完品"}
    assert names(client.get("/products?max_price=abc&sort=bogus").get_data(as_text=True))
    assert "功能測試店" in client.get("/products?q=功能測試").get_data(as_text=True)


def test_public_pages_keep_original_layout(client, app):
    with app.app_context():
        store = make_store()
        first = add_product(store, "快賣完麵包", hours=1)
        add_product(store, "明天麵包", hours=40)
    home = client.get("/").get_data(as_text=True)
    assert home.count('class="product-card"') == 2
    assert all(word not in home for word in ("依分類找好食", "即將截止", "申請成為店家"))
    detail = client.get(f"/products/{first}").get_data(as_text=True)
    assert "同一家店的其他好食" not in detail and "撥打電話" not in detail


def test_store_stock_steps_delete_and_duplicate(client, app):
    with app.app_context():
        store = make_store()
        pid = add_product(store, "調整商品", stock=1)
    login(client, "shop@example.com")
    csrf = token(client, "/store/products")
    post = lambda action: client.post(f"/store/products/{pid}/{action}", data={"csrf_token": csrf})
    assert post("stock-add").status_code == 302
    assert post("stock-sub").status_code == 302 and post("stock-sub").status_code == 302 and post("stock-sub").status_code == 302
    with app.app_context():
        assert db.session.get(Product, pid).stock == 0
    page = client.get(f"/store/products/{pid}/duplicate")
    assert page.status_code == 200 and "調整商品" in page.get_data(as_text=True)
    now = taipei_now()
    data = {"csrf_token": token(client, f"/store/products/{pid}/duplicate"), "product_name": "複製品", "category_id": "1",
            "description": "說明", "original_price": "100", "discount_price": "40", "stock": "4",
            "expiration_datetime": (now + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
            "sale_end_datetime": (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")}
    assert client.post(f"/store/products/{pid}/duplicate", data=data).status_code == 302
    with app.app_context():
        copy = db.session.scalar(select(Product).where(Product.product_name == "複製品"))
        assert copy and copy.image_path == "images/bread.svg" and copy.stock == 4
    assert post("delete").status_code == 302
    with app.app_context():
        assert db.session.get(Product, pid) is None


def test_store_list_filters_and_dashboard_alerts(client, app):
    with app.app_context():
        store = make_store()
        add_product(store, "賣中品")
        add_product(store, "售完品", stock=0)
        add_product(store, "急件品", hours=1)
        add_product(store, "下架品", status="inactive")
        add_product(store, "過期品", hours=-2)
    login(client, "shop@example.com")
    for key, expected, absent in (("selling", "賣中品", "售完品"), ("soldout", "售完品", "賣中品"),
                                  ("inactive", "下架品", "賣中品"), ("expired", "過期品", "賣中品")):
        html = client.get(f"/store/products?status={key}").get_data(as_text=True)
        assert expected in html and absent not in html
    assert "急件品" in client.get("/store/products?q=急件").get_data(as_text=True)


def test_admin_filters_and_restore(client, app):
    with app.app_context():
        store = make_store()
        pending = make_store("wait@example.com", approved=False)
        pending.store_name = "排隊中的店"
        db.session.commit()
        pid = add_product(store, "被下架品", status="removed")
    login(client, "admin@example.com", "admin-password")
    assert "排隊中的店" in client.get("/admin/stores?status=pending").get_data(as_text=True)
    assert "功能測試店" not in client.get("/admin/stores?status=pending").get_data(as_text=True)
    assert "wait@example.com" in client.get("/admin/stores?q=wait").get_data(as_text=True)
    assert "被下架品" in client.get("/admin/products?status=inactive").get_data(as_text=True)
    csrf = token(client, "/admin/products")
    response = client.post(f"/admin/products/{pid}/restore", data={"csrf_token": csrf, "next": "/admin/products?status=inactive"})
    assert response.status_code == 302 and response.location.endswith("/admin/products?status=inactive")
    with app.app_context():
        assert db.session.get(Product, pid).status == "inactive"
    evil = client.post(f"/admin/products/{pid}/remove", data={"csrf_token": csrf, "next": "//evil.example"})
    assert evil.location.endswith("/admin/products")


def test_error_pages_and_health(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}
    missing = client.get("/nope")
    html = missing.get_data(as_text=True)
    assert missing.status_code == 404 and "找不到想要的內容" in html
    assert client.get("/store/").status_code == 302
    assert client.post("/products").status_code == 405
    assert client.get("/healthz").headers["X-Content-Type-Options"] == "nosniff"


# ---- rejection reason and image handling -------------------------------------------------

import io
from pathlib import Path

from PIL import Image


def picture_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (900, 700), "#ed854b").save(buffer, "PNG")
    buffer.seek(0)
    return buffer


def test_reject_records_reason_and_store_can_resubmit(client, app):
    with app.app_context():
        store_id = make_store(approved=False).id
    login(client, "admin@example.com", "admin-password")
    csrf = token(client, "/admin/stores")
    client.post(f"/admin/stores/{store_id}/reject", data={"csrf_token": csrf, "reason": "  地址  無法確認 "})
    with app.app_context():
        store = db.session.get(Store, store_id)
        assert store.approval_status == "rejected" and store.rejection_reason == "地址 無法確認"
    assert "排隊" not in client.get("/admin/stores?status=approved").get_data(as_text=True)
    logout(client)
    login(client, "shop@example.com")
    data = {"csrf_token": token(client, "/store/settings"), "store_name": "改過的店", "contact_name": "甲",
            "phone": "02-1111-2222", "store_type": "麵包店", "address": "臺北市大安區新地址 2 號",
            "business_hours": "10:00–20:00"}
    assert client.post("/store/settings", data=data).status_code == 302
    with app.app_context():
        store = db.session.get(Store, store_id)
        assert store.approval_status == "pending" and store.rejection_reason is None
    logout(client)
    login(client, "admin@example.com", "admin-password")
    client.post(f"/admin/stores/{store_id}/approve", data={"csrf_token": token(client, "/admin/stores")})
    with app.app_context():
        store = db.session.get(Store, store_id)
        assert store.approval_status == "approved" and store.rejection_reason is None


def test_upload_makes_thumbnail_and_cleans_up_files(client, app, tmp_path):
    with app.app_context():
        store = make_store()
    login(client, "shop@example.com")
    now = taipei_now()

    def form(name, image=None):
        data = {"csrf_token": token(client, "/store/products/new"), "product_name": name, "category_id": "1",
                "description": "說明", "original_price": "100", "discount_price": "40", "stock": "3",
                "expiration_datetime": (now + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
                "sale_end_datetime": (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")}
        if image:
            data["image"] = (image, "p.png")
        return data

    assert client.post("/store/products/new", data=form("附圖商品", picture_bytes()),
                       content_type="multipart/form-data").status_code == 302
    with app.app_context():
        product = db.session.scalar(select(Product).where(Product.product_name == "附圖商品"))
        pid, first = product.id, product.image_path
    stem = Path(first).stem
    assert (tmp_path / first).is_file()
    thumb = tmp_path / "uploads" / "thumbs" / f"{stem}.webp"
    assert thumb.is_file() and Image.open(thumb).width <= 480
    assert f"thumbs/{stem}.webp" in client.get("/").get_data(as_text=True)

    # replacing the photo removes the old files
    assert client.post(f"/store/products/{pid}/edit", data=form("附圖商品", picture_bytes()),
                       content_type="multipart/form-data").status_code == 302
    assert not (tmp_path / first).exists() and not thumb.exists()
    with app.app_context():
        second = db.session.get(Product, pid).image_path
    assert (tmp_path / second).is_file()

    # a duplicate shares the photo, so deleting the original must keep it
    assert client.post(f"/store/products/{pid}/duplicate", data=form("附圖複製品"),
                       content_type="multipart/form-data").status_code == 302
    csrf = token(client, "/store/products")
    assert client.post(f"/store/products/{pid}/delete", data={"csrf_token": csrf}).status_code == 302
    assert (tmp_path / second).is_file()
    with app.app_context():
        copy_id = db.session.scalar(select(Product.id).where(Product.product_name == "附圖複製品"))
    assert client.post(f"/store/products/{copy_id}/delete", data={"csrf_token": csrf}).status_code == 302
    assert not (tmp_path / second).exists()


def test_prune_uploads_and_upgrade_commands(app, tmp_path):
    folder = tmp_path / "uploads"
    (folder / "thumbs").mkdir(parents=True)
    orphan = "a" * 32
    (folder / f"{orphan}.png").write_bytes(b"x")
    (folder / "thumbs" / f"{orphan}.webp").write_bytes(b"x")
    (folder / "keep-me.txt").write_text("not an upload", encoding="utf-8")
    runner = app.test_cli_runner()
    result = runner.invoke(args=["prune-uploads"])
    assert result.exit_code == 0 and "已清除 1 張" in result.output
    assert not (folder / f"{orphan}.png").exists() and (folder / "keep-me.txt").exists()
    assert "最新結構" in runner.invoke(args=["upgrade-db"]).output


def test_bootstrap_is_idempotent_and_non_interactive(app, monkeypatch):
    monkeypatch.setenv("DEMO_SHOP_PASSWORD", "shop-password-123")
    monkeypatch.setenv("ADMIN_EMAIL", "boot-admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "boot-admin-password")
    runner = app.test_cli_runner()
    for _ in range(2):
        result = runner.invoke(args=["bootstrap"])
        assert result.exit_code == 0, result.output
    with app.app_context():
        assert db.session.scalar(select(User.id).where(User.email == "boot-admin@example.com"))
        assert db.session.scalar(select(User.id).where(User.email == "bakery@example.com"))
        assert len(db.session.scalars(select(User).where(User.role == "admin")).all()) == 2


@pytest.mark.parametrize("demo_mode", [True, False])
def test_bootstrap_creates_the_demo_admin_only_on_demo_sites(app, monkeypatch, demo_mode):
    for name in ("DEMO_SHOP_PASSWORD", "ADMIN_EMAIL", "ADMIN_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    app.config["DEMO_MODE"] = demo_mode
    with app.app_context():
        db.session.delete(db.session.scalar(select(User)))
        db.session.commit()
    for _ in range(2):
        assert app.test_cli_runner().invoke(args=["bootstrap"]).exit_code == 0
    with app.app_context():
        assert db.session.scalars(select(User.role)).all() == (["admin"] if demo_mode else [])


@pytest.mark.parametrize("demo_mode", [True, False])
def test_bootstrap_sets_fixed_demo_shop_passwords_but_keeps_changed_ones(app, monkeypatch, demo_mode):
    from commands import DEMO_STORE_PASSWORD_HASHES
    monkeypatch.setenv("DEMO_SHOP_PASSWORD", "shop-password-123")
    app.config["DEMO_MODE"] = demo_mode
    find = lambda email: db.session.scalar(select(User).where(User.email == email))
    assert app.test_cli_runner().invoke(args=["bootstrap"]).exit_code == 0
    with app.app_context():
        for email, password_hash in DEMO_STORE_PASSWORD_HASHES.items():
            assert (find(email).password_hash == password_hash) is demo_mode
        assert find("family-fubang@example.com").check_password("shop-password-123")
        find("bento@example.com").set_password("changed-by-shop-1")
        db.session.commit()
    assert app.test_cli_runner().invoke(args=["bootstrap"]).exit_code == 0
    with app.app_context():
        assert find("bento@example.com").check_password("changed-by-shop-1")
