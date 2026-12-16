"""扫码登录（含登录后跳转与校验）——修复 login_qr2 的两个缺陷。

缺陷 1：login_qr2 用「页面正文出现 我的课程/学习进度 等关键词」判定登录成功。
        实际扫码后站点会直接跳到视频学习页（studyvideoh5），正文里没有这些词，
        于是登录成功也判为失败，storage_state 根本没写回。
缺陷 2：二维码约 5 分钟失效，单次长 wait 没有意义；本脚本每 --refresh 秒重载页面换新码。

流程：
  1. 打开 login.zhihuishu.com，点「扫码」标签，截取二维码到 state/qr_now.png
  2. 轮询判定：URL 主机离开 login/passport = 登录成功（辅以正文关键词兜底）
  3. 登录后主动 goto 课程视频页 → 等待章节列表 → 校验（video 元素 / 章节条目 / 未被踢回登录页）
  4. 再校验学习报告页是否可读（不被重定向 passport）
  5. 全部通过才把 storage_state 写入 state/qa_state.json 与 state/storage_state.json，输出 LOGIN_OK
  6. 任一步失败输出 LOGIN_TIMEOUT / VERIFY_FAIL 并保留诊断截图，不写坏旧状态

用法：
    python3 -u login_qr3.py --wait 300
    python3 -u login_qr3.py --wait 300 --refresh 240 --headed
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
REPORT_URL = ("https://stuonline.zhihuishu.com/stuonline/stuLearnReportNew/index"
              "?recruitId=465795&courseId=1000010112")

CLICK_TAB_JS = r"""
() => {
  const want = '扫码';
  const hits = Array.from(document.querySelectorAll('*')).filter(el => {
    const t = (el.textContent || '').trim();
    if (t !== want) return false;
    if (el.children.length > 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  });
  if (!hits.length) return 'no-leaf';
  const el = hits[0];
  el.click();
  let p = el.parentElement;
  for (let i = 0; i < 3 && p; i++, p = p.parentElement) { try { p.click(); } catch (e) {} }
  return 'clicked';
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


def host(url):
    try:
        return url.split("/")[2]
    except Exception:
        return ""


def on_login_gate(url):
    h = host(url)
    return h.startswith("login.") or h.startswith("passport.") or "passport" in url


def grab_qr(page, tag=""):
    """切到扫码 tab 并截图二维码；返回是否成功。"""
    try:
        page.evaluate(CLICK_TAB_JS)
    except Exception:
        pass
    info = ""
    deadline = time.time() + 25
    while time.time() < deadline:
        time.sleep(2)
        try:
            info = page.evaluate(FIND_QR_JS)
        except Exception:
            info = ""
        if info:
            break
    if not info:
        print(f"二维码未出现{tag}", flush=True)
        try:
            page.screenshot(path=f"state/login_diag{tag}.png")
        except Exception:
            pass
        return False
    import json as _json
    d = _json.loads(info)
    try:
        page.screenshot(path=QR, clip={"x": max(d["x"] - 24, 0), "y": max(d["y"] - 24, 0),
                                       "width": d["w"] + 48, "height": d["h"] + 48})
        print(f"二维码已保存{tag}: {QR} ({d['w']}x{d['h']})", flush=True)
        return True
    except Exception as e:
        print(f"二维码截图失败{tag}: {str(e)[:80]}", flush=True)
        return False


def logged_in(page):
    """URL 主机离开登录域即视为已登录；正文关键词仅作兜底。"""
    u = page.url
    if not on_login_gate(u):
        return "url"
    try:
        body = page.evaluate("() => document.body.innerText || ''")
    except Exception:
        return ""
    for k in ("我的提问", "全部问题", "课程问答", "学习进度", "我的课程", "退出登录", "个人中心"):
        if k in body:
            return "text:" + k
    return ""


def verify(page):
    """登录后跳转课程页 + 报告页校验；返回 (ok, 说明)。"""
    try:
        page.goto(zhs_config.course_url(), wait_until="domcontentloaded", timeout=60000)
        time.sleep(4)
        if on_login_gate(page.url):
            return False, f"课程页被重定向登录: {page.url[:80]}"
        try:
            page.wait_for_selector("div.nodeLab, li", timeout=40000)
            sel_ok = True
        except Exception:
            sel_ok = False
        info = page.evaluate("""() => {
            const vids = document.querySelectorAll('video').length;
            const lis = document.querySelectorAll('li').length;
            const t = (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 120);
            return {vids, lis, t};
        }""")
        page.screenshot(path="state/verify_course.png")
        print(f"课程页: url={page.url[:90]}",
              f"章节列表={sel_ok}", f"video={info['vids']} li={info['lis']}", flush=True)
        print(f"课程页正文片段: {info['t']}", flush=True)
        if not (sel_ok or info["lis"] > 5):
            return False, "课程页未出现章节列表"
    except Exception as e:
        return False, f"课程页校验异常: {str(e)[:100]}"

    try:
        page.goto(REPORT_URL, wait_until="domcontentloaded", timeout=60000)
        time.sleep(6)
        if on_login_gate(page.url):
            return False, f"报告页被重定向登录: {page.url[:80]}"
        body = page.evaluate("() => (document.body.innerText || '').replace(/\\s+/g, ' ')")
        page.screenshot(path="state/verify_report.png")
        print(f"报告页: url={page.url[:90]}", flush=True)
        print(f"报告页正文片段: {body[:200]}", flush=True)
        return True, "报告页可读"
    except Exception as e:
        return False, f"报告页校验异常: {str(e)[:100]}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=int, default=300, help="总等待扫码秒数")
    ap.add_argument("--refresh", type=int, default=240, help="每 N 秒刷新二维码（码约 5 分钟失效）")
    ap.add_argument("--poll", type=int, default=5, help="每 N 秒校验一次登录态（默认 5 秒）")
    ap.add_argument("--headed", action="store_true", help="显示浏览器窗口")
    args = ap.parse_args()

    with sync_playwright() as pw:
        channel = zhs_config.load().get("browserChannel") or "msedge"
        kw = {"headless": not args.headed,
              "args": ["--disable-blink-features=AutomationControlled",
                       "--no-proxy-server", "--mute-audio"]}
        if channel:
            kw["channel"] = channel
        b = pw.chromium.launch(**kw)
        ctx_kw = dict(viewport={"width": 1280, "height": 900},
                      locale="zh-CN", timezone_id="Asia/Shanghai")
        if os.path.exists(BOOT):
            ctx_kw["storage_state"] = BOOT
        ctx = b.new_context(**ctx_kw)
        page = ctx.new_page()

        page.goto("https://login.zhihuishu.com/", wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)
        print("当前页:", page.url[:100], flush=True)
        grab_qr(page)

        t0 = time.time()
        last_refresh = time.time()
        hit = ""
        poll = max(1, int(args.poll))
        while time.time() - t0 < args.wait:
            time.sleep(poll)
            hit = logged_in(page)
            if hit:
                break
            if time.time() - last_refresh >= args.refresh:
                last_refresh = time.time()
                print(f"刷新二维码（已等 {int(time.time() - t0)}s）", flush=True)
                try:
                    page.goto("https://login.zhihuishu.com/", wait_until="domcontentloaded",
                              timeout=60000)
                    time.sleep(4)
                    grab_qr(page, "_r")
                except Exception as e:
                    print("刷新失败:", str(e)[:80], flush=True)

        if not hit:
            print("等待扫码超时", flush=True)
            try:
                page.screenshot(path="state/login_timeout.png")
            except Exception:
                pass
            b.close()
            print("LOGIN_TIMEOUT", flush=True)
            return

        print(f"检测到登录成功（依据 {hit}），当前 url={page.url[:90]}", flush=True)
        time.sleep(4)
        ok, why = verify(page)
        print("校验结果:", ok, why, flush=True)
        if not ok:
            try:
                ctx.storage_state(path="state/storage_state_failed.json")
            except Exception:
                pass
            b.close()
            print("VERIFY_FAIL", flush=True)
            return

        # 校验通过才落盘，避免用无效会话覆盖可用状态
        ctx.storage_state(path="state/qa_state.json")
        ctx.storage_state(path="state/storage_state.json")
        try:
            import json as _json
            with open("state/login_status.json", "w", encoding="utf-8") as _f:
                _json.dump({"ok": True, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "source": "qr"}, _f, ensure_ascii=False)
        except Exception:
            pass
        print("登录态已保存: state/qa_state.json, state/storage_state.json", flush=True)
        b.close()
        print("LOGIN_OK", flush=True)


if __name__ == "__main__":
    main()
