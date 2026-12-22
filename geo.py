"""地圖起點（國立臺北商業大學）、直線距離與 Google 地圖連結。"""
import re
from math import asin, cos, radians, sin, sqrt
from urllib.parse import urlencode

# 校名與地址取自學校官網；座標為校區中心（OpenStreetMap relation 4638736）。
ORIGIN = {
    "name": "國立臺北商業大學",
    "short_name": "北商",
    "address": "臺北市中正區濟南路一段321號",
    "latitude": 25.042352,
    "longitude": 121.525439,
}
EARTH_RADIUS_M = 6_371_000
# 緯度越高、一度經度越短；平方後可直接在 SQL 內比較遠近。
LONGITUDE_WEIGHT = cos(radians(ORIGIN["latitude"])) ** 2


def distance_from_origin(latitude, longitude):
    """Straight-line distance in metres from the origin, or None when the location is unknown."""
    if latitude is None or longitude is None:
        return None
    lat1, lng1, lat2, lng2 = map(radians, (ORIGIN["latitude"], ORIGIN["longitude"], latitude, longitude))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return round(2 * EARTH_RADIUS_M * asin(sqrt(h)))


def distance_text(metres):
    if metres is None:
        return ""
    return f"{metres} 公尺" if metres < 1000 else f"{metres / 1000:.1f} 公里"


def shop_query(name, address):
    """Shop name plus street number; with floor details Google Maps may list results instead of opening the shop."""
    return f"{name} {re.sub(r'(號(之[0-9]+)?).*', r'\1', address)}"


def place_url(name, address):
    """Google Maps search by name and address, so the exact shop is found instead of just the building."""
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": shop_query(name, address)})


def walking_url(name, address):
    """Google Maps walking directions from the origin."""
    return "https://www.google.com/maps/dir/?" + urlencode({
        "api": 1, "origin": f"{ORIGIN['name']} {ORIGIN['address']}",
        "destination": shop_query(name, address), "travelmode": "walking"})
