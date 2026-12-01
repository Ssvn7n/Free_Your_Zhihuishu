import os
from pathlib import Path

from playwright.sync_api import sync_playwright


class Browser:
    """Playwright 封装：启动、登录态持久化（cookies 复用，避免重复扫码）。"""

    def __init__(self, state_dir="state", headless=False, channel=None):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.state_dir / "storage_state.json"
        self.headless = headless
        self.channel = channel
        self.pw = None
        self.browser = None
        self.context = None

    def start(self):
        # 智慧树是国内站点，浏览器直连：清掉继承的代理环境变量
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
            os.environ.pop(k, None)
        self.pw = sync_playwright().start()
        launch_kwargs = {
            "headless": self.headless,
            # --no-proxy-server：智慧树是国内站点，浏览器直连，避免继承失效代理报 ERR_PROXY_CONNECTION_FAILED
            "args": ["--disable-blink-features=AutomationControlled", "--no-proxy-server",
                     # 标签页层静音：页面里 video.muted 仍是 false，播放器"静音检测"看不出来
                     "--mute-audio"],
        }
        if self.channel:
            launch_kwargs["channel"] = self.channel
        self.browser = self.pw.chromium.launch(**launch_kwargs)
        ctx_kwargs = dict(
            viewport={"width": 1280, "height": 800},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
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
