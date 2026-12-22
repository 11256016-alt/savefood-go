"""首頁地圖、距離、店家位置標示、真實門市資料與模擬庫存的每日續期。"""
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import inspect, select, text

from commands import ADDED_COLUMNS, CATEGORIES, VIRTUAL_DESCRIPTION, VIRTUAL_STORES
from forms import STORE_TYPES
from geo import ORIGIN, distance_from_origin, distance_text, shop_query
from models import Category, Product, Store, User, db, renew_daily_products, taipei_now
from real_data import PROGRAMS, REAL_STORES, batch_times, discount_price
from test_mvp import app, client, form_data, login, logout, token  # noqa: F401  (shared fixtures)

STATIC = Path(__file__).resolve().parent.parent / "static"


def make_store(name, latitude=None, longitude=None, status="approved", address="臺北市中正區測試路 1 號", email=None):
    user = User(email=email or f"shop{db.session.query(User).count()}@example.com", role="store")
    user.set_password("password-123")
    store = Store(user=user, store_name=name, contact_name="甲", phone="02-1111-2222", store_type="便利商店",
                  address=address, business_hours="24 小時營業", approval_status=status,
                  latitude=latitude, longitude=longitude)
    db.session.add(store)
    db.session.commit()
    return store


def add_product(store, name="測試飯糰", stock=3, daily_stock=None, sale_end=None, description="說明"):
    sale_end = sale_end or taipei_now() + timedelta(hours=5)
    product = Product(store=store, category_id=db.session.scalar(select(Category.id)), product_name=name,
                      description=description, image_path="images/bread.svg", original_price=Decimal("100"),
                      discount_price=Decimal("65"), stock=stock, daily_stock=daily_stock,
                      sale_end_datetime=sale_end, expiration_datetime=sale_end + timedelta(hours=1))
    db.session.add(product)
    db.session.commit()
    return product


def page(client, path):
    response = client.get(path)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def map_data(html):
    return json.loads(re.search(r'<script type="application/json" id="map-data">(.*?)</script>', html, re.S).group(1))


def in_order(html, *words):
    positions = [html.index(word) for word in words]
    return positions == sorted(positions)


# ---- 距離 ---------------------------------------------------------------------------------

def test_distance_from_campus():
    assert ORIGIN["name"] == "國立臺北商業大學"
    assert distance_from_origin(ORIGIN["latitude"], ORIGIN["longitude"]) == 0
    assert distance_from_origin(None, 121.5) is None and distance_from_origin(25.0, None) is None
    assert distance_from_origin(25.042442, 121.526566) == 114
    assert abs(distance_from_origin(ORIGIN["latitude"] + 1, ORIGIN["longitude"]) - 111_195) < 5
    assert [distance_text(m) for m in (None, 0, 999, 1000, 1249)] == ["", "0 公尺", "999 公尺", "1.0 公里", "1.2 公里"]


@pytest.mark.parametrize("address, expected", [
    ("臺北市中正區紹興北街3號1樓B1", "臺北市中正區紹興北街3號"),
    ("臺北市中正區青島東路7之4號1樓", "臺北市中正區青島東路7之4號"),
    ("臺北市中正區林森南路4號之3", "臺北市中正區林森南路4號之3"),
    ("臺北市中正區忠孝東路一段72號76號1樓", "臺北市中正區忠孝東路一段72號"),
    ("臺北市測試地址", "臺北市測試地址"),
])
def test_map_links_search_by_street_number(address, expected):
    assert shop_query("測試店", address) == f"測試店 {expected}"


# ---- 首頁地圖 -----------------------------------------------------------------------------

