"""
價格碰到 EMA12 通知小程式
--------------------------------
邏輯：
1. 從幣安(Binance)公開 API 抓取最近的K棒收盤價
2. 計算 EMA12
3. 判斷「是否碰到」：
   - 穿越：前一根收盤價在EMA之上，這一根收盤價在EMA之下（或反過來）
   - 或者：這一根的最高/最低價區間有包含EMA12（代表盤中曾經碰到）
4. 如果符合，透過 Telegram Bot 發送通知

可透過環境變數調整（在 GitHub Actions 的 workflow 檔或 Secrets 設定）：
- SYMBOLS：要監測的交易對，用逗號分隔，預設 BTCUSDT,ETHUSDT,HYPEUSDT
- INTERVAL：K棒週期，預設 1d（日線，可改 1m/5m/15m/1h/4h/1d...）
- TELEGRAM_BOT_TOKEN：Telegram Bot 的 token
- TELEGRAM_CHAT_ID：要接收通知的 chat id
"""

import os
import sys
import requests

# ---------- 可調參數 ----------
# 用逗號分隔多個交易對，例如 "BTCUSDT,ETHUSDT,HYPEUSDT"
SYMBOLS = [s.strip() for s in os.environ.get("SYMBOLS", "BTCUSDT,ETHUSDT,HYPEUSDT").split(",") if s.strip()]
INTERVAL = os.environ.get("INTERVAL", "1d")
EMA_PERIOD = 12
KLINE_LIMIT = 50  # 抓多一點K棒讓EMA計算穩定

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# 現貨(Spot)公開資料入口，用 data-api.binance.vision 避開地區IP限制(451錯誤)
BINANCE_SPOT_KLINES_URL = "https://data-api.binance.vision/api/v3/klines"
# 合約(USDT本位永續 Futures)公開資料入口
# 有些幣種(例如HYPEUSDT)在幣安主站只有合約市場、沒有現貨市場，所以需要這條備用路線
BINANCE_FUTURES_KLINES_URL = "https://fapi.binance.com/fapi/v1/klines"


def _parse_klines(data):
    """把幣安回傳的原始K棒陣列轉成好用的dict格式"""
    klines = []
    for row in data:
        klines.append({
            "open_time": row[0],
            "open": float(row[1]),
            "high": float(row[2]),
            "low": float(row[3]),
            "close": float(row[4]),
        })
    return klines


def fetch_klines(symbol: str, interval: str, limit: int):
    """
    抓K棒資料。先試現貨市場，若該交易對在現貨market不存在（例如只掛在合約），
    自動改抓合約(USDT本位永續)市場的資料。
    """
    params = {"symbol": symbol, "interval": interval, "limit": limit}

    resp = requests.get(BINANCE_SPOT_KLINES_URL, params=params, timeout=10)
    if resp.status_code == 200:
        return _parse_klines(resp.json())

    # 現貨抓不到（常見於400 Bad Request / -1121 invalid symbol），改試合約市場
    resp2 = requests.get(BINANCE_FUTURES_KLINES_URL, params=params, timeout=10)
    if resp2.status_code == 200:
        return _parse_klines(resp2.json())

    # 兩邊都失敗，把現貨的錯誤內容丟出來，方便除錯
    resp.raise_for_status()


def calc_ema(values, period):
    """計算EMA序列，回傳跟values等長的list（前面不足period的部分用None）"""
    ema = [None] * len(values)
    multiplier = 2 / (period + 1)
    # 用前 period 筆的簡單平均當作第一個EMA值的起點
    if len(values) < period:
        return ema
    sma = sum(values[:period]) / period
    ema[period - 1] = sma
    for i in range(period, len(values)):
        ema[i] = (values[i] - ema[i - 1]) * multiplier + ema[i - 1]
    return ema


def check_touch(klines, ema):
    """
    判斷最新一根K棒是否碰到EMA12。
    回傳 (是否碰到, 說明文字, 目前價格, 目前EMA值)
    """
    last = klines[-1]
    prev = klines[-2]
    last_ema = ema[-1]
    prev_ema = ema[-2]

    if last_ema is None or prev_ema is None:
        return False, "資料不足，無法計算EMA", None, None

    touched = False
    reason = ""

    # 條件1：收盤價穿越EMA（由上穿下 或 由下穿上）
    crossed_down = prev["close"] > prev_ema and last["close"] < last_ema
    crossed_up = prev["close"] < prev_ema and last["close"] > last_ema
    if crossed_down or crossed_up:
        touched = True
        reason = "價格穿越EMA12（" + ("由上往下" if crossed_down else "由下往上") + "）"

    # 條件2：這根K棒盤中的高低價區間本身就包含EMA12（代表曾經碰到但沒收在對面）
    if not touched and last["low"] <= last_ema <= last["high"]:
        touched = True
        reason = "K棒最高/最低價區間內碰到EMA12"

    return touched, reason, last["close"], last_ema


def send_telegram_message(text: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("未設定 TELEGRAM_BOT_TOKEN 或 TELEGRAM_CHAT_ID，略過發送，僅印出訊息：")
        print(text)
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": text}
    resp = requests.post(url, data=payload, timeout=10)
    if resp.status_code != 200:
        print(f"Telegram 發送失敗: {resp.status_code} {resp.text}", file=sys.stderr)
    else:
        print("Telegram 通知已發送")


def check_one_symbol(symbol: str):
    """檢查單一交易對，回傳是否成功處理（抓資料失敗會回傳False但不中斷其他交易對）"""
    try:
        klines = fetch_klines(symbol, INTERVAL, KLINE_LIMIT)
        closes = [k["close"] for k in klines]
        ema = calc_ema(closes, EMA_PERIOD)

        touched, reason, price, ema_value = check_touch(klines, ema)

        print(f"[{symbol} {INTERVAL}] 目前價格={price} EMA12={ema_value}")

        if touched:
            msg = (
                f"🔔 {symbol} ({INTERVAL}) 價格碰到 EMA12！\n"
                f"原因：{reason}\n"
                f"目前價格：{price}\n"
                f"EMA12：{round(ema_value, 4)}"
            )
            send_telegram_message(msg)
        else:
            print(f"[{symbol}] 尚未碰到EMA12，不發送通知")
        return True
    except Exception as e:
        print(f"[{symbol}] 檢查失敗：{e}", file=sys.stderr)
        return False


def main():
    print(f"本次監測交易對：{', '.join(SYMBOLS)}（週期：{INTERVAL}）")
    for symbol in SYMBOLS:
        check_one_symbol(symbol)


if __name__ == "__main__":
    main()
