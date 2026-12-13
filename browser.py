import os
from pathlib import Path

from playwright.sync_api import sync_playwright

# 无头运行时的通用启动参数
LAUNCH_ARGS = [
    # 去掉 navigator.webdriver 等自动化标记
    "--disable-blink-features=AutomationControlled",
    # 智慧树是国内站点，浏览器直连，避免继承失效代理
    "--no-proxy-server",
    # 标签页层静音：页面里 video.muted 仍是 false，播放器「静音检测」看不出来
    "--mute-audio",
    # 无头没有用户手势，不放开策略视频不会自动播放
    "--autoplay-policy=no-user-gesture-required",
]


def build_ua(browser, channel):
    """无头内核的默认 UA 会带 Headless 字样，这里换成本机常规浏览器 UA。"""
    ver = browser.version
    base = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/%s Safari/537.36" % ver)
    if channel == "msedge":
        return base + " Edg/%s" % ver
    if channel == "chrome":
        return base
    return base


class Browser:
    """Playwright 封装：启动、登录态持久化（cookies 复用，避免重复扫码）。

    默认使用 Playwright 自带 Chromium、无头运行，不弹窗口、不占用用户日常浏览器。
    channel 留空即用内置内核；填 msedge / chrome 时才驱动系统浏览器（登录扫码时更接近真实环境）。
    """

    def __init__(self, state_dir="state", headless=True, channel=None):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.state_dir / "storage_state.json"
        self.headless = headless
        self.channel = channel or None
        self.pw = None
        self.browser = None
        self.context = None

    def start(self):
        # 智慧树是国内站点，浏览器直连：清掉继承的代理环境变量
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
            os.environ.pop(k, None)
        self.pw = sync_playwright().start()
        launch_kwargs = {"headless": self.headless, "args": list(LAUNCH_ARGS)}
        if self.channel:
            launch_kwargs["channel"] = self.channel
        self.browser = self.pw.chromium.launch(**launch_kwargs)
        ctx_kwargs = dict(
            viewport={"width": 1280, "height": 800},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=build_ua(self.browser, self.channel),
        )
        if self.state_file.exists():
            ctx_kwargs["storage_state"] = str(self.state_file)
        self.context = self.browser.new_context(**ctx_kwargs)
        return self.context

    def save_state(self):
        if self.context:
            self.context.storage_state(path=str(self.state_file))

    def close(self):
        for obj in (self.context, self.browser):
            if obj:
                try:
                    obj.close()
                except Exception:
                    pass
        if self.pw:
            self.pw.stop()
