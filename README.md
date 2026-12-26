# 惜食 GO / SaveFood GO

多店家即期食品資訊平台 MVP。消費者無須登入即可查詢商品；店家註冊後須經管理員審核。**庫存由店家手動更新，並非即時 POS 庫存，實際供應以現場為準。**

## SQLite 本機示範版：立即啟動

本機示範資料庫位於 `instance/demo.sqlite3`，不會提交至 Git；啟動不需要 MySQL 或 `.env`。若資料庫尚不存在，請先依「在另一個空白環境首次建立 SQLite 示範資料」操作。在 VS Code 開啟專案根目錄，於 PowerShell 執行：

```powershell
.\.venv\Scripts\python.exe demo.py
```

瀏覽 <http://127.0.0.1:5087/>。請保持終端機開啟；按 `Ctrl+C` 停止。若該埠已被示範網站使用，直接開啟網址即可，不需再啟動一份。網站僅供本機操作，重啟後先前登入狀態會失效，資料庫及商品圖片不會因此清除。

**本機示範帳號**由建立資料時自行設定密碼；示範店家 Email 見下方「建立帳號與示範資料」，管理員 Email 則在建立時輸入。帳號與狀態會隨本機資料的後續操作而變動。示範資料僅供本機測試，請勿使用真實個資，亦不可對外開放此示範伺服器。

### 示範操作流程

1. **消費者**：不需登入，在首頁搜尋「可頌」，或至「探索商品」選擇分類、地區、店家類型及排序（最新上架／優惠優先／離北商最近）。首頁的「北商周邊惜食地圖」以國立臺北商業大學為起點，由近到遠列出已審核的店家；點選店家會在地圖上標出位置，可查看店家或開啟步行導航。「附近店家」同樣由近到遠排列，也可依地址文字搜尋，卡片顯示地址中可辨識的縣市、區域、距北商的距離及在售商品數（未下架、未截止、未過期且有庫存），點選可查看完整資訊及在售商品。列表每頁最多顯示 8 筆，可使用上一頁／下一頁。
2. **管理員審核**：以管理員帳號登入，切換至「店家審核」，找到「7-ELEVEN 紹興門市」並點選「通過」或「拒絕」。通過後該店才能上架商品；操作會真的改變示範資料。「管理總覽」與「商品管理」分別查看統計及管理平台商品。
3. **店家新增商品**：登出並以已通過的店家帳號登入，切換至「新增商品」，填寫資料、上傳 JPEG／PNG／WebP（最大 5 MB），設定未來的最後販售時間及有效期限，再儲存。
4. **店家修改庫存**：在商品管理點「編輯」，修改價格或數量並儲存；也可點「一鍵售完」。消費者重新整理商品頁後可看到更新。
5. **店家設定與權限**：店家可從上方導覽列進入「店家設定」，修改自己的名稱、聯絡資料、地址及營業時間，地圖會依輸入的完整地址自動標示位置，也可點選或拖曳標記微調（標示後才會出現在首頁地圖）；審核通過後也可使用「查看商店」檢視自己的公開頁面。店家只能編輯自己的商品；管理員可查看所有店家與商品並下架商品。

店家自己新增的商品超過最後販售時間後會自動從公開頁面消失，可登入店家後台編輯為新的未來時間。內建的示範商品則每天自動換成下一批（期限往後延、份數補回），網站不會因為放著沒管而變成空的。店家與商品取自公開資料，庫存為模擬、插圖為示意，不代表實際供應，詳見「示範資料的來源與限制」。

### 在另一個空白環境首次建立 SQLite 示範資料

只有當 `instance/demo.sqlite3` **不存在**，且確定要建立新示範資料時，才執行以下命令；不會自動搬移任何現有資料。先依下方安裝段落建立虛擬環境並安裝套件，然後：

```powershell
.\.venv\Scripts\python.exe -m flask --app demo:create_demo_app init-db
.\.venv\Scripts\python.exe -m flask --app demo:create_demo_app seed-demo
.\.venv\Scripts\python.exe -m flask --app demo:create_demo_app create-admin
.\.venv\Scripts\python.exe demo.py
```

依命令提示自行設定店家及管理員密碼。這些命令只針對 SQLite 示範資料庫；既有 Email 不會被覆蓋。請勿在已有資料庫上重新初始化或覆寫資料檔。資料庫與上傳圖片均需自行備份。

