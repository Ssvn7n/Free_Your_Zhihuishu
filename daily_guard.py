"""每日任务守护入口：登录态校验 → 自动续期 → 执行 → 失败/掉线自动补跑。

解决的问题（原 daily_all.py 的缺陷）：
  1. 不校验登录态：会话过期时 habit 会白等 25 分钟并误报「已播 25 分钟」；
  2. 不自动拉起：中途掉登录、问答作答失败、时长不足，都不会自行恢复。

流程：
  A. 探测学习报告页是否可读（不可读 = 登录失效）
  B. 失效则自动跑 login_qr3.py 出二维码并等待扫码（含自动换码），成功后继续
  C. 执行 daily_all.py（习惯播放 + 问答并发）
  D. 若播放时长不足或检测到 LOGIN_LOST → 重新扫码 → 只补跑剩余分钟（最多 2 轮）
  E. 若有子任务因登录失效拿到 0 条题目 → 重新登录后重跑一次问答
  F. 收尾再探测一次登录态，输出结构化结论

用法：
    python3 -u daily_guard.py --minutes 25 --max 3
    python3 -u daily_guard.py --minutes 25 --max 3 --login-wait 600
"""
import argparse
import os
import re
import subprocess
import sys
import time

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)

REPORT_URL = ("https://stuonline.zhihuishu.com/stuonline/stuLearnReportNew/index"
              "?recruitId=465795&courseId=1000010112")
GATE = ("passport.zhihuishu.com", "login.zhihuishu.com")


def now():
    return time.strftime("%H:%M:%S")


