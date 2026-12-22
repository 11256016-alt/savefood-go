import io
import re
from datetime import timedelta
from decimal import Decimal

import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import create_app
from models import Category, Product, Store, User, db, taipei_now


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": "test-key-not-for-production",
                      "SQLALCHEMY_DATABASE_URI": "sqlite://", "WTF_CSRF_ENABLED": True})
    app.static_folder = str(tmp_path)
    with app.app_context():
        db.create_all()
        db.session.add(Category(category_name="麵包"))
        admin = User(email="admin@example.com", role="admin")
        admin.set_password("admin-password")
        db.session.add(admin)
        db.session.commit()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def token(client, path):
    response = client.get(path)
    assert response.status_code == 200
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', response.get_data(as_text=True))
    assert match
    return match.group(1)


def login(client, email, password="password-123"):
    return client.post("/login", data={"csrf_token": token(client, "/login"), "email": email, "password": password})


def logout(client):
    with client.session_transaction() as session:
        session.clear()


def register(client, email, name):
    return client.post("/register", data={"csrf_token": token(client, "/register"), "email": email,
        "password": "password-123", "confirm": "password-123", "store_name": name,
        "contact_name": "聯絡人", "phone": "02-0000-0000", "store_type": "麵包店",
        "address": "臺北市測試地址", "business_hours": "10:00–20:00"})


