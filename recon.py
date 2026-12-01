import json
import time
from pathlib import Path

from browser import Browser
from logger import setup_logger

# 进度上报相关的请求往往带这些关键词
KEYWORDS = ["save", "progress", "study", "record", "video", "course", "play",
            "watch", "learn", "report", "upload", "interval", "log", "polymas"]

LOGIN_HOSTS = ("passport.zhihuishu.com", "login.zhihuishu.com")


def _guess_dom(page):
    """采集当前页面的链接与可点击元素文本，用于后续确定选择器。"""
    links, buttons = [], []
    try:
        for a in page.query_selector_all("a"):
            text = (a.inner_text() or "").strip()
            href = a.get_attribute("href") or ""
            if 2 <= len(text) <= 40 and href:
                links.append({"text": text, "href": href})
    except Exception:
        pass
    try:
        for el in page.query_selector_all("button, [role='button'], [class*='btn'], [class*='course'], [class*='video'], [class*='study'], [class*='lesson']"):
            text = (el.inner_text() or "").strip()
            if 2 <= len(text) <= 40:
                buttons.append({"tag": el.evaluate("e => e.tagName"), "text": text})
    except Exception:
        pass
    return {"links": links, "clickable": buttons}


def run_recon(state_dir="state", headless=False, out="recon.json", wait=240, url=None, log=None):
    log = log or setup_logger()
    browser = Browser(state_dir=state_dir, headless=headless)
    context = browser.start()
    page = context.new_page()

    captured = []

    def on_request(req):
        if req.resource_type not in ("xhr", "fetch", "document"):
            return
        url = req.url
        if any(k in url.lower() for k in KEYWORDS):
            entry = {"type": "request", "url": url, "method": req.method}
            try:
                pd = req.post_data
                if pd:
                    entry["post_data"] = pd[:800]
            except Exception:
                pass
            captured.append(entry)

    def on_response(resp):
        url = resp.url
        if any(k in url.lower() for k in KEYWORDS):
            entry = {"type": "response", "url": url}
            try:
                entry["status"] = resp.status
            except Exception:
                pass
            try:
                body = resp.text()
                if body:
                    entry["body"] = body[:800]
            except Exception:
                pass
            captured.append(entry)

    page.on("request", on_request)
    page.on("response", on_response)

    target = url or "https://passport.zhihuishu.com/"
    page.goto(target, wait_until="domcontentloaded")
    time.sleep(4)
    log.info("当前页面: %s", page.url)

    if any(h in page.url for h in LOGIN_HOSTS):
        log.error("尚未登录。请先运行: python main.py login 完成扫码登录。")
        browser.close()
        return None

    log.info("已登录。开始监听网络请求，将持续 %d 秒。", wait)
    log.info(">>> 请手动操作：进入课程列表 → 点开一门课 → 播放一个视频（触发进度上报）。")
    log.info(">>> 我会自动记录期间的所有相关请求，无需手动结束。")

    # 定时结束：期间每 30 秒提示一次进度
    end = time.time() + wait
    while time.time() < end:
        time.sleep(30)
        log.info("监听中... 已采集 %d 条请求（剩余约 %d 秒）", len(captured), int(end - time.time()))

    dom = _guess_dom(page)
    result = {
        "url": page.url,
        "title": page.title(),
        "dom_guess": dom,
        "captured_requests": captured,
        "captured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }

    out_path = Path(out)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("采集结果已写入 %s（%d 条请求）", out_path, len(captured))

    browser.save_state()
    browser.close()
    return result