def test_home_map_lists_approved_located_stores_nearest_first(client, app):
    with app.app_context():
        make_store("遠的店", 25.10, 121.60)
        near = make_store("近的店", 25.0424, 121.5265)
        make_store("中間的店", 25.045, 121.5254)
        make_store("待審店", 25.0424, 121.5255, status="pending")
        make_store("沒標位置的店")
        add_product(near)
        add_product(near, "售完品", stock=0)
        near_id = near.id
    html = page(client, "/")
    data = map_data(html)
    assert data["origin"]["name"] == "國立臺北商業大學" and data["origin"]["latitude"] == ORIGIN["latitude"]
    assert [store["name"] for store in data["stores"]] == ["近的店", "中間的店", "遠的店"]
    first = data["stores"][0]
    assert first["url"] == f"/stores/{near_id}" and first["count"] == 1 and first["distance"] == "距北商 107 公尺"
    assert "travelmode=walking" in first["walk"] and data["stores"][2]["distance"].endswith("公里")
    assert html.count("data-map-store") == 3 and "待審店" not in html and "沒標位置的店" not in html
    recommended, nearby = html.split('id="map-heading"')
    assert "為你推薦的好食" in recommended and "北商周邊惜食地圖" in nearby
    assert in_order(nearby, "近的店", "中間的店", "遠的店")
    assert "js/map.js" in html and html.count("integrity=") == 2


def test_home_map_without_stores_keeps_the_origin(client):
    html = page(client, "/")
    assert map_data(html)["stores"] == [] and "目前還沒有標示位置的店家" in html


def test_store_names_cannot_break_out_of_the_map_data(client, app):
    name = "</script><img src=x onerror=alert(1)>"
    with app.app_context():
        make_store(name, 25.0424, 121.5265)
    html = page(client, "/")
    assert "<img src=x" not in html and map_data(html)["stores"][0]["name"] == name


def test_map_script_only_loads_where_a_map_is_shown(client):
    assert all("leaflet" not in page(client, path) for path in ("/products", "/stores", "/login", "/register"))


# ---- 由近到遠、地區與店名搜尋 --------------------------------------------------------------

def test_stores_and_products_can_be_listed_nearest_first(client, app):
    with app.app_context():
        for name, latitude, longitude in (("沒標位置的店", None, None), ("遠的店", 25.10, 121.60), ("近的店", 25.0424, 121.5265)):
            add_product(make_store(name, latitude, longitude), f"{name}的商品")
    html = page(client, "/stores")
    assert in_order(html, "近的店", "遠的店", "沒標位置的店") and html.count("距北商") == 2
    assert in_order(page(client, "/products?sort=near"), "近的店的商品", "遠的店的商品", "沒標位置的店的商品")


def test_area_and_chain_names_match_common_spellings(client, app):
    with app.app_context():
        add_product(make_store("7-ELEVEN 測試門市", address="臺北市中正區甲路"), "甲商品")
        add_product(make_store("全家 測試店", address="台中市西區乙路"), "乙商品")
    for area, found, hidden in (("台北市", "甲商品", "乙商品"), ("臺北市", "甲商品", "乙商品"), ("臺中市", "乙商品", "甲商品")):
        html = page(client, f"/products?area={area}")
        assert found in html and hidden not in html
        assert ("7-ELEVEN" in page(client, f"/stores?area={area}")) == (found == "甲商品")
    for keyword in ("7-11", "711", "小七", "7-eleven"):
        html = page(client, f"/products?q={keyword}")
        assert "甲商品" in html and "乙商品" not in html
    assert "甲商品" not in page(client, "/products?area=%25") and "7-ELEVEN" not in page(client, "/stores?area=_")


def test_detail_pages_link_to_the_exact_shop(client, app):
    with app.app_context():
        store = make_store("近的店", 25.0424, 121.5265)
        unmarked = make_store("沒標位置的店")
        store_id, unmarked_id, product_id = store.id, unmarked.id, add_product(store).id
    html = page(client, f"/stores/{store_id}")
    assert "（距北商 107 公尺）" in html and "查看地圖" in html and "從北商步行導航" in html
    assert "query=%E8%BF%91%E7%9A%84%E5%BA%97+" in html and "origin=%E5%9C%8B%E7%AB%8B" in html
    assert "（距北商 107 公尺）" in page(client, f"/products/{product_id}")
    assert "距北商" not in page(client, f"/stores/{unmarked_id}")


# ---- 店家自行標示位置 ----------------------------------------------------------------------

