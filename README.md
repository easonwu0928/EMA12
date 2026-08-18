# 價格碰到 EMA12 通知小程式

監控幣安（Binance）上的價格，當價格碰到/穿越 EMA12 時，透過 Telegram Bot 發送通知。
透過 GitHub Actions 排程，每 15 分鐘自動檢查一次，完全免費、不需要自己開伺服器。

## 檔案說明

- `check_ema.py`：主程式，抓K線、算EMA12、判斷是否碰到、發送Telegram通知
- `requirements.txt`：Python相依套件
- `.github/workflows/check_ema.yml`：GitHub Actions排程設定（每15分鐘跑一次）

## 設定步驟

### 1. 建立 Telegram Bot
1. 在 Telegram 搜尋 `@BotFather`，點擊開始對話
2. 傳送 `/newbot`，依照指示取名字，完成後會拿到一組 **Bot Token**（長得像 `123456:ABC-DEF...`）
3. 用你的帳號跟這個新機器人隨便傳一句話（例如 "hi"），讓它能抓到你的對話

### 2. 取得你的 Chat ID
瀏覽器打開這個網址（把 `<TOKEN>` 換成你的 Bot Token）：
```
https://api.telegram.org/bot<TOKEN>/getUpdates
```
在回傳的JSON裡找 `"chat":{"id": 數字, ...}`，那個數字就是你的 **Chat ID**。

### 3. 建立 GitHub Repository
1. 到 GitHub 建一個新的 repository（public 或 private 都可以）
2. 把這個資料夾裡的所有檔案上傳上去（保留資料夾結構，`.github/workflows/check_ema.yml` 路徑要對）

### 4. 設定 GitHub Secrets
到 repo 的 `Settings` → `Secrets and variables` → `Actions` → `New repository secret`，新增兩組：
- `TELEGRAM_BOT_TOKEN`：你的 Bot Token
- `TELEGRAM_CHAT_ID`：你的 Chat ID

### 5. 完成！
- GitHub Actions 會自動每15分鐘執行一次
- 也可以到 repo 的 `Actions` 分頁，手動點 `Run workflow` 立即測試

## 自訂設定

打開 `.github/workflows/check_ema.yml`，可以調整：
- `SYMBOL`：想監控的交易對，例如 `ETHUSDT`、`SOLUSDT`
- `INTERVAL`：K棒週期，例如 `5m`、`1h`、`4h`、`1d`

## 判斷邏輯說明

「碰到 EMA12」的判定條件（符合其一即觸發）：
1. 收盤價穿越 EMA12（前一根在上這根在下，或反過來）
2. 這根K棒的最高/最低價區間本身就涵蓋了 EMA12（代表盤中曾經碰到）

如果覺得太敏感或太不敏感，可以修改 `check_ema.py` 裡的 `check_touch()` 函式邏輯。
