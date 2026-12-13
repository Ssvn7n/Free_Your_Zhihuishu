"""只读：打开学习报告页，切到「学习习惯」标签，输出已规律学习天数与得分。"""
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
        # 站点偶发 TLS/连接抖动（ERR_SSL_VERSION_OR_CIPHER_MISMATCH、ERR_INTERNET_DISCONNECTED），重试 3 次
        for attempt in range(3):
            try:
                page.goto(URL, wait_until="domcontentloaded", timeout=60000)
                break
            except Exception as e:
                print(f"goto 失败（第 {attempt + 1}/3 次）: {str(e)[:80]}")
                time.sleep(5)
                if attempt == 2:
                    raise
        time.sleep(8)
        print("url:", page.url[:140])

        if "login" in page.url:
            print("LOGIN_REQUIRED")
            b.close()
            return 2

        clicked = False
        try:
            tab = page.get_by_text("学习习惯", exact=True)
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
        m1 = re.search(r"学习习惯\s*([0-9.]+)\s*/\s*20\s*分", txt)
        m2 = re.search(r"已规律学习\s*(\d+)\s*天", txt)
        m3 = re.search(r"还需规律学习\s*(\d+)\s*天", txt)
        m4 = re.search(r"当前课程总得分\s*=?\s*([0-9.]+)", txt)
        print("习惯得分:", m1.group(1) if m1 else "?")
        print("已规律学习:", m2.group(1) if m2 else "?")
        print("还需:", m3.group(1) if m3 else "?")
        print("总得分:", m4.group(1) if m4 else "?")
        print("body:", txt[:900])
        page.screenshot(path="state/report_habit_now.png", full_page=False)
        b.close()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
