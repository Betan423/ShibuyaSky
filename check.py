"""查 SHIBUYA SKY 指定時段有沒有票，有票就傳 Discord 通知。不會自動下單。"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

from playwright.sync_api import sync_playwright

# ===== 可以自己改的設定 =====
DATE = "2027-01-14"
TARGETS = ["16:20", "16:40"]
# ============================

URL = (
    "https://shibuyasky-ticket.triplabo.jp/en/product/"
    f"prod_agqchhbawn64ljait24jy4xvm4?date={DATE}&planId=SHIBUYASKY-S801L-2"
)
SETTLE_MS = 4000  # 剛載入時會短暫顯示別天的資料，等穩定再讀

READ_SLOTS = """() => Object.fromEntries(
  [...document.querySelectorAll('button')]
    .map(b => [b.textContent.trim(), !b.disabled])
    .filter(([t]) => /^\\d\\d:\\d\\d\\s*[〜～~∼-]/.test(t))
    .map(([t, open]) => [t.slice(0, 5), open])
)"""


def read_slots():
    """回傳 {'16:20': True/False, ...}，True 代表可以選。"""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(timezone_id="Asia/Tokyo")
            response = page.goto(URL, wait_until="domcontentloaded", timeout=45000)
            if response and response.status >= 400:
                raise RuntimeError(f"網站回應 HTTP {response.status}，可能擋掉了這台主機")
            page.wait_for_selector(
                f'[title="{DATE}"][class*="_selected"]', timeout=30000
            )
            page.get_by_role("button", name=TARGETS[0]).first.wait_for(timeout=30000)
            page.wait_for_timeout(SETTLE_MS)
            slots = page.evaluate(READ_SLOTS)
        finally:
            browser.close()
    missing = [t for t in TARGETS if t not in slots]
    if missing:
        raise RuntimeError(f"頁面上找不到時段：{missing}")
    return slots


def notify(text, ping=False):
    body = {
        "content": ("@everyone " if ping else "") + text,
        "allowed_mentions": {"parse": ["everyone"] if ping else []},
    }
    request = urllib.request.Request(
        os.environ["DISCORD_WEBHOOK"].strip(),
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "shibuya-sky-notify/1.0",
        },
    )
    urllib.request.urlopen(request, timeout=20).close()


def main():
    manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
    if not os.environ.get("DISCORD_WEBHOOK"):
        sys.exit("還沒設定 DISCORD_WEBHOOK 這個 Secret")

    today = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")
    if today > DATE:
        print("參觀日已過，請到 Actions 頁停用這個 workflow")
        return

    try:
        slots = read_slots()
    except Exception as error:
        if manual:
            notify(f"⚠️ 通知正常，但查票失敗：{str(error)[:300]}")
        raise

    available = [t for t, is_open in slots.items() if is_open]
    print("可選時段：", "、".join(available) or "無")

    hits = [t for t in TARGETS if slots[t]]
    if hits:
        notify(f"🎫 {DATE} {'、'.join(hits)} 有票了！（不保證夠 3 張）\n{URL}", ping=True)
    elif manual:
        notify(
            f"✅ 測試成功。{DATE} 的 {'、'.join(TARGETS)} 目前沒票。\n"
            f"可選時段：{'、'.join(available) or '無'}"
        )


if __name__ == "__main__":
    main()
