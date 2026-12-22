"""店家地址自動定位；以假的查詢結果測試，不連外部服務。"""
import pytest

import geocode
from models import Store, db
from sqlalchemy import select
from test_map import make_store, page
from test_mvp import app, client, login, token  # noqa: F401  (shared fixtures)


def result(number, road="濟南路二段", lat="25.0401", lon="121.5281", area="中正區, 臺北市"):
    return {"lat": lat, "lon": lon, "display_name": f"{number}, {road}, {area}, 臺灣",
            "address": {"house_number": number, "road": road}}


@pytest.mark.parametrize("address, expected", [
    ("100臺北市中正區文北里濟南路二段6號", ("臺北市", "中正區", "濟南路二段", "6", "")),
    ("台北市中正區濟南路2段 ６ 號 3樓", ("臺北市", "中正區", "濟南路二段", "6", "")),
    ("臺北市中正區青島東路7之4號1樓", ("臺北市", "中正區", "青島東路", "7", "4")),
    ("臺北市中正區林森南路4號之3", ("臺北市", "中正區", "林森南路", "4", "3")),
    ("臺北市中正區濟南路二段3-7號1樓", ("臺北市", "中正區", "濟南路二段", "3", "7")),
    ("臺北市大安區忠孝東路四段216巷27弄1號", ("臺北市", "大安區", "忠孝東路四段216巷27弄", "1", "")),
    ("高雄市前鎮區中山二路2號", ("高雄市", "前鎮區", "中山二路", "2", "")),
    ("新竹縣竹北市光明六路10號", ("新竹縣", "竹北市", "光明六路", "10", "")),
    ("臺北市測試地址", None), ("濟南路二段6號", None), ("臺北市中正區濟南路二段", None), ("", None),
])
def test_parse_address(address, expected):
    assert geocode.parse_address(address) == expected


def test_only_the_matching_house_number_is_used(monkeypatch):
    calls = []
    replies = [result(None), result("60"), result("6", road="濟南路一段"), result("6", area="板橋區, 新北市"),
               result("4;6", lat="25.1"), result("6號")]
    monkeypatch.setattr(geocode, "_fetch", lambda params: calls.append(params) or replies)
    found = {"latitude": 25.0401, "longitude": 121.5281, "exact": True}
    assert geocode.locate("臺北市中正區濟南路二段6號") == found
    assert geocode.locate("台北市中正區濟南路2段6號5樓") == found and len(calls) == 1, "same number is cached"
    assert geocode.locate("臺北市中正區濟南路二段8號") is None


def test_sub_number_falls_back_to_the_main_number(monkeypatch):
    monkeypatch.setattr(geocode, "_fetch", lambda params: [result("3")])
    assert geocode.locate("臺北市中正區濟南路二段3之7號")["exact"] is False
    monkeypatch.setattr(geocode, "_fetch", lambda params: [result("5-1")])
    assert geocode.locate("臺北市中正區濟南路二段5之1號")["exact"] is True


def test_locate_endpoint(client, app, monkeypatch):
    with app.app_context():
        make_store("定位店", email="shop@example.com")
    assert client.post("/store/locate", data={"address": "x"}).status_code == 400
    login(client, "shop@example.com")
    csrf = token(client, "/store/settings")

    def ask(address):
        return client.post("/store/locate", data={"address": address}, headers={"X-CSRFToken": csrf}).get_json()

    address = "臺北市中正區濟南路二段6號"
    assert ask("濟南路") == {"status": "incomplete"}
    assert ask(address) == {"status": "unavailable"}, "failures are not cached"
    monkeypatch.setattr(geocode, "_fetch", lambda params: [result("6")])
    assert ask(address) == {"status": "found", "latitude": 25.0401, "longitude": 121.5281, "exact": True}
    assert ask("臺北市中正區濟南路二段999號") == {"status": "missing"}
    assert client.post("/store/locate", data={"address": address}).status_code == 400


def test_saving_a_new_address_moves_the_pin_unless_it_was_placed_by_hand(client, app, monkeypatch):
    with app.app_context():
        make_store("定位店", 25.05, 121.52, email="shop@example.com")
    login(client, "shop@example.com")
    csrf = token(client, "/store/settings")
    monkeypatch.setattr(geocode, "_fetch", lambda params: [result("6"), result("8")])

    def save(address, latitude, longitude):
        data = {"csrf_token": csrf, "store_name": "定位店", "contact_name": "甲", "phone": "1", "store_type": "其他",
                "address": address, "business_hours": "1", "latitude": latitude, "longitude": longitude}
        assert client.post("/store/settings", data=data).status_code == 302
        with app.app_context():
            store = db.session.scalar(select(Store))
            return store.latitude, store.longitude

    assert save("臺北市中正區濟南路二段6號", "25.05", "121.52") == (25.0401, 121.5281)
    assert save("臺北市中正區濟南路二段8號", "25.06", "121.53") == (25.06, 121.53)
    assert save("臺北市中正區濟南路二段8號3樓", "25.06", "121.53") == (25.06, 121.53)
    assert save("臺北市中正區濟南路二段99號", "25.06", "121.53") == (25.06, 121.53)
    assert "無法自動定位" in page(client, "/store/settings")


@pytest.mark.parametrize("online, location", [(True, (25.0401, 121.5281)), (False, (None, None))])
def test_registration_marks_the_address(client, app, monkeypatch, online, location):
    if online:
        monkeypatch.setattr(geocode, "_fetch", lambda params: [result("6")])
    data = {"csrf_token": token(client, "/register"), "email": "new@example.com", "password": "password-123",
            "confirm": "password-123", "store_name": "新店", "contact_name": "甲", "phone": "1", "store_type": "其他",
            "address": "臺北市中正區濟南路二段6號", "business_hours": "1"}
    assert client.post("/register", data=data).status_code == 302
    with app.app_context():
        store = db.session.scalar(select(Store))
        assert (store.latitude, store.longitude) == location
