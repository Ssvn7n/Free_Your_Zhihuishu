"""扫码登录（登录中心根页兜底通道）。

qa_login.py 走的是「课程页 → 问答入口 → service 跳转」，实测该 service URL 返回 HTTP 400，
登录页无法渲染。本脚本改为直接打开登录中心根页，切到「扫码」抓二维码，
人工扫码后把 cookie 写回 state/qa_state.json 与 state/storage_state.json。

用法：
    python3 -u login_qr.py --wait 480
成功时最后一行输出 LOGIN_OK。
"""
import argparse
import os
import time

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

import zhs_config

QR = os.path.abspath("state/qr_now.png")
BOOT = "state/storage_state.json"


def logged(page):
    try:
        if "login.zhihuishu.com" in page.url or "passport" in page.url:
            return False
        body = page.evaluate("() => document.body.innerText || ''")
        return any(k in body for k in ("我的提问", "全部问题", "课程问答", "学习进度", "我的课程"))
    except Exception:
        return False


def grab_qr(page):
    """依次尝试：二维码 img、扫码面板容器、整页。"""
    for sel in ("img[src^='data:image']",
                "div.qrcode img", "canvas",
                "div[class*='qr']", "div[class*='code']"):
        try:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible():
                loc.screenshot(path=QR)
                return sel
        except Exception:
            continue
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=int, default=480, help="等待扫码秒数")
    args = ap.parse_args()

    with sync_playwright() as pw:
        channel = zhs_config.load().get("browserChannel") or "msedge"
        b = pw.chromium.launch(channel=channel, headless=False,
                               args=["--disable-blink-features=AutomationControlled",
                                     "--no-proxy-server", "--mute-audio"])
        kw = dict(viewport={"width": 1440, "height": 900},
                  locale="zh-CN", timezone_id="Asia/Shanghai")
        if os.path.exists(BOOT):
            kw["storage_state"] = BOOT
        ctx = b.new_context(**kw)
        page = ctx.new_page()

        page.goto("https://login.zhihuishu.com/", wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)
        print("当前页:", page.url[:100], flush=True)

        # 切到扫码
        ok_tab = False
        for t in ("扫码", "扫码登录", "二维码登录"):
            try:
                page.get_by_text(t, exact=True).first.click(timeout=4000)
                ok_tab = True
                print(f"已切换到「{t}」", flush=True)
                break
            except Exception:
                continue
        if not ok_tab:
            print("未找到扫码标签，按当前页抓图", flush=True)
        time.sleep(4)

        sel = grab_qr(page)
        print("二维码元素:", sel or "未命中，已整页截图", flush=True)
        if not sel:
            page.screenshot(path=QR)
        print("二维码已保存:", QR, flush=True)
        try:
            os.system(f"open '{QR}'")
        except Exception:
            pass

        deadline = time.time() + args.wait
        while time.time() < deadline:
            time.sleep(4)
            if logged(page):
                print("登录成功:", page.url[:110], flush=True)
                time.sleep(4)
                ctx.storage_state(path="state/qa_state.json")
                ctx.storage_state(path="state/storage_state.json")
                print("登录态已保存", flush=True)
                b.close()
                print("LOGIN_OK", flush=True)
                return
        print("等待扫码超时", flush=True)
        b.close()
        print("LOGIN_TIMEOUT", flush=True)


if __name__ == "__main__":
    main()
