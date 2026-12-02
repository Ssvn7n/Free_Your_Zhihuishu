"""课程问答（qah5）扫码登录：从课程页「课程问答」入口跳转，扫码后保存登录态。

为什么不直链：qah5 是独立子站，会话与课程站分开；直链打开会被 passport 判为未授权。
从课程学习页的入口跳转，会带上 fromUrl=2 来源标识，与真人操作一致。

登录成功后，同一浏览器上下文里的课程站与问答站 cookie 会一起写回：
- state/qa_state.json      问答任务使用
- state/storage_state.json 课程任务使用（顺带续期）
"""
import os
import subprocess
import time

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

import zhs_config

QR = os.path.abspath("state/qa_qrcode.png")
QA_HOST = "qah5.zhihuishu.com"
LOGIN_HOSTS = ("login.zhihuishu.com", "passport.zhihuishu.com")


def _dismiss(page):
    for t in ("不再提示", "我知道了"):
        try:
            loc = page.get_by_text(t, exact=True).first
            if loc.count() > 0 and loc.is_visible():
                loc.click(timeout=1500)
                time.sleep(0.4)
        except Exception:
            pass


def _open_from_course(page, ctx):
    """从课程页「课程问答」入口跳转；返回问答页对象。"""
    page.goto(zhs_config.course_url(), wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(6000)
    _dismiss(page)

    # 顶栏可能折叠，先点「更多」展开
    try:
        page.get_by_text("更多", exact=True).first.click(timeout=4000)
        time.sleep(1)
    except Exception:
        pass

    href = page.evaluate(
        """() => { const a = document.querySelector('a[href*="qah5.zhihuishu.com"]'); return a ? a.href : ''; }""")
    if not href:
        href = zhs_config.qa_url()
    print("问答入口:", href, flush=True)

    # 优先真实点击（target=_blank 会开新标签）
    try:
        with ctx.expect_page(timeout=15000) as info:
            page.locator('a[href*="qah5.zhihuishu.com"]').first.click(timeout=6000)
        qa = info.value
        print("已从课程页跳转", flush=True)
    except Exception as e:
        print("点击跳转失败，改为同页打开:", str(e)[:80], flush=True)
        qa = ctx.new_page()
        qa.goto(href, wait_until="domcontentloaded", timeout=90000)
    try:
        qa.wait_for_load_state("domcontentloaded", timeout=30000)
    except Exception:
        pass
    qa.wait_for_timeout(5000)
    return qa


def _logged_in(page):
    try:
        if QA_HOST not in page.url:
            return False
        body = page.evaluate("() => document.body.innerText || ''")
        return any(k in body for k in ("我的提问", "全部问题", "我要提问", "回答"))
    except Exception:
        return False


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
        qa = _open_from_course(page, ctx)
        print("当前页:", qa.url[:120], flush=True)

        logged = _logged_in(qa)
        if logged:
            print("问答子站登录态仍有效，无需扫码", flush=True)
        else:
            # 登录页默认停在「账号登录」，切到「扫码」
            try:
                qa.get_by_text("扫码", exact=True).first.click(timeout=6000)
                print("已切到扫码登录", flush=True)
                time.sleep(2)
            except Exception as e:
                print("未找到扫码标签:", str(e)[:60], flush=True)

            shot = False
            try:
                img = qa.locator("img[src^='data:image/png;base64']").first
                if img.count() > 0 and img.is_visible():
                    img.screenshot(path=QR)
                    shot = True
            except Exception as e:
                print("截取二维码失败:", str(e)[:60], flush=True)
            if not shot:
                qa.screenshot(path=QR, full_page=False)
            print("二维码已保存:", QR, flush=True)
            try:
                subprocess.Popen(["open", QR])
            except Exception:
                pass

            deadline = time.time() + 300
            while time.time() < deadline:
                time.sleep(3)
                if _logged_in(qa):
                    logged = True
                    print("登录成功:", qa.url[:110], flush=True)
                    break
            else:
                print("等待扫码超时", flush=True)

        if not logged:
            print("未登录成功，保留原有登录态，不写回 state", flush=True)
            b.close()
            return

        time.sleep(4)
        ctx.storage_state(path="state/qa_state.json")
        ctx.storage_state(path="state/storage_state.json")
        print("登录态已保存: state/qa_state.json 与 state/storage_state.json", flush=True)
        try:
            qa.screenshot(path="state/qa_after.png")
        except Exception:
            pass
        b.close()


if __name__ == "__main__":
    main()
