import subprocess
import time
from pathlib import Path

from browser import Browser
from logger import setup_logger

LOGIN_URL = "https://passport.zhihuishu.com/"


def qr_login(state_dir="state", headless=False, timeout=180, log=None):
    """扫码登录：截图二维码 -> 等待用户扫码 -> 检测跳转成功 -> 持久化登录态。"""
    log = log or setup_logger()
    browser = Browser(state_dir=state_dir, headless=headless)
    context = browser.start()
    page = context.new_page()

    state = Path(state_dir)
    state.mkdir(parents=True, exist_ok=True)
    qr_path = state / "qrcode.png"

    log.info("打开登录页 %s", LOGIN_URL)
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
    time.sleep(3)

    # 默认停在「账号登录」标签，切到「扫码」标签
    try:
        page.get_by_text("扫码", exact=True).first.click(timeout=5000)
        log.info("已切换到「扫码」登录标签")
        time.sleep(3)
    except Exception as e:
        log.warning("未找到「扫码」标签（%s），保持当前页面。", e)

    page.screenshot(path=str(qr_path), full_page=False)
    log.info("二维码已截图: %s", qr_path)
    # macOS 上自动打开二维码图片，方便扫码
    try:
        subprocess.Popen(["open", str(qr_path)])
    except Exception:
        pass
    log.info("请用「知到」App 扫码（如需微信扫码，点页面顶部「通过微信登录」）。")

    # 轮询检测登录成功：URL 离开登录域名即视为跳转到学生端
    login_hosts = ("passport.zhihuishu.com", "login.zhihuishu.com")
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            url = page.url
        except Exception:
            url = ""
        if url and not any(h in url for h in login_hosts):
            log.info("登录成功，跳转到: %s", url)
            break
        time.sleep(2)
    else:
        log.warning("等待扫码超时（%ss），可能尚未登录成功。", timeout)

    # 等待登录态稳定后保存
    time.sleep(2)
    browser.save_state()
    log.info("登录态已保存到 %s", browser.state_file)
    log.info("当前页面: %s", page.url)
    return browser
