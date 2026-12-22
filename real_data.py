"""示範資料：北商 350 公尺內的真實門市與真實商品。

真實的部分（2026/12/22 逐項查證，來源見 PROGRAMS 與 README）
  * 店名、地址、電話：7-ELEVEN、全家、萊爾富、全聯、星巴克各自的官方門市查詢。
  * 營業時間：7-ELEVEN、全聯、星巴克為官方資料；全家與萊爾富取自 OpenStreetMap，查不到的寫「請電洽門市」。
  * 座標：7-ELEVEN、全聯、星巴克為官方門市資料；全家與萊爾富依官方地址對照 OpenStreetMap。
    全部再與國土測繪中心電子地圖的門牌核對，偏離門牌的三間（7-ELEVEN 華山、紹興與全聯）已校正。
  * 商品名稱與原價：各品牌官網；全家為 12 月新品新聞稿。
  * 折扣：各品牌公開的即期品方案（i珍食、友善食光、惜福食堂、惜食計畫、珍食計畫）。
模擬的部分
  * 今天哪些商品剛好即期、還剩幾份。各門市的即時庫存沒有公開，所以只能模擬，並每天自動續期。
"""
from datetime import timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

CHECKED_ON = "2026/12/22"

MEAL, BREAD, DESSERT = "便當熟食", "麵包烘焙", "甜點"
LUNCHBOX_IMAGE, RICEBALL_IMAGE, SANDWICH_IMAGE = "images/meal.svg", "images/riceball.svg", "images/sandwich.svg"
BREAD_IMAGE, DESSERT_IMAGE = "images/bread.svg", "images/dessert.svg"

# 以「當日 00:00 起的分鐘數」表示時間，超過 1440 代表隔日凌晨。
MIDNIGHT = 23 * 60 + 59
THREE_AM = 27 * 60

PROGRAMS = {
    "seven": {
        "rate": "0.65", "rounding": ROUND_HALF_UP, "price_source": "7-ELEVEN 官網鮮食專區",
        "rule": "7-ELEVEN「i珍食」：每日 10:00–17:00、20:00–隔日 03:00 貼標即期鮮食 65 折",
    },
    "family": {
        "rate": "0.7", "rounding": ROUND_CEILING, "price_source": "全家 2026 年 12 月新品新聞稿",
        "rule": "全家「友善食光」：效期當日 17:00 起 7 折，折後小數進位",
    },
    "hilife": {
        "rate": "0.7", "rounding": ROUND_HALF_UP, "price_source": "萊爾富官網商品情報",
        "rule": "萊爾富「惜福食堂」：每日 17:00–23:59，效期前 7 小時內的鮮食 7 折",
    },
    "pxmart": {
        "rate": "0.8", "rounding": ROUND_HALF_UP, "price_source": "全聯小時達（店內價）",
        "rule": "全聯「惜食計畫」：當日即期品 8 折或 6 折，18:00 後可在 PX Pay 惜食地圖查詢；此處以 8 折計算",
    },
    "starbucks": {
        "rate": "0.7", "rounding": ROUND_HALF_UP, "price_source": "星巴克官網商品頁",
        "rule": "星巴克「珍食計畫」：每日 19:00 後，當日到期的麵包、蛋糕與點心 7 折",
    },
}

