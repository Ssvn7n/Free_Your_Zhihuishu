"""规律学习：每日播放课程视频累计学习时长（默认 25 分钟）。

用法：
    python3 habit_daily.py                 # 播 25 分钟
    python3 habit_daily.py --minutes 3
    python3 habit_daily.py --chapter 2.1  # 指定从哪一节开始

章节优先取 --chapter，其次 config.json 的 habitChapter，都没有就播列表第一个视频。

说明：
- 只做「播放 + 保活」，不改倍速、不改音量（--mute-audio 在标签页层静音）
- 遇弹题面板：点一个选项再关闭（进度已满，不影响成绩）
- 播放停滞时用真实鼠标点播放器恢复
"""
import argparse
import os
import re
import sys
import time

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

import zhs_config


def now():
    return time.strftime("%H:%M:%S")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=25)
    ap.add_argument("--chapter", default=None,
                    help="起始章节（如 2.1）；不填则读 config.json 的 habitChapter，再缺省取第一个视频")
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()

    target_sec = args.minutes * 60
    # 章节号属于个人课程信息，不写死在代码里
    chapter = args.chapter or zhs_config.load().get("habitChapter") or ""

    with sync_playwright() as pw:
        channel = zhs_config.load().get("browserChannel") or "msedge"
        b = pw.chromium.launch(channel=channel, headless=args.headless,
                               args=["--disable-blink-features=AutomationControlled",
                                     "--no-proxy-server", "--mute-audio"])
        ctx = b.new_context(storage_state="state/storage_state.json",
                            viewport={"width": 1440, "height": 900},
                            locale="zh-CN", timezone_id="Asia/Shanghai")
        page = ctx.new_page()
        page.goto(zhs_config.course_url(), wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector("div.nodeLab, li", timeout=40000)
        time.sleep(6)

        # 关闭提示条
        for t in ("不再提示", "我知道了"):
            try:
                loc = page.get_by_text(t, exact=True).first
                if loc.count() > 0 and loc.is_visible():
                    loc.click(timeout=2000)
                    time.sleep(0.5)
            except Exception:
                pass

        # 按章节号点视频（点条目左侧，避开 AI 气泡）；没指定章节就点列表里第一个视频
        clicked = False
        for _ in range(3):
            if chapter:
                items = page.locator("li").filter(has_text=chapter)
            else:
                items = page.locator("li").filter(has_text=re.compile(r"\d+:\d{2}:\d{2}"))
            if items.count() == 0:
                time.sleep(2)
                continue
            try:
                items.first.click(timeout=5000, position={"x": 30, "y": 22})
                clicked = True
                break
            except Exception:
                time.sleep(1)
        print(f"[{now()}] 点击章节 {chapter or '首个视频'}: {clicked}", flush=True)
        time.sleep(6)

        def seek_zero():
            """从头播放：已完成的视频默认从结尾续播，必须拖回 0。"""
            try:
                return page.evaluate(
                    """() => { let n = 0;
                        document.querySelectorAll('video').forEach(v => {
                          if (v.duration && isFinite(v.duration)) { v.currentTime = 0; n++; }
                        }); return n; }""")
            except Exception:
                return 0

        def play_state():
            try:
                return page.evaluate("""() => {
                  let best = null, area = 0;
                  document.querySelectorAll('video').forEach(v => {
                    const r = v.getBoundingClientRect(); const a = r.width * r.height;
                    if (a >= area && r.width > 80) { area = a; best = v; }
                  });
                  return best ? {cur: best.currentTime, dur: best.duration, paused: best.paused} : null;
                }""")
            except Exception:
                return None

        print(f"[{now()}] 拖回开头: {seek_zero()} 个 video", flush=True)
        start = time.time()
        last_report = 0
        while time.time() - start < target_sec:
            if page.is_closed():
                print(f"[{now()}] 页面已关闭，提前结束", flush=True)
                break
            try:
                panel = page.locator("li.topic-item")
                if panel.count() > 0 and panel.first.is_visible():
                    try:
                        panel.first.click(timeout=2000)
                        time.sleep(0.5)
                        page.get_by_text("关闭", exact=True).first.click(timeout=2500)
                        print(f"[{now()}] 弹题已处理", flush=True)
                    except Exception:
                        pass
                    time.sleep(2)
                    continue

                st = play_state()
                if st is None:
                    time.sleep(3)
                    continue
                # 播完或接近结尾：从 0 重播，保持时长持续累计
                if st.get("dur") and (st["cur"] >= st["dur"] - 2 or st.get("paused")):
                    if st["cur"] >= st["dur"] - 2:
                        seek_zero()
                        print(f"[{now()}] 视频播完，重新从头播放", flush=True)
                    else:
                        page.mouse.click(720, 450)
                try:
                    page.mouse.move(500 + int((time.time() * 7) % 200),
                                    400 + int((time.time() * 5) % 120))
                except Exception:
                    pass

                elapsed = int(time.time() - start)
                if elapsed - last_report >= 60:
                    last_report = elapsed
                    print(f"[{now()}] 已播 {elapsed // 60} 分钟，进度 "
                          f"{int(st['cur']) if st else '?'}/"
                          f"{int(st['dur']) if st and st.get('dur') else '?'}", flush=True)
            except Exception as e:
                print(f"[{now()}] 循环异常（已忽略）: {str(e)[:80]}", flush=True)
            time.sleep(5)

        elapsed_min = int((time.time() - start) / 60)
        print(f"[{now()}] 本次实际播放 {elapsed_min} 分钟（目标 {args.minutes}）", flush=True)
        if elapsed_min < args.minutes - 1:
            print(f"[{now()}] 未达目标：页面可能被关闭或播放中断，建议补跑 --minutes {args.minutes - elapsed_min}", flush=True)
        try:
            ctx.storage_state(path="state/storage_state.json")
        except Exception:
            pass
        b.close()


if __name__ == "__main__":
    main()