def test_store_marks_its_location(client, app):
    with app.app_context():
        make_store("位置測試店", email="shop@example.com")
    login(client, "shop@example.com")
    assert "尚未標示地圖位置" in page(client, "/store/")
    csrf = token(client, "/store/settings")
    base = {"csrf_token": csrf, "store_name": "位置測試店", "contact_name": "甲", "phone": "123",
            "store_type": "便利商店", "address": "臺北市中正區測試路 1 號", "business_hours": "10:00"}

    def save(**location):
        response = client.post("/store/settings", data=base | location)
        with app.app_context():
            store = db.session.scalar(select(Store))
            return response, (store.latitude, store.longitude)

    response, location = save(latitude="25.04240049", longitude="121.5265")
    assert response.status_code == 302 and location == (25.0424, 121.5265)
    assert "尚未標示地圖位置" not in page(client, "/store/")
    assert 'value="25.0424"' in page(client, "/store/settings")
    assert save()[1] == (25.0424, 121.5265), "a form without the fields keeps the saved location"
    for bad in ({"latitude": "35.6", "longitude": "139.7"}, {"latitude": "nan", "longitude": "121.5"},
                {"latitude": "25.04", "longitude": "200"}, {"latitude": "abc", "longitude": "121.5"}):
        response, location = save(**bad)
        assert response.status_code == 200 and "field-error" in response.get_data(as_text=True), bad
        assert location == (25.0424, 121.5265)
    assert save(latitude="25.04", longitude="")[1] == (None, None)


# ---- 真實門市資料 --------------------------------------------------------------------------

def test_real_shops_are_near_campus_and_priced_by_the_published_rules():
    assert len({shop["email"] for shop in REAL_STORES}) == len({shop["store_name"] for shop in REAL_STORES}) == len(REAL_STORES)
    assert set(VIRTUAL_STORES) <= {shop["email"] for shop in REAL_STORES}
    for shop in REAL_STORES:
        assert shop["address"].startswith("臺北市中正區") and shop["store_type"] in STORE_TYPES
        assert distance_from_origin(shop["latitude"], shop["longitude"]) <= 400
        assert any(product[-1] for product in shop["products"]) == shop.get("approved", True)
        for name, category, image, original, _, _, stock in shop["products"]:
            price = discount_price(shop["program"], original)
            assert 0 < price < original and abs(price - original * Decimal(PROGRAMS[shop["program"]]["rate"])) < 1, name
            assert category in CATEGORIES and 0 <= stock <= 9 and (STATIC / image).is_file()
    assert [discount_price("seven", 99), discount_price("family", 45), discount_price("pxmart", 25)] == [64, 32, 20]


@pytest.mark.parametrize("closes, expires, now, sale_end, expiration", [
    (None, 27 * 60, "2026-12-22 02:00", "2026-12-22 03:00", "2026-12-22 03:00"),
    (None, 27 * 60, "2026-12-22 03:00", "2026-12-23 03:00", "2026-12-23 03:00"),
    (23 * 60, 1439, "2026-12-22 22:59", "2026-12-22 23:00", "2026-12-22 23:59"),
    (23 * 60, 1439, "2026-12-31 23:30", "2027-01-01 23:00", "2027-01-01 23:59"),
])
def test_batch_times(closes, expires, now, sale_end, expiration):
    result = batch_times(closes, expires, datetime.fromisoformat(now))
    assert result == (datetime.fromisoformat(sale_end), datetime.fromisoformat(expiration))


def test_seeded_site_shows_only_real_shops(client, app):
    runner = app.test_cli_runner()
    runner.invoke(args=["init-db"])
    assert runner.invoke(args=["seed-demo"], input="password-123\npassword-123\n").exit_code == 0
    again = runner.invoke(args=["seed-demo"], input="password-456\npassword-456\n")
    assert "已加入 0 間" in again.output
    html = page(client, "/")
    approved = [shop["store_name"] for shop in REAL_STORES if shop.get("approved", True)]
    assert sorted(store["name"] for store in map_data(html)["stores"]) == sorted(approved)
    assert html.count('class="product-card"') == 4 and "7-ELEVEN 鑫杭門市" in html
    assert all(store["count"] for store in map_data(html)["stores"])
    assert all(name not in html + page(client, "/stores") for name in VIRTUAL_STORES.values())


# ---- 模擬庫存每日續期 ----------------------------------------------------------------------

