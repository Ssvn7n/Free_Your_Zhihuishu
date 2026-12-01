"""课程问答（qah5）扫码登录：等待登录页渲染 -> 截取二维码 -> 等待登录完成。"""
import os
import subprocess
import time

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

import zhs_config

URL = "https://qah5.zhihuishu.com/qa.html"
QR = os.path.abspath("state/qa_qrcode.png")


def main():
    os.makedirs("state", exist_ok=True)
    with sync_playwright() as pw:
        channel = zhs_config.load().get("browserChannel") or "msedge"
        b = pw.chromium.launch(channel=channel, headless=False,
                               args=["--disable-blink-features=AutomationControlled",
                                     "--no-proxy-server", "--mute-audio"])
        ctx = b.new_context(storage_state="state/storage_state.json",
                            viewport={"width": 1440, "height": 900},
                            locale="zh-CN", timezone_id="Asia/Shanghai")
        page = ctx.new_page()
        for _ in range(2):
            try:
                page.goto(URL, wait_until="commit", timeout=90000)
                break
            except Exception as e:
                print("打开超时，重试:", str(e)[:60], flush=True)
                time.sleep(3)

        # 等登录页真正渲染（会先经过 passport.zhihuishu.com 空白页）
        for _ in range(12):
            time.sleep(3)
            try:
                t = page.evaluate("() => document.body.innerText || ''")
            except Exception:
                t = ""
            if "扫码" in t or "账号登录" in t:
                break
        print("登录页:", page.url[:90], flush=True)

        # 只截二维码图片
        shot = False
        try:
            img = page.locator("img[src^='data:image/png;base64']").first
            if img.count() > 0:
                img.screenshot(path=QR)
                shot = True
        except Exception as e:
            print("截取二维码失败:", str(e)[:60], flush=True)
        if not shot:
            page.screenshot(path=QR, full_page=False)
        print("二维码已保存:", QR, flush=True)
        try:
            subprocess.Popen(["open", QR])
        except Exception:
            pass

        # 等待登录完成：URL 回到 qa.html
        deadline = time.time() + 300
        while time.time() < deadline:
            time.sleep(3)
            try:
                u = page.url
                if u.startswith("https://qah5.zhihuishu.com"):
                    print("已进入问答页:", u[:100], flush=True)
                    break
                body = page.evaluate("() => document.body.innerText || ''")
                if "我的提问" in body or "我要提问" in body or "全部问题" in body:
                    print("问答页已就绪:", u[:100], flush=True)
                    break
            except Exception:
                pass
        else:
            print("等待扫码超时", flush=True)

        time.sleep(5)
        ctx.storage_state(path="state/qa_state.json")
        try:
            print("页面片段:", (page.evaluate("()=>document.body.innerText||''") or "")[:200].replace("\n", " | "), flush=True)
        except Exception:
            pass
        page.screenshot(path="state/qa_after.png")
        b.close()


if __name__ == "__main__":
    main()
