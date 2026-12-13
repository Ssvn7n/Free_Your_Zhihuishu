"""课程问答（qah5）登录：从学生门户进入问答并扫码。

入口链路（直链会被判未授权、反复 400，故统一走门户）：
    https://onlineweb.zhihuishu.com/onlinestuh5
      → 课程卡片「问答」
      → qah5

登录成功后按需写回：
- state/storage_state.json 课程站与门户（顺带续期）
- state/qa_state.json      问答任务使用
"""
import os
import subprocess
import time

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

import zhs_config
from browser import LAUNCH_ARGS, build_ua

PORTAL = "https://onlineweb.zhihuishu.com/onlinestuh5"
QR = os.path.abspath("state/qa_qrcode.png")
QA_HOST = "qah5.zhihuishu.com"
LOGIN_HOSTS = ("login.zhihuishu.com", "passport.zhihuishu.com")


def _text(page):
    try:
        return page.evaluate("() => document.body.innerText || ''") or ""
    except Exception:
        return ""


def _on_login(page):
    u = page.url
    if any(h in u for h in LOGIN_HOSTS):
        return True
    t = _text(page)
    return ("扫码" in t and "账号登录" in t and "共享课" not in t)


def _portal_ready(page):
    u = page.url
    if "onlineweb.zhihuishu.com" not in u:
        return False
    t = _text(page)
    return any(k in t for k in ("共享课", "进行中", "成绩分析", "思想道德"))


def _dump_qa_entries(page):
    return page.evaluate("""() => {
      const out = [];
      document.querySelectorAll('*').forEach(e => {
        if (e.children.length) return;
        const t = (e.innerText || '').trim();
        if (t !== '问答' && t !== '课程问答') return;
        const r = e.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) return;
        out.push({t, x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2)});
      });
      return out;
    }""")


def _scan_qr(page):
    """在 passport 登录页切到扫码并截二维码，返回是否截到图片。"""
    try:
        page.get_by_text("扫码", exact=True).first.click(timeout=6000)
        print("已切到扫码登录", flush=True)
        time.sleep(2)
    except Exception as e:
        print("未找到扫码标签:", str(e)[:60], flush=True)

    shot = False
    try:
        img = page.locator("img[src^='data:image/png;base64']").first
        if img.count() > 0 and img.is_visible():
            img.screenshot(path=QR)
            shot = True
    except Exception as e:
        print("截取二维码失败:", str(e)[:60], flush=True)
    if not shot:
        try:
            page.screenshot(path=QR, full_page=False)
            shot = True
        except Exception:
            pass
    if shot:
        print("二维码已保存:", QR, flush=True)
        try:
            subprocess.Popen(["open", QR])
        except Exception:
            pass
    return shot


def _wait_portal(page, seconds=300):
    deadline = time.time() + seconds
    while time.time() < deadline:
        time.sleep(3)
        if _portal_ready(page):
            return True
    return False


def _open_qa_from_portal(page, ctx):
    """在门户找到课程「问答」入口并进入；返回问答页或 None。"""
    entries = _dump_qa_entries(page)
    print("门户问答入口:", entries, flush=True)
    if not entries:
        return None

    before = len(ctx.pages)
    x, y = entries[0]["x"], entries[0]["y"]
    try:
        page.mouse.click(x, y)
        print(f"已点击门户问答 ({x},{y})", flush=True)
    except Exception as e:
        print("点击失败:", str(e)[:60], flush=True)
        return None

    qa = None
    for _ in range(15):
        time.sleep(1)
        if len(ctx.pages) > before:
            qa = ctx.pages[-1]
            break
        if QA_HOST in page.url:
            qa = page
            break
    if qa is None:
        # 兜底：用 JS 触发最近的可点击祖先
        try:
            page.evaluate("""() => {
              const leaf = [...document.querySelectorAll('*')].find(e =>
                e.children.length === 0 && ['问答','课程问答'].includes((e.innerText||'').trim()));
              if (!leaf) return;
              let n = leaf;
              for (let i = 0; i < 5 && n; i++) {
                if (getComputedStyle(n).cursor === 'pointer') { n.click(); return; }
                n = n.parentElement;
              }
              leaf.click();
            }""")
            time.sleep(5)
        except Exception:
            pass
        if QA_HOST in page.url:
            qa = page
        elif len(ctx.pages) > before:
            qa = ctx.pages[-1]
    if qa is None:
        return None
    try:
        qa.wait_for_load_state("domcontentloaded", timeout=30000)
    except Exception:
        pass
    qa.wait_for_timeout(6000)
    return qa


def main():
    os.makedirs("state", exist_ok=True)
    with sync_playwright() as pw:
        channel = zhs_config.load().get("browserChannel") or None
        launch_kwargs = {"headless": False, "args": list(LAUNCH_ARGS)}
        if channel:
            launch_kwargs["channel"] = channel
        b = pw.chromium.launch(**launch_kwargs)
        ctx = b.new_context(storage_state="state/storage_state.json",
                            viewport={"width": 1440, "height": 1000},
                            locale="zh-CN", timezone_id="Asia/Shanghai",
                            user_agent=build_ua(b, channel))
        page = ctx.new_page()
        page.goto(PORTAL, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(6000)
        print("门户:", page.url[:110], flush=True)

        portal_ok = False
        if _on_login(page):
            print("门户登录态已过期，需要扫码", flush=True)
            if not _scan_qr(page):
                print("二维码获取失败，退出", flush=True)
                b.close()
                return
            if _wait_portal(page, 600):
                portal_ok = True
                print("门户登录成功:", page.url[:100], flush=True)
            else:
                print("等待扫码超时，未写回 state", flush=True)
                b.close()
                return
        else:
            portal_ok = _portal_ready(page)
            print("门户登录态有效:", portal_ok, flush=True)

        if not portal_ok:
            print("门户页面状态异常，退出", flush=True)
            b.close()
            return

        # 门户会话先落到 storage_state，避免扫码白费
        ctx.storage_state(path="state/storage_state.json")

        qa = _open_qa_from_portal(page, ctx)
        if qa is None:
            print("未能从门户进入问答页", flush=True)
            b.close()
            return
        print("问答页:", qa.url[:140], flush=True)
        body = _text(qa)
        print("问答内容长度:", len(body), "| 片段:", body[:120].replace("\n", " | "), flush=True)

        if QA_HOST in qa.url and len(body) > 80:
            time.sleep(3)
            ctx.storage_state(path="state/qa_state.json")
            print("问答登录态已保存: state/qa_state.json", flush=True)
        else:
            print("问答页未正常打开，未写 qa_state", flush=True)
        try:
            qa.screenshot(path="state/qa_after.png")
        except Exception:
            pass
        b.close()


if __name__ == "__main__":
    main()