def test_simulated_products_roll_over_but_shop_products_expire(client, app):
    now = taipei_now()
    ended = now - timedelta(days=2, hours=1)
    with app.app_context():
        store = make_store("續期測試店", email="shop@example.com")
        simulated = add_product(store, "模擬商品", stock=0, daily_stock=4, sale_end=ended).id
        sold_out = add_product(store, "售完示範", stock=0, daily_stock=0).id
        managed = add_product(store, "店家商品", stock=2, sale_end=ended).id
        assert renew_daily_products(ended - timedelta(minutes=1)) == 0
        assert renew_daily_products(now) == 1 and renew_daily_products(now) == 0
        product = db.session.get(Product, simulated)
        assert product.sale_end_datetime == ended + timedelta(days=3) and product.stock == 4
        assert product.expiration_datetime - product.sale_end_datetime == timedelta(hours=1)
        assert db.session.get(Product, managed).sale_end_datetime == ended
        product.sale_end_datetime, product.expiration_datetime = ended, ended
        db.session.commit()
    html = page(client, "/products")
    assert "模擬商品" in html and "店家商品" not in html
    login(client, "shop@example.com")
    for product_id in (simulated, sold_out, managed):
        path = f"/store/products/{product_id}/edit"
        assert client.post(path, data=form_data(token(client, path), stock="9")).status_code == 302
    with app.app_context():
        stocks = {p.id: (p.stock, p.daily_stock) for p in db.session.scalars(select(Product))}
        assert stocks == {simulated: (9, 9), sold_out: (9, 9), managed: (9, None)}


# ---- 資料庫升級與換掉虛擬店家 ----------------------------------------------------------------

def test_upgrade_adds_missing_columns_to_an_old_database(app):
    with app.app_context():
        for table, column, _ in ADDED_COLUMNS:
            db.session.execute(text(f"ALTER TABLE {table} DROP COLUMN {column}"))
        db.session.commit()
        output = app.test_cli_runner().invoke(args=["upgrade-db"]).output
        assert output.count("已新增") == len(ADDED_COLUMNS)
        for table, column, _ in ADDED_COLUMNS:
            assert column in {c["name"] for c in inspect(db.engine).get_columns(table)}
        store = make_store("升級後的店", 25.0424, 121.5265)
        assert store.distance == 107 and add_product(store).daily_stock is None


def test_use_real_stores_keeps_accounts_and_anything_the_user_changed(client, app):
    runner = app.test_cli_runner()
    runner.invoke(args=["init-db"])
    assert runner.invoke(args=["use-real-stores"]).exit_code == 1
    with app.app_context():
        for email, name in VIRTUAL_STORES.items():
            store = make_store("我改過的店名" if email.startswith("dessert") else name, email=email)
            add_product(store, f"{name}的虛擬商品", description=VIRTUAL_DESCRIPTION)
        mine = db.session.scalar(select(Store).join(User).where(User.email == "bento@example.com"))
        add_product(mine, "我自己加的商品")
    result = runner.invoke(args=["use-real-stores"])
    assert result.exit_code == 0 and "已把 3 間" in result.output and "移除 3 項" in result.output
    with app.app_context():
        names = {email: store.store_name for email, store in db.session.execute(select(User.email, Store).join(Store))}
        products = set(db.session.scalars(select(Product.product_name)))
        assert len(names) == len(REAL_STORES) and names["bento@example.com"] == "7-ELEVEN 鑫杭門市"
        assert names["dessert@example.com"] == "我改過的店名"
        assert "我自己加的商品" in products and "甜甜時光的虛擬商品" in products and "好食便當的虛擬商品" not in products
    for email in ("bento@example.com", "family-fubang@example.com"):
        assert login(client, email).status_code == 302
        logout(client)
    assert runner.invoke(args=["use-real-stores"]).exit_code == 1


def test_error_pages_have_their_own_titles(client):
    assert "<h1>不支援此操作</h1>" in client.post("/products").get_data(as_text=True)
    html = client.get("/nope").get_data(as_text=True)
    assert "<h1>找不到想要的內容</h1>" in html and "<title>找不到想要的內容｜" in html
