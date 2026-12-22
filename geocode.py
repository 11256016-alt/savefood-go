"""把店家地址換成座標：OpenStreetMap Nominatim（免金鑰，結果可儲存，須標示來源）。

使用規範：每秒最多一次、不可邊打字邊查詢，所以只在地址輸入完成後查一次，並快取結果。
https://operations.osmfoundation.org/policies/nominatim/
"""
import json
import os
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ENDPOINT = "https://nominatim.openstreetmap.org/search"
USER_AGENT = os.environ.get("GEOCODER_USER_AGENT") or "store-address-lookup/1.0"
TIMEOUT = 6
CACHE_SIZE = 256
SECTIONS = dict(zip("123456789", "一二三四五六七八九"))

ADDRESS = re.compile(
    r"^\d{0,6}(?:臺灣省?)?(?P<city>[^\d]{2}[縣市])(?P<district>[^\d]{1,3}?[鄉鎮市區](?!區))?"
    r"(?:[^\d]{1,4}?[村里])?(?:\d+鄰)?"
    r"(?P<road>[^\d號]{2,}?(?:路|街|大道)(?:[一二三四五六七八九十]+段)?(?:\d+巷)?(?:\d+弄)?)"
    r"(?P<number>\d+)(?:[之-](?P<sub>\d+))?號(?:之(?P<after>\d+))?")

_lock = threading.Lock()
_last_request = 0.0
_cache = OrderedDict()


class GeocodeError(Exception):
    """The lookup service could not be reached; the address itself may be fine."""


def parse_address(address):
    """Split a Taiwanese address into (city, district, road, number, sub-number), or None if incomplete."""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", address or "")).replace("台", "臺")
    text = re.sub(r"([1-9])段", lambda m: SECTIONS[m[1]] + "段", text)
    match = ADDRESS.match(text)
    if not match:
        return None
    return match["city"], match["district"] or "", match["road"], match["number"], match["sub"] or match["after"] or ""


def _fetch(params):
    global _last_request
    with _lock:
        time.sleep(max(0.0, _last_request + 1 - time.monotonic()))
        _last_request = time.monotonic()
    request = Request(f"{ENDPOINT}?{urlencode(params)}", headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            return json.load(response)
    except (URLError, OSError, ValueError) as exc:
        raise GeocodeError(str(exc)) from exc


def _numbers(result):
    text = result.get("address", {}).get("house_number") or ""
    return {n.strip().replace("號", "").replace("-", "之") for n in re.split(r"[;,、]", text)}


def _search(city, district, road, number):
    results = _fetch({"street": f"{number} {road}", "county" if city.endswith("縣") else "city": city,
                      "countrycodes": "tw", "format": "jsonv2", "addressdetails": 1, "limit": 5,
                      "accept-language": "zh-TW"})
    # 只接受路名、行政區與門牌都相符的結果；查無門牌時服務會回傳整條路的中點，不能當成店家位置。
    matches = []
    for result in results:
        place = result.get("display_name", "").replace("台", "臺")
        if (number in _numbers(result) and city in place and district in place
                and result["address"].get("road", "").replace("台", "臺") == road):
            matches.append(result)
    if not matches:
        return None
    best = min(matches, key=lambda result: len(_numbers(result)))
    return round(float(best["lat"]), 6), round(float(best["lon"]), 6)


def locate(address):
    """Return {"latitude", "longitude", "exact"} for an address, or None when its number is not found."""
    parts = parse_address(address)
    if not parts:
        return None
    if parts in _cache:
        return _cache[parts]
    city, district, road, number, sub = parts
    found = None
    # 「4 號之 3」這類附號常沒有獨立資料，退回主門牌並標明是約略位置。
    for candidate in ([f"{number}之{sub}"] if sub else []) + [number]:
        point = _search(city, district, road, candidate)
        if point:
            found = {"latitude": point[0], "longitude": point[1], "exact": not sub or candidate != number}
            break
    _cache[parts] = found
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return found
