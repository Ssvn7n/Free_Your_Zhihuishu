import argparse
import json
from pathlib import Path

from logger import setup_logger

AUTHOR = "Ssvn7n"
REPO = "https://github.com/Ssvn7n/Free_Your_Zhihuishu"


def _print_banner():
    print("=" * 56)
    print("  zhs-auto  智慧树浏览器自动化刷课脚本")
    print(f"  作者: {AUTHOR}")
    print(f"  仓库: {REPO}")
    print("  协议: CC BY-NC-SA 4.0（署名-非商业-相同方式共享）")
    print("  本脚本免费开源，仅供学习研究，请勿倒卖或商用。")
    print("  联系 / 举报倒卖: 请在仓库提 Issue")
    print("=" * 56)


def load_config(path="config.json"):
    p = Path(path)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def build_parser():
    parser = argparse.ArgumentParser(prog="zhs-auto", description="智慧树浏览器自动化刷课脚本")
    sub = parser.add_subparsers(dest="command", required=True)

    p_login = sub.add_parser("login", help="扫码登录并保存登录态")
    p_login.add_argument("--headless", action="store_true", help="无头模式（登录建议有头）")

    p_recon = sub.add_parser("recon", help="侦察：采集课程列表与网络请求")
    p_recon.add_argument("--headless", action="store_true")
    p_recon.add_argument("-o", "--out", default="recon.json")
    p_recon.add_argument("--url", default=None, help="直接打开指定课程/学习页 URL")

    p_run = sub.add_parser("run", help="刷课")
    p_run.add_argument("-c", "--course", required=True, help="课程 recruitAndCourseId")
    p_run.add_argument("-s", "--speed", type=float, default=1.0, help="播放倍速（默认 1.0；平台按真实观看时长折算，倍速越高越难刷满）")
    p_run.add_argument("--start", default=None, help="从指定章节开始（如 1.10）")
    p_run.add_argument("--limit", type=int, default=None, help="本次最多刷几个视频（用于小范围验证）")
    p_run.add_argument("--channel", default=None, help="浏览器内核（msedge/chrome，默认读 config.json 的 browserChannel，缺省 msedge）")
    p_run.add_argument("--headless", action="store_true", help="无头模式")

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    _print_banner()
    cfg = load_config()
    state_dir = cfg.get("state_dir", "state")
    log = setup_logger(level=cfg.get("log_level", "INFO"))

    if args.command == "login":
        from login import qr_login
        qr_login(state_dir=state_dir, headless=args.headless, log=log)
    elif args.command == "recon":
        from recon import run_recon
        run_recon(state_dir=state_dir, headless=args.headless, out=args.out, url=args.url, log=log)
    elif args.command == "run":
        from browser import Browser
        from commander import Commander
        channel = args.channel or cfg.get("browserChannel") or "msedge"
        browser = Browser(state_dir=state_dir, headless=args.headless, channel=channel)
        context = browser.start()
        page = context.new_page()
        cmd = Commander(page, args.course, speed=args.speed, start=args.start,
                        limit=args.limit, log=log)
        try:
            cmd.run()
        finally:
            browser.save_state()
            browser.close()


if __name__ == "__main__":
    main()