### 功能總覽

畫面維持原版風格，除了首頁地圖與店家設定的位置標示，以下都是後端與網址參數的功能優化：

- **首頁地圖**：起點固定為國立臺北商業大學；底圖是內政部國土測繪中心的臺灣通用電子地圖（免申請、免金鑰），地圖元件 Leaflet 1.9.4 由 unpkg 載入並以 SRI 雜湊驗證。需要網路；載入失敗時會顯示提示，店家清單仍可使用。起點與距離計算集中在 `geo.py`。
- **地址自動定位**：註冊時，以及店家設定頁輸入完地址後（`POST /store/locate`），會查詢 OpenStreetMap Nominatim（免金鑰，地址會傳到該服務），只採用縣市、行政區、路名與門牌都相符的結果；查不到時請手動點選地圖。公開服務限每秒一次，程式已限速並快取（各行程分開計算）；公開上線時請以環境變數 `GEOCODER_USER_AGENT` 填入可辨識的網站名稱。
- **商品列表網址參數**：`/products` 支援 `q`（商品或店家名稱，`7-11`、`小七` 也找得到 7-ELEVEN）、`category`、`area`（「台」「臺」通用）、`type`、`max_price`（最高價格）、`instock=1`（只看有庫存）、`sort=deal|near|price|ending`（優惠優先／離北商最近／價格由低到高／即將截止）。
- **店家後台**：`/store/products?status=selling|soldout|expired|inactive&q=` 篩選與搜尋；`POST /store/products/<id>/stock-add|stock-sub|delete`（庫存加減、刪除）；`/store/products/<id>/duplicate` 複製商品並沿用照片；新增商品預設帶入合理的販售與有效期限；被拒絕的店家修改資料並儲存後自動重新送審。
- **管理員後台**：`/admin/stores?status=&q=`、`/admin/products?status=&q=` 篩選與搜尋；`POST /admin/products/<id>/restore` 解除下架；拒絕店家時可附 `reason`（選填，寫入資料庫）。
- **帳號安全**：同一來源對同一 Email 連續 5 次登入失敗鎖定 10 分鐘（記憶體計數，重啟即清空；多行程部署需改用共用儲存）；已登入者不再看到登入／註冊頁；`/account/password` 可修改密碼。
- **圖片**：上傳時同步產生 480 像素寬的 WebP 縮圖給列表使用；換圖或刪除商品時自動清掉不再使用的舊圖；`flask prune-uploads` 可手動清理。
- **維運**：安全回應標頭、`/healthz` 健康檢查、各種錯誤狀態的對應頁面、`flask upgrade-db` 補欄位、`flask bootstrap` 雲端首次啟動；`DEMO_MODE=true` 時會自動建立管理員 `admin@example.com`，並為 bakery、bento、dessert、pending 四個示範店家設定固定密碼（程式只存密碼雜湊；自行部署請用 `create-admin` 或 `ADMIN_EMAIL`／`ADMIN_PASSWORD` 另建管理員，並更換 `commands.py` 的雜湊）。

### 用 Tailscale 上線、上傳圖片與資料庫升級

- 上線步驟（含只給自己的裝置看、與公開 Funnel 兩種方案）見 [docs/tailscale.md](docs/tailscale.md)；`serve.py` 用 waitress 只聽 `127.0.0.1`。
- 商品圖片會同時產生 480 像素寬的 WebP 縮圖供列表使用；換圖或刪除商品時，不再被任何商品使用的舊圖會自動刪除。可手動清理：`flask --app demo:create_demo_app prune-uploads`。
- 升級既有資料庫（補上後來新增的欄位，可重複執行）：`flask --app demo:create_demo_app upgrade-db`（MySQL 用 `app:create_app`）。**更新程式後請先執行一次再啟動網站。**
- 舊資料庫裡若還是虛擬店家（暖心麵包坊、好食便當、甜甜時光、待審核示範店），執行 `flask --app demo:create_demo_app use-real-stores` 換成真實門市：帳號與密碼不變，自己改過名稱的店家與自己新增的商品會保留。執行前請先備份資料庫檔案。

## 專案結構

