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
from browser import LAUNCH_ARGS, build_ua


def now():
    return time.strftime("%H:%M:%S")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=25)
    ap.add_argument("--chapter", default=None,
                    help="起始章节（如 2.1）；不填则读 config.json 的 habitChapter，再缺省取第一个视频")
    ap.add_argument("--headed", action="store_true", help="显示浏览器窗口（默认无头运行）")
    args = ap.parse_args()

    target_sec = args.minutes * 60
    # 章节号属于个人课程信息，不写死在代码里
    chapter = args.chapter or zhs_config.load().get("habitChapter") or ""

    with sync_playwright() as pw:
        channel = zhs_config.load().get("browserChannel") or None
        launch_kwargs = {"headless": not args.headed, "args": list(LAUNCH_ARGS)}
        if channel:
            launch_kwargs["channel"] = channel
        b = pw.chromium.launch(**launch_kwargs)
        ctx = b.new_context(storage_state="state/storage_state.json",
                            viewport={"width": 1440, "height": 900},
                            locale="zh-CN", timezone_id="Asia/Shanghai",
                            user_agent=build_ua(b, channel))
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

        # 关闭「学前必读」弹窗：它 position:fixed、z-index 101，会把章节列表和播放器的点击全部吞掉，
        # 导致视频一直 paused（表现为「已播 N 分钟，进度 0/xxx」）
        def close_blockers():
            closed = 0
            for sel in (".dialog-read i.iconguanbi", ".dialog-read .el-dialog__header .iconguanbi",
                        "div.dialog-read i.iconfont", ".el-dialog__headerbtn"):
                try:
                    loc = page.locator(sel).first
                    if loc.count() > 0 and loc.is_visible():
                        loc.click(timeout=2500)
                        closed += 1
                        time.sleep(1)
                except Exception:
                    pass
            # 兜底：仍存在就直接从 DOM 摘除遮罩节点
            try:
                removed = page.evaluate("""() => {
                  let n = 0;
                  document.querySelectorAll('.dialog-read, .el-dialog__wrapper, .v-modal').forEach(el => {
                    const cs = getComputedStyle(el);
                    if (cs.display !== 'none' && el.getBoundingClientRect().width > 300) {
                      el.style.display = 'none'; el.remove(); n++;
                    }
                  });
                  return n;
                }""")
            except Exception:
                removed = 0
            if closed or removed:
                print(f"[{now()}] 已关闭遮挡弹窗: 点击 {closed} 次，移除 {removed} 个节点", flush=True)

        close_blockers()
        time.sleep(2)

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

        def ensure_playing(rounds=3):
            """确认时间轴确实在推进。只做 seek(0) + play()，不改倍速、不在页面内静音。"""
            for _ in range(rounds):
                st0 = play_state() or {}
                if st0.get("dur") and st0.get("cur", 0) >= st0["dur"] - 2:
                    seek_zero()
                try:
                    page.evaluate("""() => {
                      let n = 0;
                      document.querySelectorAll('video').forEach(v => {
                        if (v.paused && v.readyState >= 2) { try { v.play(); n++; } catch (e) {} }
                      });
                      return n;
                    }""")
                except Exception:
                    pass
                cur0 = st0.get("cur") or 0
                time.sleep(6)
                st1 = play_state() or {}
                if st1.get("cur", 0) > cur0 + 1:
                    print(f"[{now()}] 播放已启动，进度 {int(st1['cur'])}/"
                          f"{int(st1.get('dur') or 0)}，倍速 "
                          f"{page.evaluate('() => { const v=document.querySelector(\"video\"); return v ? v.playbackRate : null; }')}",
                          flush=True)
                    return True
                print(f"[{now()}] 播放未推进（{int(st1.get('cur') or 0)}/{int(st1.get('dur') or 0)}），"
                      f"重试第 {_ + 1} 次", flush=True)
                time.sleep(3)
            print(f"[{now()}] 警告：视频仍未开始播放", flush=True)
            return False

        if not ensure_playing():
            # 可能是点击没落到条目上：重新关闭遮挡再点一次
            close_blockers()
            try:
                page.locator("li").filter(
                    has_text=re.compile(r"\d+:\d{2}:\d{2}")).first.click(
                        timeout=5000, position={"x": 30, "y": 22})
                time.sleep(5)
            except Exception:
                pass
            ensure_playing(rounds=2)

        start = time.time()
        last_report = 0
        last_cur = None
        stall = 0

        def force_play():
            """只在 paused 时调用 play()，不做坐标点击（点击会切换暂停/播放，导致进度爬行）。"""
            try:
                return page.evaluate(
                    "() => { let n = 0; document.querySelectorAll('video').forEach(v => {"
                    " if (v.paused) { try { v.play(); n++; } catch (e) {} } }); return n; }")
            except Exception:
                return 0

        def login_lost():
            """登录态失效判定：URL 落到登录域，或播放器元素整体消失且页面出现登录表单。"""
            try:
                u = page.url or ""
            except Exception:
                return False
            if "passport.zhihuishu.com" in u or "login.zhihuishu.com" in u:
                return True
            try:
                n = page.evaluate("() => document.querySelectorAll('video').length")
                if n == 0:
                    t = page.evaluate("() => (document.querySelector('input[type=password]') ? 1 : 0)")
                    return bool(t)
            except Exception:
                pass
            return False

        login_dead = False
        lost_hits = 0

        while time.time() - start < target_sec:
            if page.is_closed():
                print(f"[{now()}] 页面已关闭，提前结束", flush=True)
                break
            try:
                if login_lost():
                    lost_hits += 1
                    print(f"[{now()}] 检测到登录失效（{page.url[:70]}），第 {lost_hits} 次", flush=True)
                    if lost_hits >= 2:
                        login_dead = True
                        print(f"[{now()}] LOGIN_LOST：播放中断，需重新扫码后补跑剩余时长", flush=True)
                        break
                else:
                    lost_hits = 0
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
                    # 弹题关闭后播放器常被暂停，必须重新拉起，否则进度停滞
                    force_play()
                    continue

                st = play_state()
                if st is None:
                    time.sleep(3)
                    continue
                # 播完或接近结尾：从 0 重播，保持时长持续累计
                if st.get("dur") and st["cur"] >= st["dur"] - 2:
                    seek_zero()
                    force_play()
                    print(f"[{now()}] 视频播完，重新从头播放", flush=True)
                elif st.get("paused"):
                    n = force_play()
                    if n:
                        print(f"[{now()}] 检测到暂停，已重新播放（{n} 个 video）", flush=True)
                try:
                    page.mouse.move(500 + int((time.time() * 7) % 200),
                                    400 + int((time.time() * 5) % 120))
                except Exception:
                    pass

                # 停滞看护：60 秒内进度推进不足 5 秒就强制拉起
                if last_cur is not None and st.get("cur", 0) - last_cur < 1:
                    stall += 1
                else:
                    stall = 0
                if stall >= 6:
                    print(f"[{now()}] 进度停滞（{int(st.get('cur') or 0)}），强制拉起", flush=True)
                    force_play()
                    stall = 0
                last_cur = st.get("cur", 0)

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
        if login_dead:
            print(f"[{now()}] 本次实际播放 {elapsed_min} 分钟（目标 {args.minutes}），"
                  f"因登录失效中断，剩余 {max(0, args.minutes - elapsed_min)} 分钟待补跑", flush=True)
        else:
            print(f"[{now()}] 本次实际播放 {elapsed_min} 分钟（目标 {args.minutes}）", flush=True)
        if not login_dead and elapsed_min < args.minutes - 1:
            print(f"[{now()}] 未达目标：页面可能被关闭或播放中断，建议补跑 --minutes {args.minutes - elapsed_min}", flush=True)
        try:
            ctx.storage_state(path="state/storage_state.json")
        except Exception:
            pass
        b.close()
        if login_dead:
            sys.exit(2)


if __name__ == "__main__":
    main()