def form_data(csrf, **overrides):
    now = taipei_now()
    data = {"csrf_token": csrf, "product_name": "測試麵包", "category_id": "1", "description": "測試商品",
            "original_price": "100", "discount_price": "60", "stock": "5",
            "expiration_datetime": (now + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
            "sale_end_datetime": (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")}
    data.update(overrides)
    return data


def picture():
    stream = io.BytesIO()
    Image.new("RGB", (10, 10), "orange").save(stream, "PNG")
    stream.seek(0)
    return stream, "test.png"


def test_registration_approval_listing_stock_and_ownership(client, app):
    assert register(client, "shop@example.com", "測試店").status_code == 302
    assert login(client, "shop@example.com").status_code == 302
    assert client.get("/store/products/new").status_code == 403
    with app.app_context():
        store = db.session.scalar(select(Store).where(Store.store_name == "測試店"))
        store_id = store.id
        assert store.approval_status == "pending"
        assert store.user.password_hash != "password-123"
    logout(client)
    login(client, "admin@example.com", "admin-password")
    assert client.get("/store/").status_code == 403
    csrf = token(client, "/admin/")
    assert client.post(f"/admin/stores/{store_id}/approve", data={"csrf_token": csrf}).status_code == 302
    logout(client)
    login(client, "shop@example.com")
    data = form_data(token(client, "/store/products/new"), image=picture())
    assert client.post("/store/products/new", data=data).status_code == 302
    with app.app_context():
        product = db.session.scalar(select(Product))
        product_id = product.id
        assert product.stock == 5
    assert "測試麵包" in client.get("/products?q=麵包&area=臺北&type=麵包店&category=1").get_data(as_text=True)
    assert "測試麵包" not in client.get("/products?q=不存在").get_data(as_text=True)
    csrf = token(client, "/store/")
    assert client.post(f"/store/products/{product_id}/sold-out", data={"csrf_token": csrf}).status_code == 302
    detail = client.get(f"/products/{product_id}").get_data(as_text=True)
    assert "售完" in detail and "剩餘 0 份" in detail
    update = form_data(token(client, f"/store/products/{product_id}/edit"), stock="3",
                       original_price="99999999.99", discount_price="99999998.99")
    assert client.post(f"/store/products/{product_id}/edit", data=update).status_code == 302
    detail = client.get(f"/products/{product_id}").get_data(as_text=True)
    assert "剩餘 3 份" in detail and "99999998.99" in detail and "99999999.99" in detail
    logout(client)
    register(client, "other@example.com", "其他店")
    with app.app_context():
        other = db.session.scalar(select(Store).where(Store.store_name == "其他店"))
        other.approval_status = "approved"
        db.session.commit()
    login(client, "other@example.com")
    assert client.get(f"/store/products/{product_id}/edit").status_code == 403
    assert client.post(f"/store/products/{product_id}/sold-out", data={"csrf_token": token(client, "/store/")}).status_code == 403


def test_form_validation_image_csrf_and_expiry(client, app):
    register(client, "shop@example.com", "測試店")
    with app.app_context():
        store = db.session.scalar(select(Store))
        store.approval_status = "approved"
        db.session.commit()
    login(client, "shop@example.com")
    assert client.post("/store/products/new", data={}).status_code == 400
    csrf = token(client, "/store/products/new")
    invalid = form_data(csrf, discount_price="101", stock="-1", image=picture(),
                        sale_end_datetime=(taipei_now() + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M"))
    html = client.post("/store/products/new", data=invalid).get_data(as_text=True)
    assert "優惠價不得高於原價" in html and "最後販售時間不得晚於有效期限" in html
    bad_image = form_data(csrf, image=(io.BytesIO(b"not an image"), "test.png"))
    assert "圖片無效" in client.post("/store/products/new", data=bad_image).get_data(as_text=True)
    bad_price = form_data(csrf, original_price="NaN", image=picture())
    assert client.post("/store/products/new", data=bad_price).status_code == 200
    bad_precision = form_data(csrf, original_price="100.001", image=picture())
    assert "價格最多只能有兩位小數" in client.post("/store/products/new", data=bad_precision).get_data(as_text=True)
    assert client.post("/store/products/new", data=form_data(csrf, image=picture())).status_code == 302
    with app.app_context():
        product = db.session.scalar(select(Product))
        product_id = product.id
        product.sale_end_datetime = taipei_now() - timedelta(minutes=1)
        db.session.commit()
    assert client.get(f"/products/{product_id}").status_code == 404
    assert "測試麵包" not in client.get("/products").get_data(as_text=True)


def test_admin_takedown_and_rejection_hide_products(client, app):
    register(client, "shop@example.com", "測試店")
    with app.app_context():
        store = db.session.scalar(select(Store))
        store.approval_status = "approved"
        product = Product(store=store, category_id=1, product_name="測試商品", description="描述",
                          image_path="images/bread.svg", original_price=Decimal("10"), discount_price=Decimal("5"),
                          stock=1, expiration_datetime=taipei_now() + timedelta(days=2),
                          sale_end_datetime=taipei_now() + timedelta(days=1))
        db.session.add(product)
        db.session.commit()
        store_id, product_id = store.id, product.id
    login(client, "admin@example.com", "admin-password")
    csrf = token(client, "/admin/")
    client.post(f"/admin/stores/{store_id}/reject", data={"csrf_token": csrf, "reason": "資料不完整"})
    assert client.get(f"/products/{product_id}").status_code == 404
    client.post(f"/admin/stores/{store_id}/approve", data={"csrf_token": csrf})
    assert client.get(f"/products/{product_id}").status_code == 200
    client.post(f"/admin/products/{product_id}/remove", data={"csrf_token": csrf})
    assert client.get(f"/products/{product_id}").status_code == 404
    logout(client)
    login(client, "shop@example.com")
    assert client.post(f"/store/products/{product_id}/publish", data={"csrf_token": token(client, "/store/")}).status_code == 403


def test_demo_seed_can_be_used_to_log_in(client, app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["init-db"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(args=["seed-demo"], input="password-123\npassword-123\n")
    assert result.exit_code == 0, result.output
    assert login(client, "bakery@example.com").status_code == 302
    assert "全聯福利中心 中正華山門市" in client.get("/store/").get_data(as_text=True)
    assert "濃厚鮮奶布丁" in client.get("/products?q=布丁").get_data(as_text=True)


def test_database_constraints(app):
    with app.app_context():
        user = User(email="owner@example.com", role="store")
        user.set_password("password-123")
        store = Store(user=user, store_name="店家", contact_name="聯絡人", phone="123",
                      store_type="麵包店", address="測試地址", business_hours="每日")
        product = Product(store=store, category_id=1, product_name="商品", description="描述",
                          image_path="images/bread.svg", original_price=Decimal("10.00"),
                          discount_price=Decimal("5.00"), stock=1,
                          expiration_datetime=taipei_now() + timedelta(days=2),
                          sale_end_datetime=taipei_now() + timedelta(days=1))
        db.session.add(product)
        db.session.commit()
        for field, value in (("stock", -1), ("discount_price", Decimal("11.00")),
                             ("sale_end_datetime", product.expiration_datetime + timedelta(days=1))):
            setattr(product, field, value)
            with pytest.raises(IntegrityError):
                db.session.commit()
            db.session.rollback()


def test_demo_app_uses_its_own_sqlite_database(tmp_path, monkeypatch):
    import demo

    path = tmp_path / "demo.sqlite3"
    monkeypatch.setattr(demo, "DEMO_DATABASE", path)
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://ignored:ignored@localhost/ignored")
    demo_app = demo.create_demo_app()
    assert demo_app.config["DEMO_MODE"] is True
    with demo_app.app_context():
        assert db.engine.url.drivername == "sqlite"
        assert db.engine.url.database == str(path)
    runner = demo_app.test_cli_runner()
    result = runner.invoke(args=["init-db"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(args=["create-admin", "--email", "admin@example.com"],
                           input="demo-password-123\ndemo-password-123\n")
    assert result.exit_code == 0, result.output
    client = demo_app.test_client()
    assert login(client, "admin@example.com", "demo-password-123").location.endswith("/admin/")
    assert client.get("/admin/").status_code == 200
    result = runner.invoke(args=["create-admin", "--email", "admin@example.com"],
                           input="different-password\ndifferent-password\n")
    assert result.exit_code != 0
    logout(client)
    assert login(client, "admin@example.com", "demo-password-123").location.endswith("/admin/")


def test_paginated_search_and_nearby_store(client, app):
    with app.app_context():
        user = User(email="shop@example.com", role="store")
        user.set_password("password-123")
        store = Store(user=user, store_name="附近示範店", contact_name="聯絡人", phone="123",
                      store_type="麵包店", address="臺北市測試地址", business_hours="每日",
                      approval_status="approved")
        db.session.add(store)
        for n in range(17):
            db.session.add(Product(store=store, category_id=1, product_name=f"測試麵包{n}",
                                  description="描述", image_path="images/bread.svg",
                                  original_price=Decimal("10.00"), discount_price=Decimal("2.00" if n == 0 else "5.00"),
                                  stock=0 if n == 1 else 1, expiration_datetime=taipei_now() + timedelta(days=2),
                                  sale_end_datetime=taipei_now() + timedelta(days=1)))
        db.session.commit()
        store_id = store.id
    response = client.get("/products?q=麵包&category=1&area=臺北&type=麵包店")
    html = response.get_data(as_text=True)
    assert response.status_code == 200 and html.count('class="product-card"') == 8
    assert 'page=2' in html and 'category=1' in html
    assert client.get("/products?q=麵包&category=1&area=臺北&type=麵包店&page=2").get_data(as_text=True).count('class="product-card"') == 8
    assert client.get("/products?q=麵包&page=3").get_data(as_text=True).count('class="product-card"') == 1
    deals = client.get("/products?sort=deal").get_data(as_text=True)
    assert deals.index("測試麵包0") < deals.index("測試麵包16")
    assert "測試麵包1</h3>" not in deals
    assert "附近示範店" in client.get("/stores?area=臺北").get_data(as_text=True)
    assert "附近示範店" not in client.get("/stores?area=高雄").get_data(as_text=True)
    assert client.get(f"/stores/{store_id}").get_data(as_text=True).count('class="product-card"') == 8
    assert client.get(f"/stores/{store_id}?page=2").get_data(as_text=True).count('class="product-card"') == 8
    assert client.get(f"/stores/{store_id}?page=3").get_data(as_text=True).count('class="product-card"') == 0
    assert client.get("/").get_data(as_text=True).count('class="product-card"') == 4
    login(client, "shop@example.com")
    assert client.get("/store/products").get_data(as_text=True).count('class="management-item"') == 8
    assert client.get("/store/products?page=3").get_data(as_text=True).count('class="management-item"') == 1
    logout(client)
    login(client, "admin@example.com", "admin-password")
    assert client.get("/admin/products").get_data(as_text=True).count('class="management-item"') == 8
    assert client.get("/admin/products?page=3").get_data(as_text=True).count('class="management-item"') == 1


def test_nearby_store_cards_count_only_available_products_and_link_to_details(client, app):
    with app.app_context():
        now = taipei_now()
        stores = []
        for n, address in enumerate(("臺北市大安區測試路 123 號", "無法辨識的地址")):
            user = User(email=f"nearby{n}@example.com", role="store")
            user.set_password("password-123")
            store = Store(user=user, store_name=f"附近店家{n}", contact_name="聯絡人",
                          phone=f"02-1234-567{n}", store_type="麵包店", address=address,
                          business_hours="09:00–18:00", approval_status="approved")
            stores.append(store)
            db.session.add(store)
        for name, stock, status, sale_end, expiry in (
            ("在售商品", 3, "active", now + timedelta(days=1), now + timedelta(days=2)),
            ("售完商品", 0, "active", now + timedelta(days=1), now + timedelta(days=2)),
            ("下架商品", 2, "inactive", now + timedelta(days=1), now + timedelta(days=2)),
            ("截止商品", 2, "active", now - timedelta(minutes=1), now + timedelta(days=1)),
            ("過期商品", 2, "active", now - timedelta(days=2), now - timedelta(days=1)),
        ):
            db.session.add(Product(store=stores[0], category_id=1, product_name=name, description="描述",
                                   image_path="images/bread.svg", original_price=Decimal("10.00"),
                                   discount_price=Decimal("5.00"), stock=stock, status=status,
                                   expiration_datetime=expiry, sale_end_datetime=sale_end))
        db.session.commit()
        first_id, second_id = (store.id for store in stores)

    html = client.get("/stores").get_data(as_text=True)
    cards = re.findall(r'<a class="store-card".*?</a>', html, re.DOTALL)
    assert len(cards) == 2
    first = next(card for card in cards if "附近店家0" in card)
    second = next(card for card in cards if "附近店家1" in card)
    assert f'href="/stores/{first_id}"' in first and "臺北市大安區" in first
    assert "販售中 1 項商品" in first and "查看店家" in first
    assert "測試路" not in first and "02-1234-5670" not in first and "09:00–18:00" not in first
    assert f'href="/stores/{second_id}"' in second and "地區未能辨識" in second
    assert "販售中 0 項商品" in second and "無法辨識的地址" not in second

    detail = client.get(f"/stores/{first_id}").get_data(as_text=True)
    assert all(value in detail for value in ("附近店家0", "麵包店", "臺北市大安區測試路 123 號",
                                               "02-1234-5670", "09:00–18:00", "查看地圖", "在售商品"))
    assert all(name not in detail for name in ("售完商品", "下架商品", "截止商品", "過期商品"))
    assert "售完商品" in client.get("/products").get_data(as_text=True)
    assert "目前沒有符合條件的商品" in client.get(f"/stores/{second_id}").get_data(as_text=True)


def test_navigation_follows_role_and_store_approval(client, app):
    def nav(response, css_class):
        match = re.search(rf'<nav class="{css_class}".*?</nav>', response.get_data(as_text=True), re.DOTALL)
        assert match
        return match.group()

    guest_nav = nav(client.get("/"), "site-nav")
    assert all(label in guest_nav for label in ("首頁", "探索商品", "附近店家", "店家登入"))
    assert 'href="/login"' in guest_nav and "管理後台" not in guest_nav
    assert client.get("/store/").status_code == 302
    assert client.get("/admin/").status_code == 302

    register(client, "shop@example.com", "導覽測試店")
    assert login(client, "shop@example.com").location.endswith("/store/")
    pending_nav = nav(client.get("/store/"), "site-nav")
    assert 'aria-disabled="true"' in pending_nav and "查看商店" in pending_nav
    assert 'href="/stores/' not in pending_nav
    with app.app_context():
        store = db.session.scalar(select(Store).where(Store.store_name == "導覽測試店"))
        store.approval_status = "approved"
        store_id = store.id
        db.session.commit()

    dashboard = client.get("/store/")
    store_nav = nav(dashboard, "site-nav")
    assert all(label in store_nav for label in ("店家管理中心", "查看商店", "店家設定", "登出"))
    assert all(label not in store_nav for label in ("首頁", "探索商品", "附近店家", "管理後台"))
    assert f'href="/stores/{store_id}"' in store_nav and client.get(f"/stores/{store_id}").status_code == 200
    assert dashboard.get_data(as_text=True).count('href="/store/settings"') == 1
    tabs = nav(dashboard, "dashboard-tabs")
    assert all(label in tabs for label in ("總覽", "商品管理", "新增商品"))
    assert "店家設定" not in tabs and re.search(r'href="/store/"\s+aria-current="page"', tabs)
    settings = client.get("/store/settings")
    assert settings.status_code == 200
    assert re.search(r'href="/store/settings"\s+aria-current="page"', nav(settings, "site-nav"))
    assert "dashboard-tabs" not in settings.get_data(as_text=True)
    assert re.search(r'href="/stores/\d+"\s+aria-current="page"',
                     nav(client.get(f"/stores/{store_id}"), "site-nav"))
    assert client.get("/admin/").status_code == 403

    logout(client)
    assert login(client, "admin@example.com", "admin-password").location.endswith("/admin/")
    admin = client.get("/admin/")
    admin_nav = nav(admin, "site-nav")
    assert "管理後台" in admin_nav and "登出" in admin_nav
    assert all(label not in admin_nav for label in ("首頁", "探索商品", "附近店家", "店家管理中心", "店家設定"))
    assert all(label in nav(admin, "dashboard-tabs") for label in ("管理總覽", "店家審核", "商品管理"))
    assert client.get("/store/").status_code == 403
    assert client.get("/store/settings").status_code == 403


def test_role_tabs_and_store_settings(client, app):
    register(client, "shop@example.com", "原店名")
    login(client, "shop@example.com")
    for path in ("/store/", "/store/products", "/store/settings"):
        assert client.get(path).status_code == 200
    assert client.get("/store/products/new").status_code == 403
    assert client.get("/admin/stores").status_code == 403
    csrf = token(client, "/store/settings")
    data = {"csrf_token": csrf, "store_name": "新店名", "contact_name": "聯絡人",
            "phone": "123", "store_type": "咖啡廳", "address": "新地址", "business_hours": "10:00"}
    assert client.post("/store/settings", data=data).status_code == 302
    with app.app_context():
        store = db.session.scalar(select(Store))
        assert store.store_name == "新店名" and store.address == "新地址"
        assert store.approval_status == "pending"
    logout(client)
    login(client, "admin@example.com", "admin-password")
    for path in ("/admin/", "/admin/stores", "/admin/products"):
        assert client.get(path).status_code == 200
    data["csrf_token"] = token(client, "/admin/")
    assert client.post("/store/settings", data=data).status_code == 403