# 商品：(名稱, 分類, 圖片, 官方原價, 官方標示, 效期, 模擬庫存)
REAL_STORES = [
    {
        "email": "bento@example.com", "program": "seven", "store_type": "便利商店",
        "store_name": "7-ELEVEN 鑫杭門市", "address": "臺北市中正區杭州南路一段23號", "phone": "02-2357-9224",
        "business_hours": "24 小時營業", "closes": None, "latitude": 25.042442, "longitude": 121.526566,
        "products": [
            ("加賀屋-日式照燒雞便當", MEAL, LUNCHBOX_IMAGE, 99, "", THREE_AM, 3),
            ("肉鬆玉子新極大飯糰", MEAL, RICEBALL_IMAGE, 49, "311 大卡", THREE_AM, 5),
            ("日式雞蛋沙拉三明治", MEAL, SANDWICH_IMAGE, 49, "", THREE_AM, 2),
            ("吉可頌-比利時巧克力雙色可頌", BREAD, BREAD_IMAGE, 49, "220 大卡", MIDNIGHT, 4),
        ],
    },
    {
        "email": "family-fubang@example.com", "program": "family", "store_type": "便利商店",
        "store_name": "全家 福邦店", "address": "臺北市中正區杭州南路一段19號1樓", "phone": "02-2351-3120",
        "business_hours": "24 小時營業", "closes": None, "latitude": 25.042569, "longitude": 121.526559,
        "products": [
            ("巴東牛肉飯", MEAL, LUNCHBOX_IMAGE, 109, "466 大卡", MIDNIGHT, 2),
            ("沙嗲雞肉鮮蔬三明治", MEAL, SANDWICH_IMAGE, 45, "186 大卡", MIDNIGHT, 4),
            ("榛果巧克力雙色可頌", BREAD, BREAD_IMAGE, 45, "348 大卡", MIDNIGHT, 3),
            ("熔岩巧克力塔", DESSERT, DESSERT_IMAGE, 55, "242 大卡", MIDNIGHT, 1),
        ],
    },
    {
        "email": "hilife-shaoxing@example.com", "program": "hilife", "store_type": "便利商店",
        "store_name": "萊爾富 中正紹興南", "address": "臺北市中正區紹興南街4之12號", "phone": "02-2322-4009",
        "business_hours": "24 小時營業", "closes": None, "latitude": 25.043302, "longitude": 121.524678,
        "products": [
            ("朝純紅豆麻糬麵包", BREAD, BREAD_IMAGE, 39, "103 公克", MIDNIGHT, 5),
            ("厚排骨飯", MEAL, LUNCHBOX_IMAGE, 109, "455 公克", MIDNIGHT, 2),
            ("起司火腿蛋三明治", MEAL, SANDWICH_IMAGE, 39, "85 公克", MIDNIGHT, 3),
            ("夾心三角飯糰-珍選鮪魚", MEAL, RICEBALL_IMAGE, 30, "103 公克", MIDNIGHT, 6),
        ],
    },
    {
        "email": "family-qidong@example.com", "program": "family", "store_type": "便利商店",
        "store_name": "全家 齊東店", "address": "臺北市中正區濟南路二段3-7號1樓", "phone": "02-2394-2076",
        "business_hours": "24 小時營業", "closes": None, "latitude": 25.041551, "longitude": 121.526759,
        "products": [
            ("杏仁巧克力蛋糕杯", DESSERT, DESSERT_IMAGE, 49, "250 大卡", MIDNIGHT, 3),
            ("濃厚辛口咖哩豬肉飯", MEAL, LUNCHBOX_IMAGE, 89, "685 大卡", MIDNIGHT, 2),
            ("黑胡椒巧克力炸雞堡", MEAL, SANDWICH_IMAGE, 65, "339 大卡", MIDNIGHT, 2),
            ("海鹽巧克力麻吉麵包", BREAD, BREAD_IMAGE, 39, "275 大卡", MIDNIGHT, 5),
        ],
    },
    {
        "email": "seven-huashan@example.com", "program": "seven", "store_type": "便利商店",
        "store_name": "7-ELEVEN 華山門市", "address": "臺北市中正區忠孝東路一段138號", "phone": "02-2321-4407",
        "business_hours": "24 小時營業", "closes": None, "latitude": 25.044082, "longitude": 121.525460,
        "products": [
            ("青醬蛤蠣義大利麵", MEAL, LUNCHBOX_IMAGE, 89, "646 大卡", THREE_AM, 2),
            ("櫸木燻雞飯糰", MEAL, RICEBALL_IMAGE, 25, "215 大卡", THREE_AM, 6),
            ("瑞穗鮮乳土司PREMIUM", BREAD, BREAD_IMAGE, 42, "286 大卡", MIDNIGHT, 3),
            ("一顆檸檬糖霜蛋糕", DESSERT, DESSERT_IMAGE, 55, "", MIDNIGHT, 0),
        ],
    },
    {
        "email": "hilife-shandaosi@example.com", "program": "hilife", "store_type": "便利商店",
        "store_name": "萊爾富 中正善導寺站", "address": "臺北市中正區忠孝東路一段35號1樓", "phone": "02-8978-1634",
        "business_hours": "24 小時營業", "closes": None, "latitude": 25.044501, "longitude": 121.525540,
        "products": [
            ("厚豬排飯", MEAL, LUNCHBOX_IMAGE, 99, "430 公克", MIDNIGHT, 3),
            ("蛋沙拉三明治", MEAL, SANDWICH_IMAGE, 49, "90 公克", MIDNIGHT, 2),
            ("夾心三角飯糰-蒜香舞告蝦", MEAL, RICEBALL_IMAGE, 40, "101 公克", MIDNIGHT, 4),
            ("黃金起司蛋糕磚", DESSERT, DESSERT_IMAGE, 42, "70 公克", MIDNIGHT, 3),
        ],
    },
    {
        "email": "bakery@example.com", "program": "pxmart", "store_type": "超市",
        "store_name": "全聯福利中心 中正華山門市", "address": "臺北市中正區忠孝東路一段86號", "phone": "02-2321-3695",
        "business_hours": "每日 08:00–23:00", "closes": 23 * 60, "latitude": 25.044326, "longitude": 121.524428,
        "products": [
            ("義式起司酸種麵包", BREAD, BREAD_IMAGE, 45, "150 公克", MIDNIGHT, 3),
            ("草莓口袋吐司", BREAD, BREAD_IMAGE, 25, "85 公克", MIDNIGHT, 6),
            ("老鷹紅豆麵包", BREAD, BREAD_IMAGE, 25, "100 公克", MIDNIGHT, 5),
            ("濃厚鮮奶布丁", DESSERT, DESSERT_IMAGE, 35, "110 公克", MIDNIGHT, 4),
            ("捏捏蛋沙拉", MEAL, LUNCHBOX_IMAGE, 55, "125 公克", MIDNIGHT, 2),
        ],
    },
    {
        "email": "dessert@example.com", "program": "starbucks", "store_type": "咖啡廳",
        "store_name": "星巴克 紹興門市", "address": "臺北市中正區忠孝東路一段31號1樓", "phone": "02-2395-8127",
        "business_hours": "每日 07:00–21:30", "closes": 21 * 60 + 30, "latitude": 25.044534, "longitude": 121.525236,
        "products": [
            ("經典起司蛋糕", DESSERT, DESSERT_IMAGE, 120, "", MIDNIGHT, 2),
            ("經典可麗露", DESSERT, DESSERT_IMAGE, 60, "", MIDNIGHT, 4),
            ("海鹽奶油捲", BREAD, BREAD_IMAGE, 50, "", MIDNIGHT, 5),
            ("藍莓果粒貝果", BREAD, BREAD_IMAGE, 60, "", MIDNIGHT, 3),
        ],
    },
    {
        "email": "seven-xingzhong@example.com", "program": "seven", "store_type": "便利商店",
        "store_name": "7-ELEVEN 興忠門市", "address": "臺北市中正區紹興北街3號1樓B1", "phone": "02-3393-0882",
        "business_hours": "06:00–23:59", "closes": MIDNIGHT, "latitude": 25.044747, "longitude": 121.525347,
        "products": [
            ("極饗-沙茶豬肉燴飯", MEAL, LUNCHBOX_IMAGE, 89, "684 大卡", THREE_AM, 2),
            ("韓式鮪魚拳頭飯糰(圓)", MEAL, RICEBALL_IMAGE, 39, "", THREE_AM, 4),
            ("藍莓塔", DESSERT, DESSERT_IMAGE, 75, "", MIDNIGHT, 1),
        ],
    },
    {
        "email": "seven-zhongxiaodong@example.com", "program": "seven", "store_type": "便利商店",
        "store_name": "7-ELEVEN 忠孝東門市", "address": "臺北市中正區忠孝東路一段72號76號1樓", "phone": "02-2322-5861",
        "business_hours": "24 小時營業", "closes": None, "latitude": 25.044468, "longitude": 121.523923,
        "products": [
            ("義式蕃茄肉醬義大利麵", MEAL, LUNCHBOX_IMAGE, 79, "", THREE_AM, 3),
            ("肉鬆火腿蛋三明治", MEAL, SANDWICH_IMAGE, 39, "269 大卡", THREE_AM, 3),
            ("鄉村雜糧三起司", BREAD, BREAD_IMAGE, 42, "310 大卡", MIDNIGHT, 2),
        ],
    },
    {
        "email": "seven-zhonghang@example.com", "program": "seven", "store_type": "便利商店",
        "store_name": "7-ELEVEN 中航門市", "address": "臺北市中正區林森南路12號", "phone": "02-2327-8931",
        "business_hours": "06:00–23:59", "closes": MIDNIGHT, "latitude": 25.042552, "longitude": 121.522538,
        "products": [
            ("肉絲黃金蛋炒飯", MEAL, LUNCHBOX_IMAGE, 79, "616 大卡", THREE_AM, 2),
            ("魚卵龍蝦風味沙拉飯糰", MEAL, RICEBALL_IMAGE, 39, "", THREE_AM, 5),
            ("晨光厚奶酥土司", BREAD, BREAD_IMAGE, 59, "722 大卡", MIDNIGHT, 2),
        ],
    },
    {
        "email": "seven-qiancheng@example.com", "program": "seven", "store_type": "便利商店",
        "store_name": "7-ELEVEN 千成門市", "address": "臺北市中正區林森南路4號之3", "phone": "02-2357-7481",
        "business_hours": "24 小時營業", "closes": None, "latitude": 25.043751, "longitude": 121.522903,
        "products": [
            ("極饗-椒鹽重量級雞排便當", MEAL, LUNCHBOX_IMAGE, 129, "862 大卡", THREE_AM, 1),
            ("新極上飯糰-炭烤銀鮭", MEAL, RICEBALL_IMAGE, 55, "190 大卡", THREE_AM, 3),
            ("德國鹼水乳酪麵包", BREAD, BREAD_IMAGE, 49, "336 大卡", MIDNIGHT, 3),
            ("日本卡士達鮮奶油爆餡泡芙", DESSERT, DESSERT_IMAGE, 69, "", MIDNIGHT, 0),
        ],
    },
    {
        "email": "family-qingdaodong@example.com", "program": "family", "store_type": "便利商店",
        "store_name": "全家 青島東路店", "address": "臺北市中正區青島東路7之4號1樓", "phone": "02-2391-4038",
        "business_hours": "請電洽門市", "closes": None, "latitude": 25.043851, "longitude": 121.522512,
        "products": [
            ("果香甘口咖哩雞肉飯", MEAL, LUNCHBOX_IMAGE, 89, "638 大卡", MIDNIGHT, 3),
            ("無蘿蔔起司馬鈴薯咖哩飯", MEAL, LUNCHBOX_IMAGE, 89, "553 大卡", MIDNIGHT, 2),
            ("黑森林被窩捲", DESSERT, DESSERT_IMAGE, 55, "179 大卡", MIDNIGHT, 3),
        ],
    },
    {
        # 保留一間待審核店家，供管理員示範審核流程；通過後就會出現在首頁地圖。
        "email": "pending@example.com", "program": "seven", "store_type": "便利商店", "approved": False,
        "store_name": "7-ELEVEN 紹興門市", "address": "臺北市中正區紹興北街37號1樓", "phone": "02-2322-4595",
        "business_hours": "24 小時營業", "closes": None, "latitude": 25.045434, "longitude": 121.525527,
        "products": [],
    },
]


def discount_price(program, original):
    """Apply the published near-expiry rate of a chain to its published regular price."""
    rule = PROGRAMS[program]
    return (Decimal(original) * Decimal(rule["rate"])).quantize(Decimal("1"), rounding=rule["rounding"])


def describe(program, original, label):
    rule = PROGRAMS[program]
    facts = f"官方標示 {label}，" if label else ""
    return (f"{facts}原價 NT${original}（{rule['price_source']}，{CHECKED_ON} 查證）。{rule['rule']}。"
            "是否有即期品與剩餘份數為模擬資料，請以門市現場為準。")


def batch_times(closes, expires, now):
    """Sale end and expiry of the batch on sale at the given time (or the next one)."""
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for day in (-1, 0, 1):
        start = midnight + timedelta(days=day)
        expiration = start + timedelta(minutes=expires)
        sale_end = min(expiration, start + timedelta(minutes=closes)) if closes else expiration
        if sale_end > now:
            return sale_end, expiration
    raise ValueError("batch does not end within two days")
