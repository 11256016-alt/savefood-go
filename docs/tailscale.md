# 用 Tailscale 把惜食 GO 推上線

網站只聽 `127.0.0.1`，由 Tailscale 在前面代為對外。**不要**把程式改成聽 `0.0.0.0`。

> 注意：這台電腦的 `443` 埠已經有一個 Tailscale 服務（反向代理到 `127.0.0.1:5050`，而且是 Funnel 公開狀態）。
> 下面全部改用 **8443** 埠，不會動到既有的設定。請不要執行 `tailscale serve reset`，那會把既有的一併清掉。

## 0. 前置檢查（只需做一次）

1. Tailscale 已登入：`tailscale status` 看得到自己的機器。
2. 後台已開啟 HTTPS 憑證：<https://login.tailscale.com/admin/dns> 勾選「Enable HTTPS」。
3. 專案環境已裝好：

```powershell
cd C:\Users\user\Desktop\safefood_go
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

4. 既有的資料庫若是第一版建立的，先補欄位（可重複執行，不會破壞資料）：

```powershell
.\.venv\Scripts\python.exe -m flask --app demo:create_demo_app upgrade-db
```

5. 首頁地圖需要連得到 `unpkg.com`（地圖元件）與 `wmts.nlsc.gov.tw`（國土測繪中心底圖）；看網站的裝置要能上網。

## 1. 啟動網站（保持這個視窗開著）

```powershell
.\.venv\Scripts\python.exe serve.py
```

看到「惜食 GO 已啟動」即可。這一步只在本機 `127.0.0.1:5087` 提供服務。

## 2. 方案 A：只給自己的 Tailscale 裝置看（建議）

手機、筆電等登入同一個 Tailscale 帳號的裝置才連得到，外人看不到。另開一個 PowerShell：

```powershell
tailscale serve --bg --https=8443 5087
tailscale serve status
```

網址是 `https://getmoneystockhappy.tail098b1f.ts.net:8443/`（用 `tailscale serve status` 確認）。

停止分享（只關 8443，不影響 443）：

```powershell
tailscale serve --https=8443 off
```

## 3. 方案 B：公開給任何人（Funnel）

只有確定要讓網路上所有人看到時才用。Funnel 只允許 443、8443、10000 埠，所以 8443 可以用：

```powershell
tailscale funnel --bg --https=8443 5087
```

公開前請務必先處理：

- **不要用示範資料公開。** 示範版有 `bakery@example.com` 之類帳號，密碼是你自己設的，但資料是假的，也有 `DEMO_MODE` 橫幅。
- 改用正式設定：複製 `.env.example` 成 `.env`，填入長隨機的 `SECRET_KEY` 與 `DATABASE_URL`，並設 `SESSION_COOKIE_SECURE=true`、`TRUST_PROXY=true`。有 `DATABASE_URL` 時 `serve.py` 會自動改用正式設定。
- 第一次使用正式資料庫要初始化並建立管理員：

```powershell
.\.venv\Scripts\python.exe -m flask --app app:create_app init-db
.\.venv\Scripts\python.exe -m flask --app app:create_app create-admin
```

- 登入限流存在記憶體，重啟會歸零；網站沒有信箱驗證與忘記密碼，公開後請自行評估。

停止公開：

```powershell
tailscale funnel --https=8443 off
```

## 4. 讓它開機自動跑（選用）

用工作排程器開一個「登入時」啟動的工作，動作設為：

- 程式：`C:\Users\user\Desktop\safefood_go\.venv\Scripts\python.exe`
- 引數：`serve.py`
- 起始位置：`C:\Users\user\Desktop\safefood_go`

`tailscale serve --bg` 的設定會被 Tailscale 記住，重開機後不用重打。

## 5. 常見問題

| 狀況 | 處理 |
|---|---|
| 網址打不開 | 確認 `serve.py` 視窗還開著，且 `tailscale serve status` 有 8443 這一行 |
| 瀏覽器說憑證不安全 | 後台 DNS 頁面沒開 HTTPS，回到步驟 0 |
| 登入後馬上被登出 | 正式設定設了 `SESSION_COOKIE_SECURE=true` 卻用 `http://` 開網站，請改用 `https://` |
| 出現「安全驗證已過期」 | 頁面開太久（超過 1 小時），重新整理再送出 |
| 重啟後示範版登入全失效 | 示範版每次啟動都會產生新的 `SECRET_KEY`，屬正常；正式設定固定 `SECRET_KEY` 即可保留登入 |
| 想看誰在用 | `tailscale status` 看連線裝置；Funnel 的來源不會出現在這裡 |
