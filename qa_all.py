"""问答每日任务：先提问，再作答。

顺序执行而不是并发：同一个 qah5 会话同时开两个页面容易互相打断（SPA 路由切换、
storage_state 竞争）。提问通常只要几十秒，串行等待可接受。

用法：
    python3 qa_all.py                    # 提问 1 条 + 回答 3 条
    python3 qa_all.py --ask 0            # 只回答
    python3 qa_all.py --ask 2 --max 5
"""
import argparse
import subprocess
import sys


def run(script, args):
    cmd = [sys.executable, "-u", script] + args
    print(f"[qa_all] 执行: {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd).returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ask", type=int, default=1, help="本次发布几条提问")
    ap.add_argument("--max", type=int, default=3, help="本次最多回答几题")
    ap.add_argument("--max-answers", type=int, default=3, help="只挑回答数不超过该值的题目")
    args = ap.parse_args()

    codes = []
    if args.ask > 0:
        codes.append(run("qa_ask.py", ["--count", str(args.ask)]))
    codes.append(run("qa_daily.py", ["--max", str(args.max),
                                    "--max-answers", str(args.max_answers)]))

    worst = max(codes) if codes else 0
    print(f"[qa_all] 结束，退出码 {worst}", flush=True)
    return worst


if __name__ == "__main__":
    sys.exit(main())
