"""每日任务总入口：规律学习播放 + 课程问答作答，两者并发执行。

用法：
    python3 daily_all.py                      # 播放 25 分钟 + 答 3 题
    python3 daily_all.py --habit-minutes 25 --qa-max 3
    python3 daily_all.py --skip-qa            # 只播放
    python3 daily_all.py --skip-habit         # 只做问答

从哪一节开始播放由 config.json 的 habitChapter 决定，也可用 --chapter 临时指定。
两个子任务各自独立进程，任一失败不影响另一个；退出码为两者中最严重的。
"""
import argparse
import subprocess
import sys
import time

SCRIPT_HABIT = "habit_daily.py"
SCRIPT_QA = "qa_all.py"


def spawn(cmd):
    return subprocess.Popen(cmd, stdout=sys.stdout, stderr=subprocess.STDOUT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--habit-minutes", type=int, default=25)
    ap.add_argument("--chapter", default=None,
                    help="起始章节（如 2.1）；不填则读 config.json 的 habitChapter")
    ap.add_argument("--qa-max", type=int, default=3)
    ap.add_argument("--qa-max-answers", type=int, default=3)
    ap.add_argument("--qa-ask", type=int, default=2, help="本次发布几条提问，0 表示只答不问")
    ap.add_argument("--skip-habit", action="store_true")
    ap.add_argument("--skip-qa", action="store_true")
    ap.add_argument("--ui", action="store_true",
                    help="打开可视化控制台（可选）：登录二维码 + 实时进度，自动开始本参数对应的任务")
    args = ap.parse_args()

    if args.ui:
        cmd = [sys.executable, "-u", "progress_ui.py", "--autostart",
               "--minutes", str(args.habit_minutes), "--max", str(args.qa_max),
               "--ask", str(args.qa_ask)]
        print("[daily_all] 通过可视化控制台执行: python3 progress_ui.py --autostart ...", flush=True)
        return subprocess.call(cmd)

    procs = []
    t0 = time.time()

    if not args.skip_habit:
        habit_cmd = [sys.executable, "-u", SCRIPT_HABIT,
                     "--minutes", str(args.habit_minutes)]
        if args.chapter:
            habit_cmd += ["--chapter", args.chapter]
        procs.append(("habit", spawn(habit_cmd)))
    if not args.skip_qa:
        procs.append(("qa", spawn([sys.executable, "-u", SCRIPT_QA,
                                   "--ask", str(args.qa_ask),
                                   "--max", str(args.qa_max),
                                   "--max-answers", str(args.qa_max_answers)])))

    if not procs:
        print("没有需要执行的任务")
        return 0

    codes = {}
    for name, p in procs:
        codes[name] = p.wait()
        print(f"[daily_all] {name} 退出码 {codes[name]}，累计 {int(time.time() - t0)}s", flush=True)

    worst = max(codes.values()) if codes else 0
    print(f"[daily_all] 全部结束，耗时 {int(time.time() - t0)}s，退出码 {worst}", flush=True)
    return worst


if __name__ == "__main__":
    sys.exit(main())
