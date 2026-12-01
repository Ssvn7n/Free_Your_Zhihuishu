"""每日任务总入口：规律学习播放 + 课程问答作答，两者并发执行。

用法：
    python3 daily_all.py                      # 播放 25 分钟 + 答 3 题
    python3 daily_all.py --habit-minutes 25 --qa-max 3
    python3 daily_all.py --skip-qa            # 只播放
    python3 daily_all.py --skip-habit         # 只做问答

两个子任务各自独立进程，任一失败不影响另一个；退出码为两者中最严重的。
"""
import argparse
import subprocess
import sys
import time

SCRIPT_HABIT = "habit_daily.py"
SCRIPT_QA = "qa_daily.py"


def spawn(cmd):
    return subprocess.Popen(cmd, stdout=sys.stdout, stderr=subprocess.STDOUT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--habit-minutes", type=int, default=25)
    ap.add_argument("--chapter", default="6.14")
    ap.add_argument("--qa-max", type=int, default=3)
    ap.add_argument("--qa-max-answers", type=int, default=3)
    ap.add_argument("--skip-habit", action="store_true")
    ap.add_argument("--skip-qa", action="store_true")
    args = ap.parse_args()

    procs = []
    t0 = time.time()

    if not args.skip_habit:
        procs.append(("habit", spawn([sys.executable, "-u", SCRIPT_HABIT,
                                      "--minutes", str(args.habit_minutes),
                                      "--chapter", args.chapter])))
    if not args.skip_qa:
        procs.append(("qa", spawn([sys.executable, "-u", SCRIPT_QA,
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
