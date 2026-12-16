"""扫码登录（改进版）：用 JS 精确点击「扫码」标签页，再定位二维码元素截图。

与 login_qr.py 的差别：
1. 不再依赖 Playwright 的 get_by_text(exact=True)（会点到说明文字或隐藏节点），改为在 DOM 中
   找 textContent 恰为「扫码」且可见的节点，派发一次真实 click。
2. 点击后轮询等待二维码元素（img[src^='data:image'] / canvas / qr 容器）出现，再对该元素截图；
   若 20s 内未出现，输出 DOM 诊断并把整页截图存为诊断图，不冒充实二维码。

用法：
    python3 -u login_qr2.py --wait 600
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

CLICK_TAB_JS = r"""
() => {
  const want = '扫码';
  const all = Array.from(document.querySelectorAll('*'));
  const hits = all.filter(el => {
    const t = (el.textContent || '').trim();
    if (t !== want) return false;
    if (el.children.length > 0) return false;   // 只要叶子节点
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  });
  if (!hits.length) return 'no-leaf';
  const el = hits[0];
  const r = el.getBoundingClientRect();
  el.click();
  // 有些实现只监听父节点
  let p = el.parentElement;
  for (let i = 0; i < 3 && p; i++, p = p.parentElement) {
    try { p.click(); } catch (e) {}
  }
  return JSON.stringify({tag: el.tagName, cls: el.className, x: Math.round(r.x), y: Math.round(r.y)});
}
"""

FIND_QR_JS = r"""
() => {
  const sels = ["img[src^='data:image']", "canvas", "div[class*='qr'] img", "div[class*='code'] img"];
  for (const s of sels) {
    for (const el of document.querySelectorAll(s)) {
      const r = el.getBoundingClientRect();
      if (r.width >= 100 && r.height >= 100) {
        return JSON.stringify({sel: s, w: Math.round(r.width), h: Math.round(r.height),
                               x: Math.round(r.x), y: Math.round(r.y)});
      }
    }
  }
  return '';
}
"""


def logged(page):
    try:
        if "login.zhihuishu.com" in page.url or "passport" in page.url:
            return False
        body = page.evaluate("() => document.body.innerText || ''")
        return any(k in body for k in ("我的提问", "全部问题", "课程问答", "学习进度", "我的课程"))
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=int, default=600)
    args = ap.parse_args()

    with sync_playwright() as pw:
        channel = zhs_config.load().get("browserChannel") or "msedge"
        b = pw.chromium.launch(channel=channel, headless=False,
                               args=["--disable-blink-features=AutomationControlled",
                                     "--no-proxy-server", "--mute-audio"])
        kw = dict(viewport={"width": 1280, "height": 900},
                  locale="zh-CN", timezone_id="Asia/Shanghai")
        if os.path.exists(BOOT):
            kw["storage_state"] = BOOT
        ctx = b.new_context(**kw)
        page = ctx.new_page()

        page.goto("https://login.zhihuishu.com/", wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)
        print("当前页:", page.url[:100], flush=True)

        print("点击扫码标签:", page.evaluate(CLICK_TAB_JS), flush=True)

        info = ""
        deadline = time.time() + 25
        while time.time() < deadline:
            time.sleep(2)
            info = page.evaluate(FIND_QR_JS)
            if info:
                break
        print("二维码元素:", info or "未出现", flush=True)

        if info:
            import json
            d = json.loads(info)
            page.screenshot(path=QR, clip={"x": max(d["x"] - 24, 0), "y": max(d["y"] - 24, 0),
                                           "width": d["w"] + 48, "height": d["h"] + 48})
            print("二维码已保存:", QR, flush=True)
        else:
            page.screenshot(path="state/login_diag.png")
            print("未拿到二维码，诊断图: state/login_diag.png", flush=True)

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
