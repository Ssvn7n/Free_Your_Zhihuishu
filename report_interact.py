"""只读：打开学习报告页，切到「我的互动」标签，输出互动得分与提问/回答统计。"""
import os
import re
import time

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

URL = ("https://stuonline.zhihuishu.com/stuonline/stuLearnReportNew/index"
       "?recruitId=465795&courseId=1000010112")


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="msedge", headless=True,
                               args=["--disable-blink-features=AutomationControlled",
                                     "--no-proxy-server", "--mute-audio"])
        ctx = b.new_context(storage_state="state/storage_state.json",
                            viewport={"width": 1440, "height": 1000},
                            locale="zh-CN", timezone_id="Asia/Shanghai")
        page = ctx.new_page()
        for attempt in range(3):
            try:
                page.goto(URL, wait_until="commit", timeout=60000)
                page.wait_for_selector("body", timeout=30000)
                break
            except Exception as e:
                print(f"goto 失败（第 {attempt + 1}/3 次）: {str(e)[:80]}")
                time.sleep(5)
                if attempt == 2:
                    raise
        for _ in range(30):
            if (page.evaluate("() => (document.body.innerText||'').length") or 0) > 200:
                break
            time.sleep(2)
        print("url:", page.url[:140])
        if "login" in page.url:
            print("LOGIN_REQUIRED")
            b.close()
            return 2

        clicked = False
        try:
            tab = page.get_by_text("我的互动", exact=True)
            for i in range(tab.count()):
                if tab.nth(i).is_visible():
                    tab.nth(i).click(timeout=5000)
                    clicked = True
                    break
        except Exception as e:
            print("click err:", e)
        time.sleep(6)
        print("clicked:", clicked)

        txt = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ')")
        pats = {
            "互动得分": r"我的互动\s*([0-9.]+)\s*/\s*10\s*分",
            "有效提问": r"有效提问\s*([0-9]+)\s*条",
            "有效回答": r"有效回答\s*([0-9]+)\s*条",
            "高回答提问": r"获得\s*5\s*个以上有效回答[^0-9]{0,10}([0-9]+)\s*条",
        }
        for k, p in pats.items():
            m = re.search(p, txt)
            print(f"{k}:", m.group(1) if m else "?")
        print("body:", txt[:1000])
        page.screenshot(path="state/report_interact_now.png", full_page=False)
        b.close()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