def login_ok(quiet=": 登录态可用于学习报告页"):
    """只读探测：报告页不被重定向到登录域即视为有效。"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        try:
            b = pw.chromium.launch(channel="msedge", headless=True,
                                   args=["--disable-blink-features=AutomationControlled",
                                         "--no-proxy-server", "--mute-audio"])
        except Exception:
            b = pw.chromium.launch(headless=True,
                                   args=["--no-proxy-server", "--mute-audio"])
        ctx = b.new_context(storage_state="state/storage_state.json",
                            viewport={"width": 1280, "height": 900},
                            locale="zh-CN", timezone_id="Asia/Shanghai")
        page = ctx.new_page()
        ok = False
        try:
            page.goto(REPORT_URL, wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
            ok = not any(g in page.url for g in GATE)
            body = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ')")
            print(f"[{now()}] 登录探测{quiet}: {'有效' if ok else '失效'} ({page.url[:80]})", flush=True)
            if not ok:
                print(f"[{now()}] 探测页片段: {body[:120]}", flush=True)
        except Exception as e:
            print(f"[{now()}] 登录探测异常: {str(e)[:100]}", flush=True)
        finally:
            try:
                b.close()
            except Exception:
                pass
        return ok


def relogin(wait_sec, refresh=240, attempts=2, headed=True):
    """自动出二维码并等待扫码；多轮换码，任一轮成功即返回 True。"""
    for i in range(1, attempts + 1):
        cmd = [sys.executable, "-u", "login_qr3.py",
               "--wait", str(wait_sec), "--refresh", str(refresh)]
        if headed:
            cmd.append("--headed")
        print(f"[{now()}] 触发扫码登录 第 {i}/{attempts} 轮（{wait_sec}s）", flush=True)
        p = subprocess.run(cmd, capture_output=True, text=True)
        tail = (p.stdout or "").strip().splitlines()
        for line in tail[-8:]:
            print("  " + line, flush=True)
        if "LOGIN_OK" in (p.stdout or ""):
            print(f"[{now()}] 登录续期成功", flush=True)
            return True
        print(f"[{now()}] 第 {i} 轮未完成扫码（{ 'TIMEOUT' if 'LOGIN_TIMEOUT' in (p.stdout or '') else 'VERIFY_FAIL' }）", flush=True)
    return False


def run_stream(cmd, tag):
    """执行子进程并实时回显，返回 (退出码, 输出全文)。"""
    print(f"[{now()}] ===> 执行 {tag}: {' '.join(cmd[1:])}", flush=True)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    buf = []
    for line in p.stdout:
        buf.append(line)
        sys.stdout.write(line)
        sys.stdout.flush()
    p.wait()
    return p.returncode, "".join(buf)


def played_minutes(out):
    vals = [int(m) for m in re.findall(r"本次实际播放\s*(\d+)\s*分钟", out)]
    return max(vals) if vals else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=25)
    ap.add_argument("--max", type=int, default=3, help="本次作答题目上限")
    ap.add_argument("--ask", type=int, default=1, help="本次发布几条提问，0 表示只答不问")
    ap.add_argument("--login-wait", type=int, default=600)
    ap.add_argument("--no-headed", action="store_true", help="扫码窗口不显示浏览器")
    args = ap.parse_args()

    t0 = time.time()
    headed = not args.no_headed

    if not login_ok():
        if not relogin(args.login_wait, headed=headed):
            print(f"[{now()}] GUARD_RESULT=LOGIN_FAIL：两轮扫码均未完成，未执行今日任务", flush=True)
            return 3

    remaining = args.minutes
    total_played = 0
    qa_done = False
    guard_login_fail = False

    # 第一轮：习惯 + 问答并发
    code, out = run_stream([sys.executable, "-u", "daily_all.py",
                            "--habit-minutes", str(remaining), "--qa-max", str(args.max),
                            "--qa-ask", str(args.ask)], "daily_all")
    got = played_minutes(out)
    total_played += got
    qa_done = "拿到 0 条题目" not in out and "[qa_all] 结束，退出码 0" in out
    lost = "LOGIN_LOST" in out or code == 2
    print(f"[{now()}] 第一轮：播放 {got} 分钟，问答{'完成' if qa_done else '未完成'}，退出码 {code}", flush=True)

    # 补跑：登录失效或时长不足
    for rnd in range(1, 3):
        if total_played >= args.minutes - 1 and not lost:
            break
        print(f"[{now()}] 需补跑：已播 {total_played}/{args.minutes} 分钟，登录失效={lost}", flush=True)
        if lost or not login_ok():
            if not relogin(args.login_wait, headed=headed):
                guard_login_fail = True
                break
            lost = False
        remaining = max(0, args.minutes - total_played)
        if remaining <= 0:
            break
        code, out = run_stream([sys.executable, "-u", "habit_daily.py",
                                "--minutes", str(remaining)], f"habit 补跑 {rnd}（{remaining} 分钟）")
        got = played_minutes(out)
        total_played += got
        lost = "LOGIN_LOST" in out or code == 2
        print(f"[{now()}] 补跑第 {rnd} 轮：+{got} 分钟，累计 {total_played} 分钟，退出码 {code}", flush=True)

    # 问答因登录失效没拿到题目 → 重新登录后补跑一次
    if not qa_done and not guard_login_fail:
        if login_ok():
            code, out = run_stream([sys.executable, "-u", "qa_all.py", "--ask", "0",
                                    "--max", str(args.max), "--max-answers", "3"], "问答补跑")
            qa_done = "拿到 0 条题目" not in out and "[qa_all] 结束，退出码 0" in out
            print(f"[{now()}] 问答补跑：{'完成' if qa_done else '未完成'}", flush=True)

    final_ok = login_ok("（收尾复核）") if not guard_login_fail else False
    verdict = ("OK" if (total_played >= args.minutes - 1 and final_ok)
               else "LOGIN_FAIL" if guard_login_fail or not final_ok else "SHORT")
    print(f"[{now()}] GUARD_SUMMARY 播放 {total_played}/{args.minutes} 分钟；"
          f"问答 {'完成' if qa_done else '未完成'}；登录 {'有效' if final_ok else '失效'}；"
          f"耗时 {int(time.time() - t0)}s", flush=True)
    print(f"GUARD_RESULT={verdict}", flush=True)
    return 0 if verdict == "OK" else 2


if __name__ == "__main__":
    sys.exit(main())