```text
savefood-go/
├── app.py                 Flask application factory
├── demo.py                本機 SQLite 示範版啟動入口
├── config.py              環境變數設定
├── models.py              SQLAlchemy 模型與約束
├── forms.py               CSRF、欄位與商業規則驗證
├── commands.py            初始化、升級、管理員與示範資料命令
├── geo.py                 地圖起點（北商）、直線距離與 Google 地圖連結
├── real_data.py           示範用的真實門市、商品、售價與各品牌即期折扣
├── routes/                公開頁面、登入、店家、管理員路由
├── templates/             繁體中文頁面
├── static/css/            響應式樣式
├── geocode.py             店家地址自動定位（OpenStreetMap Nominatim）
├── static/js/map.js       首頁地圖與店家位置標示
├── static/images/         示意插圖（非商品照片）
├── static/uploads/        店家上傳圖片（不納入版本控制）
├── tests/                 核心流程測試
├── requirements.txt
└── .env.example
```

## 完整環境需求與安裝（Windows PowerShell）

- Python 3.12 或 3.13。
- SQLite 示範版不需要 MySQL。若要使用下方 MySQL 設定，則需 MySQL 8.0.16 以上（須支援並啟用 `CHECK` 約束）、已啟動的服務與建立資料庫的權限。
- 以下命令均在專案根目錄執行。不要將 `.env` 或真實密碼提交至版本控制。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

將最後一行產生的隨機字串填入 `.env` 的 `SECRET_KEY`。如果 PowerShell 不允許啟動腳本，可直接用 `.\.venv\Scripts\python.exe` 執行 Python，並以 `.\.venv\Scripts\python.exe -m flask` 代替下方的 `flask`。

## MySQL 設定

以具管理權限的 MySQL 帳號登入，建立專用資料庫與帳號；將下列佔位文字替換為自行產生的密碼。這些是 MySQL 提示字元中的 SQL，不是 PowerShell 命令：

```sql
CREATE DATABASE savefood CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'savefood'@'localhost' IDENTIFIED BY '請自行設定強密碼';
GRANT ALL PRIVILEGES ON savefood.* TO 'savefood'@'localhost';
```

依 MySQL 部署方式設定 host 和權限；上例假設本機 MySQL。編輯 `.env`：

```dotenv
SECRET_KEY=貼上自己的長隨機字串
DATABASE_URL=mysql+pymysql://savefood:網址編碼後的密碼@127.0.0.1:3306/savefood?charset=utf8mb4
SESSION_COOKIE_SECURE=false
```

密碼等連線資訊若含 `@`、`:`、`/`、`%` 等特殊字元，須先做 URL percent-encoding。帳號也需要時同樣處理。正式 HTTPS 部署請設 `SESSION_COOKIE_SECURE=true`。

```powershell
flask --app app:create_app init-db
```

此命令會連接設定的 MySQL、建立尚不存在的資料表並加入基本分類；若連線、權限或資料表建立失敗，會顯示錯誤。`create_all` 不會升級既有資料表；更新程式後請執行 `upgrade-db` 補上新欄位。

## 建立帳號與示範資料

```powershell
flask --app app:create_app create-admin
flask --app app:create_app seed-demo
```

依提示輸入管理員 Email 與密碼（至少 10 字元），以及自行設定的示範店家密碼。密碼不會以明文寫入程式。示範帳號：

| 店家 | Email | 初始狀態 |
|---|---|---|
| 7-ELEVEN 鑫杭門市 | `bento@example.com` | 通過 |
| 全聯福利中心 中正華山門市 | `bakery@example.com` | 通過 |
| 星巴克 紹興門市 | `dessert@example.com` | 通過 |
| 7-ELEVEN 紹興門市 | `pending@example.com` | 待審核 |

其餘 10 間門市的帳號見 `real_data.py`。所有示範店家使用 `seed-demo` 時輸入的密碼；管理員使用自己建立的帳號密碼。重複執行會略過已存在帳號，不會覆蓋密碼或重設商品。

### 示範資料的來源與限制

| 項目 | 來源（2026/12/22 查證） |
|---|---|
| 店名、地址、電話 | 7-ELEVEN、全家、萊爾富、全聯、星巴克的官方門市查詢 |
| 營業時間 | 7-ELEVEN、全聯、星巴克為官方資料；全家、萊爾富取自 OpenStreetMap，查不到的寫「請電洽門市」 |
| 位置 | 官方門市座標或 OpenStreetMap，再與國土測繪中心電子地圖的門牌核對 |
| 商品名稱與原價 | 各品牌官網；全家為 2026 年 12 月新品新聞稿 |
| 優惠價 | 依各品牌公開的即期折扣計算：i珍食 65 折、友善食光 7 折、惜福食堂 7 折、全聯惜食 8 折、星巴克珍食計畫 7 折 |

- **模擬的部分**：各門市的即期品與即時庫存沒有公開資料，所以「今天哪些商品即期、還剩幾份」是模擬的，請勿據此前往購買。
- 商品圖為示意插圖，沒有使用品牌的商品照片或商標；本專案與上述品牌沒有任何合作關係。
- 門市與售價會變動，資料以查證當天為準；要更新時修改 `real_data.py`。店家在後台改過的份數，會成為那項商品之後每天的模擬份數。

示範店家 Email 僅供本地展示；不要在正式服務載入示範資料。管理員帳號沒有網頁註冊入口，角色與店家帳號分離。

## 啟動

```powershell
flask --app app:create_app run
```

瀏覽 `http://127.0.0.1:5000`。Flask 內建伺服器僅供開發測試。上線前需使用正式 WSGI 伺服器、HTTPS、保護 MySQL、妥善備份資料庫及上傳圖片，並依部署環境設定登入防暴力嘗試、監控與資源限制。

## 資料設計與規則

- `users`：主鍵 `id`、唯一 `email`、密碼雜湊、角色（`store` / `admin`）、建立時間。消費者匿名瀏覽，不建立帳號。
- `stores`：主鍵 `id`，`user_id` 為唯一外鍵，與店家使用者一對一；包含名稱、聯絡人、電話、類型、地址、營業時間、經緯度（選填，標示後才會出現在地圖）及審核狀態（`pending` / `approved` / `rejected`）。
- `categories`：主鍵 `id`，分類名稱唯一。
- `products`：主鍵 `id`，`store_id` 和 `category_id` 分別參照店家及分類；價格使用 `DECIMAL(10,2)`；數量、描述、圖片、時間與狀態均為必要欄位。資料庫 `CHECK` 要求數量非負、原價大於零、優惠價介於零與原價之間、最後販售時間不晚於有效期限。表單另驗證上架時最後販售時間必須晚於現在、價格最多兩位小數。`daily_stock` 只有內建的示範商品才有值，代表每天自動補回的份數；店家自己新增的商品為空值，截止後不會續期。
- 商品 `status` 為 `active`、店家下架 `inactive` 或管理員下架 `removed`；售完由 `stock = 0` 推導，不額外儲存以避免狀態與庫存矛盾。管理員下架後店家無法自行恢復。
- 公開頁面只顯示已審核店家、狀態為 `active`、尚未超過最後販售時間與有效期限的商品；售完商品仍顯示售完。修改庫存時更新 `stock_updated_at`。
- 資料庫日期時間均以**臺灣時間 Asia/Taipei** 的無時區時間儲存和顯示；執行主機需要可用的時區資料（Windows 由 `tzdata` 套件提供）。
- 圖片只接受 JPEG、PNG、WebP，請求最大 5 MB；驗證圖片內容與尺寸後重新編碼為 PNG，以隨機檔名儲存，避免執行上傳內容。
- 「附近」以國立臺北商業大學為固定起點，依**直線距離**由近到遠排列，沒有標示位置的店家排在最後；不會取得使用者的定位。要換起點時修改 `geo.py` 的 `ORIGIN`。

## 測試

```powershell
python -m pytest -q
```

測試使用獨立的 SQLite 記憶體資料庫，不會連接或修改 `.env` 中的 MySQL。涵蓋註冊／登入、審核、角色與店家隔離、搜尋、商品上架、庫存與售完、過期、管理員下架、CSRF、欄位及圖片驗證、示範帳號、首頁地圖資料與距離排序、店家位置標示、每日續期及資料庫升級；測試不需要網路，地圖畫面本身需在瀏覽器確認。SQLite 測試通過不代表 MySQL 連線、MySQL 特有約束或正式部署已驗證；需在自己的 MySQL 環境執行初始化並手動驗收。

## 第一階段範圍與限制

不含付款、購物車、預留、取貨編號、配送、聊天、AI 推薦或 POS 整合。亦尚未提供忘記密碼（信件重設）、信箱驗證、跨行程登入限流、完整的資料庫 migration 及使用者即時定位；正式上線前應評估這些營運與安全需求。
