"""智慧树每日任务可视化控制台（可选 UI）——进度看板 + 扫码登录面板。

本地起一个只监听 127.0.0.1 的小服务，用 Edge/Chrome 应用窗口（或默认浏览器）
打开网页版控制台，实时显示：

  1. 登录态：轻量探测本地会话是否有效（只用 cookie 请求报告页，不启动浏览器；空闲时每 5 秒校验一次）；
     失效时在页面里点「扫码登录」，二维码直接画在页面里并每 200 秒自动换码，页面每 5 秒刷新二维码、
     login_qr3 每 5 秒校验登录态，扫码成功后写入 state/login_status.json，页面显示「登录态已注册 · 时间」；
  2. 今日任务：播放分钟 / 作答上限 / 发布提问数可调，一键启动 daily_all.py，
     实时显示已播分钟、视频进度、提问与作答结果；
  3. 实时日志：滚动显示 daily_all.py 的输出（同时落盘 run_ui_*.log）。

用法：
    python3 progress_ui.py                 # 打开控制台（手动点按钮）
    python3 progress_ui.py --autostart     # 打开并自动开始今日任务（登录失效则先等扫码）
    python3 progress_ui.py --no-open       # 只起服务，不弹窗（调试）
    python3 daily_all.py --ui              # 等价于 progress_ui.py --autostart
"""
import argparse
import copy
import json
import os
import re
import signal
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin, urlparse

BASE = Path(__file__).resolve().parent
STATE_DIR = BASE / "state"
QR_PNG = STATE_DIR / "qr_now.png"
LOGIN_STATUS = STATE_DIR / "login_status.json"
STORAGE_STATE = STATE_DIR / "storage_state.json"
LOGIN_CHECK_INTERVAL = 5.0   # 登录态/扫码结果校验间隔（秒）
QR_RELOAD_MS = 5000          # 页面刷新二维码图片间隔（毫秒）
REPORT_URL = ("https://stuonline.zhihuishu.com/stuonline/stuLearnReportNew/index"
              "?recruitId=465795&courseId=1000010112")
LOGIN_GATE_HOSTS = ("passport.zhihuishu.com", "login.zhihuishu.com")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


# --------------------------------------------------------------------------
# 登录态轻量探测：按域过滤 cookie 直接请求报告页，被 302 到登录域即失效
# --------------------------------------------------------------------------
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _cookie_header_for(url, cookies):
    """只带与目标域匹配的 cookie（更精确 domain 优先），避免请求头过大被网关 400。"""
    host = urlparse(url).hostname or ""
    best = {}
    for c in cookies:
        dom = (c.get("domain") or "").lstrip(".").lower()
        if not dom or not (host == dom or host.endswith("." + dom)):
            continue
        prev = best.get(c.get("name"))
        if prev is None or len(dom) > len((prev.get("domain") or "").lstrip(".")):
            best[c.get("name")] = c
    return "; ".join("%s=%s" % (k, c.get("value", "")) for k, c in best.items())


def probe_login_http():
    """返回 (ok, note)。只读，不启动浏览器。"""
    try:
        st = json.loads(STORAGE_STATE.read_text(encoding="utf-8"))
    except Exception as e:
        return False, "读取 storage_state 失败: %s" % str(e)[:50]
    cookies = st.get("cookies") or []
    if not cookies:
        return False, "storage_state 中没有 cookie"
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl.create_default_context()), _NoRedirect)
    url, hops, code, body = REPORT_URL, 0, None, b""
    while hops < 8:
        host = urlparse(url).hostname or ""
        if host in LOGIN_GATE_HOSTS or host.startswith(("passport.", "login.")):
            return False, "被重定向到登录页（%s）" % host
        req = urllib.request.Request(url, headers={
            "Cookie": _cookie_header_for(url, cookies),
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "zh-CN,zh;q=0.9",
        })
        try:
            r = opener.open(req, timeout=20)
            code = r.status
            loc = r.headers.get("Location")
            body = r.read(300000) if 200 <= code < 300 else b""
        except urllib.error.HTTPError as e:
            code = e.code
            loc = e.headers.get("Location")
            body = b"" if loc else e.read(200000)
        except Exception as e:
            return False, "网络异常: %s" % str(e)[:60]
        if loc and code is not None and 300 <= code < 400:
            url = urljoin(url, loc)
            hops += 1
            continue
        break
    text = body.decode("utf-8", "ignore")
    if "学习习惯" in text or "我的分数明细" in text:
        return True, "报告页可读"
    if code and code >= 400:
        return False, "报告页返回 HTTP %s" % code
    return False, "报告页内容异常（未见学习报告）"


# --------------------------------------------------------------------------
# 日志解析：把 daily_all.py 的输出翻译成进度指标
# --------------------------------------------------------------------------
def _new_task(minutes, qa_max, qa_ask, log_name):
    return {
        "state": "idle", "exit": None, "minutes": minutes, "qa_max": qa_max, "qa_ask": qa_ask,
        "started_at": None, "ended_at": None, "log": log_name, "tail": [], "login_lost": False,
        "habit": {"played": 0, "target": minutes, "cur": 0, "dur": 0, "speed": "1.0",
                  "popups": 0, "phase": "等待开始", "final": False, "exit": None, "note": ""},
        "qa": {"phase": "等待开始", "ask_plan": 0, "ask_ok": 0, "ask_verified": False,
               "questions": 0, "candidates": 0, "answers": [], "done_ok": 0, "recip": 0,
               "exit": None, "note": ""},
    }


def apply_line(t, line):
    h, q = t["habit"], t["qa"]
    m = re.search(r"已播\s*(\d+)\s*分钟，进度\s*(\d+)/(\d+)", line)
    if m:
        h["played"] = max(h["played"], int(m.group(1)))
        h["cur"], h["dur"] = int(m.group(2)), int(m.group(3))
        h["phase"] = "播放中"
        return
    m = re.search(r"播放已启动，进度\s*(\d+)/(\d+)，倍速\s*([\d.]+)", line)
    if m:
        h["cur"], h["dur"], h["speed"] = int(m.group(1)), int(m.group(2)), m.group(3)
        h["phase"] = "播放中"
        return
    m = re.search(r"本次实际播放\s*(\d+)\s*分钟（目标\s*(\d+)）", line)
    if m:
        h["played"], h["target"] = int(m.group(1)), int(m.group(2))
        h["final"], h["phase"] = True, "播放完成"
        return
    if "拖回开头" in line:
        h["phase"] = "定位到视频开头"
        return
    if "检测到暂停，已重新播放" in line:
        h["note"] = "检测到站点暂停，已自动恢复播放"
        return
    if "弹题已处理" in line:
        h["popups"] += 1
        return
    if "检测到登录失效" in line or "LOGIN_LOST" in line:
        t["login_lost"] = True
        h["note"] = "登录失效，播放中断，需重新扫码后补跑"
        return

    m = re.search(r"本次拟提问\s*(\d+)\s*条", line)
    if m:
        q["ask_plan"], q["phase"] = int(m.group(1)), "发布提问"
        return
    if "结果: 已发布" in line:
        q["ask_ok"] += 1
        return
    m = re.search(r"我的提问校验:\s*(\d+)/(\d+)\s*条已出现", line)
    if m:
        q["ask_verified"] = m.group(1) == m.group(2)
        return
    if "qa_daily.py" in line and "[qa_all]" in line:
        q["phase"] = "准备作答"
        return
    m = re.search(r"拿到\s*(\d+)\s*条题目", line)
    if m:
        q["questions"], q["phase"] = int(m.group(1)), "筛选可答题目"
        return
    m = re.search(r"可答候选\s*(\d+)\s*条", line)
    if m:
        q["candidates"], q["phase"] = int(m.group(1)), "作答中"
        return
    m = re.search(r"回答\s*(\d+)\s*首次失败", line)
    if m:
        q["note"] = "作答 %s 首次失败，重载页面后重试" % m.group(1)
        return
    m = re.search(r"回答\s*(\d+)\s*->\s*(成功|失败)", line)
    if m:
        q["answers"].append({"id": m.group(1), "ok": m.group(2) == "成功"})
        q["note"] = ""
        return
    m = re.search(r"完成：新回答\s*(\d+)\s*条，互惠\s*(\d+)\s*条", line)
    if m:
        q["done_ok"], q["recip"], q["phase"] = int(m.group(1)), int(m.group(2)), "问答完成"
        return
    if "登录态已过期" in line or "请先运行 python3 qa_login.py" in line:
        q["note"] = "门户登录态过期，问答未执行"
        return
    m = re.search(r"\[qa_all\] 结束，退出码\s*(\d+)", line)
    if m:
        q["exit"] = int(m.group(1))
        return
    m = re.search(r"habit 退出码\s*(\d+)", line)
    if m:
        h["exit"] = int(m.group(1))
        return


# --------------------------------------------------------------------------
# 控制器：管理登录进程与任务进程（子线程读取输出，线程安全的状态快照）
# --------------------------------------------------------------------------
class Controller:
    def __init__(self):
        self.lock = threading.RLock()
        self.probe = {"ok": None, "note": "检测中…", "at": None, "running": False}
        self.login = {"proc_state": "idle", "detail": "", "lines": [], "started_at": None}
        self.login_proc = None
        self.task = _new_task(25, 3, 2, "")
        self.task_proc = None
        self._log_fh = None
        self.pending_autostart = None
        self._stop = threading.Event()

    def start_monitor(self):
        """后台每 LOGIN_CHECK_INTERVAL 秒校验一次登录态（空闲/未在扫码/无任务时）。"""
        threading.Thread(target=self._monitor_worker, daemon=True).start()

    def _monitor_worker(self):
        while not self._stop.wait(LOGIN_CHECK_INTERVAL):
            with self.lock:
                if self.login["proc_state"] in ("starting", "qr_waiting"):
                    continue  # 扫码阶段由 login_qr3 每 5 秒校验
                if self.probe.get("running"):
                    continue
                if self.task_proc and self.task_proc.poll() is None:
                    continue  # 任务运行期间掉线由日志判定，不叠加 HTTP 探测
            self.probe_async()

    # ---- 登录态探测 ----
    def probe_async(self):
        with self.lock:
            if self.probe.get("running"):
                return
            self.probe["running"] = True
        threading.Thread(target=self._probe_worker, daemon=True).start()

    def _probe_worker(self):
        ok, note = probe_login_http()
        pending = None
        with self.lock:
            self.probe = {"ok": ok, "note": note, "at": time.strftime("%H:%M:%S"), "running": False}
            if ok and self.pending_autostart and not (self.task_proc and self.task_proc.poll() is None):
                pending = self.pending_autostart
                self.pending_autostart = None
        if pending:
            self.start_task(pending["minutes"], pending["qa_max"], pending["qa_ask"])

    def registered_at(self):
        try:
            d = json.loads(LOGIN_STATUS.read_text(encoding="utf-8"))
            return d.get("at") if d.get("ok") else None
        except Exception:
            return None

    # ---- 扫码登录 ----
    def start_login(self):
        with self.lock:
            if self.login_proc and self.login_proc.poll() is None:
                return {"ok": True, "note": "登录进程已在运行"}
            self.login.update(proc_state="starting", detail="正在打开登录页并生成二维码…",
                              lines=[], started_at=time.time())
            try:
                self.login_proc = subprocess.Popen(
                    [sys.executable, "-u", "login_qr3.py", "--wait", "600",
                     "--refresh", "200", "--poll", str(int(LOGIN_CHECK_INTERVAL))],
                    cwd=str(BASE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, bufsize=1, start_new_session=True)
            except Exception as e:
                self.login.update(proc_state="failed", detail="启动登录进程失败: %s" % str(e)[:60])
                return {"ok": False, "error": str(e)[:80]}
            proc = self.login_proc
        threading.Thread(target=self._read_login, args=(proc,), daemon=True).start()
        return {"ok": True}

    def cancel_login(self):
        with self.lock:
            proc = self.login_proc
            if not proc or proc.poll() is not None:
                return {"ok": True, "note": "当前没有等待中的登录"}
            self.login["proc_state"] = "cancelled"
            self.login["detail"] = "已取消本次扫码等待"
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        return {"ok": True}

    def _read_login(self, proc):
        try:
            for raw in proc.stdout:
                line = (raw or "").strip()
                if not line:
                    continue
                with self.lock:
                    self.login["lines"] = (self.login["lines"] + [line])[-40:]
                    if "二维码已保存" in line:
                        self.login["proc_state"] = "qr_waiting"
                        self.login["detail"] = "等待扫码（登录态每 5 秒校验一次，二维码每 200 秒换码）"
                    elif "刷新二维码" in line:
                        self.login["detail"] = "已刷新二维码：" + line[:40]
                    elif "检测到登录成功" in line:
                        self.login["detail"] = "检测到登录成功，正在校验课程页与报告页…"
                    elif "校验结果" in line:
                        self.login["detail"] = "校验：" + line[:60]
                    elif "LOGIN_OK" in line:
                        self.login["proc_state"] = "ok"
                        self.login["detail"] = "登录成功，登录态已注册"
                    elif "LOGIN_TIMEOUT" in line:
                        self.login["proc_state"] = "timeout"
                        self.login["detail"] = "等待扫码超时，请重新点击扫码登录"
                    elif "VERIFY_FAIL" in line:
                        self.login["proc_state"] = "failed"
                        self.login["detail"] = "登录后校验未通过，请重试"
        except Exception:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        with self.lock:
            if self.login["proc_state"] in ("starting", "qr_waiting"):
                self.login["proc_state"] = "failed"
                self.login["detail"] = "登录进程已退出，请重试"
            ok = self.login["proc_state"] == "ok"
            self.login_proc = None
        self.probe_async()
        if ok:
            self.probe_async()

    # ---- 今日任务 ----
    def start_task(self, minutes=25, qa_max=3, qa_ask=2):
        with self.lock:
            if self.task_proc and self.task_proc.poll() is None:
                return {"ok": False, "error": "任务已在运行中"}
            minutes = max(1, min(int(minutes), 240))
            qa_max = max(0, min(int(qa_max), 20))
            qa_ask = max(0, min(int(qa_ask), 10))
            log_name = "run_ui_%s.log" % time.strftime("%Y%m%d_%H%M%S")
            logpath = BASE / log_name
            try:
                self._log_fh = open(logpath, "w", encoding="utf-8")
            except Exception as e:
                return {"ok": False, "error": "无法创建日志: %s" % str(e)[:60]}
            t = _new_task(minutes, qa_max, qa_ask, log_name)
            t["state"] = "running"
            t["started_at"] = time.time()
            self.task = t
            try:
                self.task_proc = subprocess.Popen(
                    [sys.executable, "-u", "daily_all.py", "--habit-minutes", str(minutes),
                     "--qa-max", str(qa_max), "--qa-ask", str(qa_ask)],
                    cwd=str(BASE), stdout=self._log_fh, stderr=subprocess.STDOUT,
                    text=True, start_new_session=True)
            except Exception as e:
                t["state"], t["ended_at"] = "failed", time.time()
                return {"ok": False, "error": "启动任务失败: %s" % str(e)[:60]}
            proc = self.task_proc
        threading.Thread(target=self._watch_task, args=(proc, t, logpath), daemon=True).start()
        return {"ok": True}

    def stop_task(self):
        with self.lock:
            proc = self.task_proc
            if not proc or proc.poll() is not None:
                return {"ok": True, "note": "当前没有运行中的任务"}
            self.task["state"] = "stopped"
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        for _ in range(20):
            if proc.poll() is not None:
                break
            time.sleep(0.25)
        if proc.poll() is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                pass
        with self.lock:
            self.task["ended_at"] = time.time()
        self.probe_async()
        return {"ok": True}

    def _watch_task(self, proc, t, logpath):
        pos = 0
        while True:
            time.sleep(0.35)
            chunk = ""
            try:
                with open(logpath, "r", encoding="utf-8", errors="ignore") as f:
                    f.seek(pos)
                    chunk = f.read()
                    pos = f.tell()
            except FileNotFoundError:
                pass
            if chunk:
                lines = chunk.splitlines()
                with self.lock:
                    for line in lines:
                        if not line.strip():
                            continue
                        apply_line(t, line)
                        t["tail"].append(line)
                    t["tail"] = t["tail"][-300:]
            if proc.poll() is not None:
                try:
                    with open(logpath, "r", encoding="utf-8", errors="ignore") as f:
                        f.seek(pos)
                        rest = f.read().splitlines()
                    with self.lock:
                        for line in rest:
                            if line.strip():
                                apply_line(t, line)
                                t["tail"].append(line)
                        t["tail"] = t["tail"][-300:]
                except Exception:
                    pass
                with self.lock:
                    t["exit"] = proc.returncode
                    t["ended_at"] = time.time()
                    if t["state"] == "running":
                        t["state"] = "done" if proc.returncode == 0 else "failed"
                    self.task_proc = None
                    try:
                        if self._log_fh:
                            self._log_fh.close()
                    except Exception:
                        pass
                self.probe_async()
                break

    # ---- 快照 ----
    def snapshot(self):
        now = time.time()
        with self.lock:
            t = copy.deepcopy(self.task)
            if t["state"] == "running" and t["started_at"]:
                t["elapsed"] = int(now - t["started_at"])
            elif t["started_at"] and t["ended_at"]:
                t["elapsed"] = int(t["ended_at"] - t["started_at"])
            else:
                t["elapsed"] = 0
            lp = self.login["proc_state"]
            probe = dict(self.probe)
            login = {
                "proc_state": lp,
                "detail": self.login["detail"],
                "elapsed": int(now - self.login["started_at"])
                if self.login.get("started_at") and lp in ("starting", "qr_waiting") else 0,
                "lines": self.login["lines"][-6:],
            }
            qr_exists = QR_PNG.exists()
            qr_mtime = QR_PNG.stat().st_mtime if qr_exists else 0
        login["probe"] = probe
        login["registered_at"] = self.registered_at()
        login["qr"] = {"exists": qr_exists, "mtime": qr_mtime,
                       "age": int(now - qr_mtime) if qr_exists else None}
        if lp in ("starting", "qr_waiting"):
            login["overall"] = "waiting"
        elif probe.get("ok") is True:
            login["overall"] = "ok"
        elif probe.get("ok") is False:
            login["overall"] = "expired"
        else:
            login["overall"] = "unknown"
        return {"now": now, "login": login, "task": t}

    def shutdown(self):
        self._stop.set()
        self.cancel_login()


# --------------------------------------------------------------------------
# HTTP 服务
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "ZhsUI/1.0"

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        path = urlparse(self.path).path
        ctrl = self.server.ctrl
        if path == "/":
            self._send(200, HTML.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/state":
            self._send(200, json.dumps(ctrl.snapshot(), ensure_ascii=False).encode("utf-8"))
        elif path == "/qr.png":
            try:
                self._send(200, QR_PNG.read_bytes(), "image/png")
            except Exception:
                self._send(404, b"no qr", "text/plain; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self):
        ctrl = self.server.ctrl
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            data = {}
        path = urlparse(self.path).path
        try:
            if path == "/api/login/start":
                res = ctrl.start_login()
            elif path == "/api/login/cancel":
                res = ctrl.cancel_login()
            elif path == "/api/probe":
                ctrl.probe_async()
                res = {"ok": True}
            elif path == "/api/task/start":
                res = ctrl.start_task(int(data.get("minutes", 25)),
                                      int(data.get("qa_max", 3)),
                                      int(data.get("qa_ask", 2)))
            elif path == "/api/task/stop":
                res = ctrl.stop_task()
            else:
                res = {"ok": False, "error": "unknown endpoint"}
        except Exception as e:
            res = {"ok": False, "error": str(e)[:100]}
        self._send(200, json.dumps(res, ensure_ascii=False).encode("utf-8"))


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>每日任务控制台</title>
<style>
  :root {
    --bg: #eef2f8; --card: #ffffff; --ink: #0f172a; --muted: #64748b;
    --line: #e2e8f0; --primary: #2563eb; --ok: #16a34a; --warn: #d97706; --bad: #dc2626;
  }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  body { margin: 0; background: var(--bg); color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; }
  .app { max-width: 1080px; margin: 0 auto; padding: 22px 20px 30px; }
  .top { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
  .brand { display: flex; align-items: center; gap: 12px; }
  .logo { width: 42px; height: 42px; border-radius: 12px; background: linear-gradient(135deg, #2563eb, #4f46e5);
    color: #fff; display: flex; align-items: center; justify-content: center; font-size: 20px; font-weight: 700; }
  h1 { font-size: 20px; margin: 0; letter-spacing: .3px; }
  .brand p { margin: 2px 0 0; font-size: 12.5px; color: var(--muted); }
  .pills { display: flex; gap: 8px; flex-wrap: wrap; }
  .pill { font-size: 12.5px; padding: 5px 12px; border-radius: 999px; background: #fff; border: 1px solid var(--line);
    color: var(--muted); white-space: nowrap; }
  .pill.ok { color: #166534; background: #dcfce7; border-color: #bbf7d0; }
  .pill.warn { color: #92400e; background: #fef3c7; border-color: #fde68a; }
  .pill.bad { color: #991b1b; background: #fee2e2; border-color: #fecaca; }
  .grid { display: grid; grid-template-columns: 340px 1fr; gap: 16px; align-items: start; }
  @media (max-width: 860px) { .grid { grid-template-columns: 1fr; } }
  .card { background: var(--card); border-radius: 18px; padding: 18px 20px;
    box-shadow: 0 8px 28px rgba(15, 23, 42, .06); border: 1px solid rgba(226, 232, 240, .7); }
  .card-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
  .card-head h2 { font-size: 15px; margin: 0; font-weight: 650; }
  .badge { font-size: 12px; padding: 3px 10px; border-radius: 999px; background: #eef2f7; color: var(--muted); }
  .badge.ok { background: #dcfce7; color: #166534; }
  .badge.warn { background: #fef3c7; color: #92400e; }
  .badge.bad { background: #fee2e2; color: #991b1b; }
  .badge.muted { background: #eef2f7; color: var(--muted); }
  .desc { font-size: 13px; color: var(--ink); margin: 4px 0 12px; line-height: 1.55; min-height: 20px; }
  .qrwrap { display: flex; justify-content: center; margin: 6px 0 14px; }
  .qrbox { width: 232px; height: 232px; border-radius: 16px; border: 1px solid var(--line);
    background: #f8fafc; display: flex; align-items: center; justify-content: center; overflow: hidden; }
  .qrbox img { width: 216px; height: 216px; image-rendering: pixelated; display: block; }
  .qrph { color: var(--muted); font-size: 13px; text-align: center; padding: 0 18px; line-height: 1.6; }
  .qrph .mark { width: 64px; height: 64px; border-radius: 50%; margin: 0 auto 10px; display: flex;
    align-items: center; justify-content: center; font-size: 30px; font-weight: 700; }
  .qrph.okmark .mark { background: #dcfce7; color: var(--ok); }
  .qrph.badmark .mark { background: #fee2e2; color: var(--bad); }
  .qrph.mutemark .mark { background: #e2e8f0; color: var(--muted); }
  .row { display: flex; gap: 8px; flex-wrap: wrap; }
  .btn { border: 1px solid transparent; border-radius: 10px; padding: 9px 14px; font-size: 13.5px;
    cursor: pointer; font-weight: 550; transition: filter .15s; }
  .btn:hover { filter: brightness(.96); }
  .btn:disabled { opacity: .55; cursor: default; }
  .btn.primary { background: var(--primary); color: #fff; }
  .btn.ghost { background: #fff; border-color: var(--line); color: var(--ink); }
  .hint { font-size: 12px; color: var(--muted); margin: 12px 0 0; line-height: 1.6; }
  .controls { display: flex; gap: 10px; flex-wrap: wrap; align-items: flex-end; margin-bottom: 14px; }
  .controls label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
  .controls input { width: 86px; padding: 8px 10px; border-radius: 10px; border: 1px solid var(--line);
    font-size: 14px; color: var(--ink); background: #fbfdff; }
  .stats { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  @media (max-width: 640px) { .stats { grid-template-columns: 1fr; } }
  .stat { border: 1px solid var(--line); border-radius: 14px; padding: 14px 16px; background: #fbfdff; }
  .stat-top { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 8px; }
  .stat .k { font-size: 12.5px; color: var(--muted); }
  .stat .v b { font-size: 26px; font-weight: 700; letter-spacing: .3px; }
  .stat .v small { color: var(--muted); font-size: 12.5px; }
  .bar { height: 9px; background: #e8eef6; border-radius: 999px; overflow: hidden; margin: 6px 0 8px; }
  .bar i { display: block; height: 100%; width: 0; border-radius: 999px;
    background: linear-gradient(90deg, #3b82f6, #6366f1); transition: width .5s ease; }
  .sub { font-size: 12.5px; color: var(--muted); line-height: 1.55; min-height: 18px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 2px 0 6px; }
  .chip { font-size: 12px; padding: 3px 9px; border-radius: 8px; background: #eef2f7; color: var(--muted); }
  .chip.ok { background: #dcfce7; color: #166534; }
  .chip.bad { background: #fee2e2; color: #991b1b; }
  .chip.warn { background: #fef3c7; color: #92400e; }
  .meta { margin-top: 12px; font-size: 12px; color: var(--muted); }
  .logs { margin-top: 16px; }
  .logs .file { font-size: 12px; color: var(--muted); font-family: ui-monospace, Menlo, Consolas, monospace; }
  #log { margin: 0; background: #0f172a; color: #e2e8f0; border-radius: 12px; padding: 14px 16px;
    font: 12px/1.65 ui-monospace, Menlo, Consolas, "PingFang SC", monospace;
    height: 230px; overflow-y: auto; white-space: pre-wrap; word-break: break-all; }
  footer { margin-top: 14px; text-align: center; font-size: 12px; color: var(--muted); }
  .offline { position: fixed; left: 50%; bottom: 20px; transform: translateX(-50%);
    background: #991b1b; color: #fff; padding: 8px 16px; border-radius: 999px; font-size: 13px; }
</style>
</head>
<body>
<div class="app">
  <div class="top">
    <div class="brand">
      <div class="logo">智</div>
      <div>
        <h1>每日任务控制台</h1>
        <p>规律学习 25 分钟 + 课程问答互动 · 可选可视化面板</p>
      </div>
    </div>
    <div class="pills">
      <span id="pillLogin" class="pill">登录态 检测中</span>
      <span id="pillTask" class="pill">任务 空闲</span>
    </div>
  </div>

  <div class="grid">
    <section class="card login">
      <div class="card-head"><h2>登录态</h2><span id="loginBadge" class="badge muted">检测中</span></div>
      <p class="desc" id="loginDesc">正在校验本地会话…</p>
      <div class="qrwrap">
        <div class="qrbox">
          <img id="qr" alt="登录二维码" hidden>
          <div class="qrph mutemark" id="qrph"><div class="mark">·</div><div id="qrphText">正在校验本地会话</div></div>
        </div>
      </div>
      <div class="row">
        <button id="btnLogin" class="btn primary">扫码登录</button>
        <button id="btnProbe" class="btn ghost">重新检测</button>
        <button id="btnCancelLogin" class="btn ghost" hidden>取消等待</button>
      </div>
      <p class="hint" id="loginHint">扫码成功后会自动写入 state/qa_state.json 与 state/storage_state.json。</p>
    </section>

    <section class="card task">
      <div class="card-head"><h2>今日任务</h2><span id="taskBadge" class="badge muted">空闲</span></div>
      <div class="controls">
        <label>播放分钟<input id="inMin" type="number" min="1" max="120" value="25"></label>
        <label>作答上限<input id="inMax" type="number" min="0" max="10" value="3"></label>
        <label>发布提问<input id="inAsk" type="number" min="0" max="5" value="2"></label>
        <button id="btnStart" class="btn primary">开始今日任务</button>
        <button id="btnStop" class="btn ghost" hidden>停止</button>
      </div>
      <div class="stats">
        <div class="stat">
          <div class="stat-top"><span class="k">课程播放</span>
            <span class="v"><b id="played">0</b><small> / <span id="target">25</span> 分钟</small></span></div>
          <div class="bar"><i id="playBar"></i></div>
          <div class="sub" id="playSub">等待开始 · 1.0 倍速，播完自动重播</div>
        </div>
        <div class="stat">
          <div class="stat-top"><span class="k">课程问答</span>
            <span class="v"><b id="ansOk">0</b><small> 条有效回答</small></span></div>
          <div class="chips" id="askChips"></div>
          <div class="chips" id="ansChips"></div>
          <div class="sub" id="qaSub">等待开始</div>
        </div>
      </div>
      <div class="meta" id="taskMeta">尚未开始</div>
    </section>
  </div>

  <section class="card logs">
    <div class="card-head"><h2>实时日志</h2><span class="file" id="logFile">—</span></div>
    <pre id="log">尚无日志：点击「开始今日任务」后，这里实时滚动输出。</pre>
  </section>

  <footer>登录态与二维码每 5 秒校验/刷新 · 任务进度每 1.5 秒自动刷新 · 停止服务请在终端按 Ctrl+C</footer>
</div>
<div class="offline" id="offline" hidden>与本地服务连接中断，请确认 progress_ui.py 仍在运行</div>

<script>
const $ = (id) => document.getElementById(id);

function fmtDur(s) {
  s = Math.max(0, Math.floor(s || 0));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}

function chip(text, cls) {
  const el = document.createElement("span");
  el.className = "chip " + cls;
  el.textContent = text;
  return el;
}

let lastQrReload = 0;

function render(s) {
  const L = s.login, T = s.task;

  // ---------- 登录区 ----------
  const lMap = { ok: ["已注册", "ok"], expired: ["已失效", "bad"], waiting: ["等待扫码", "warn"], unknown: ["检测中", "muted"] };
  const lv = lMap[L.overall] || lMap.unknown;
  $("loginBadge").textContent = lv[0];
  $("loginBadge").className = "badge " + lv[1];
  $("pillLogin").textContent = "登录态 " + lv[0];
  $("pillLogin").className = "pill " + lv[1];

  const qr = $("qr"), ph = $("qrph"), phText = $("qrphText");
  let desc = "", hint = "";
  if (L.overall === "ok") {
    desc = "登录态已注册" + (L.registered_at ? " · " + L.registered_at : "") + "（" + (L.probe.note || "会话有效") + "）";
    hint = "会话有效，可直接开始今日任务；过期时在这里重新点「扫码登录」即可续期。";
    qr.hidden = true; ph.hidden = false;
    ph.className = "qrph okmark";
    ph.querySelector(".mark").textContent = "✓";
    phText.textContent = "登录态有效，无需扫码";
  } else if (L.overall === "waiting") {
    desc = (L.detail || "正在生成二维码…") + (L.elapsed ? " · 已等待 " + L.elapsed + "s" : "");
    hint = "用「知到」APP 扫码；二维码约 5 分钟失效，等待期间每 200 秒自动换码，页面每 5 秒刷新二维码并校验登录态。扫码成功后会自动开始任务（如为自动模式）。";
    if (L.qr.exists) {
      qr.hidden = false; ph.hidden = true;
      if (Date.now() - lastQrReload > 5000) {
        lastQrReload = Date.now();
        qr.src = "/qr.png?t=" + Date.now();
      }
    } else {
      qr.hidden = true; ph.hidden = false;
      ph.className = "qrph mutemark";
      $("qrph").querySelector(".mark").textContent = "…";
      phText.textContent = "正在生成二维码，请稍候";
    }
  } else if (L.overall === "expired") {
    desc = "登录态已失效（" + (L.probe.note || "会话过期") + "）" + (L.registered_at ? " · 上次注册 " + L.registered_at : "");
    hint = "点击「扫码登录」，二维码会显示在这里；扫码成功后自动续期。";
    qr.hidden = true; ph.hidden = false;
    ph.className = "qrph badmark";
    $("qrph").querySelector(".mark").textContent = "!";
    phText.textContent = "会话已过期，需要扫码登录";
  } else {
    desc = "正在探测登录态…";
    hint = "只需本地 cookie 请求报告页，约 1-3 秒出结果。";
    qr.hidden = true; ph.hidden = false;
    ph.className = "qrph mutemark";
    $("qrph").querySelector(".mark").textContent = "…";
    phText.textContent = "检测中";
  }
  $("loginDesc").textContent = desc;
  $("loginHint").textContent = hint;
  const waiting = L.overall === "waiting";
  $("btnCancelLogin").hidden = !waiting;
  $("btnLogin").disabled = waiting;
  $("btnLogin").textContent = waiting ? "等待扫码中…" : (L.overall === "ok" ? "重新扫码登录" : "扫码登录");

  // ---------- 任务区 ----------
  const tMap = { idle: ["空闲", "muted"], running: ["运行中", "warn"], done: ["已完成", "ok"], failed: ["失败", "bad"], stopped: ["已停止", "muted"] };
  const tv = tMap[T.state] || tMap.idle;
  $("taskBadge").textContent = tv[0];
  $("taskBadge").className = "badge " + tv[1];
  $("pillTask").textContent = "任务 " + tv[0];
  $("pillTask").className = "pill " + tv[1];

  const H = T.habit, Q = T.qa;
  const target = H.target || T.minutes || 25;
  $("played").textContent = H.played;
  $("target").textContent = target;
  $("playBar").style.width = Math.min(100, (H.played / Math.max(1, target)) * 100) + "%";

  let ps = H.phase || "等待开始";
  if (H.dur) ps += " · 视频进度 " + H.cur + "/" + H.dur;
  ps += " · " + (H.speed || "1.0") + " 倍速";
  if (H.popups) ps += " · 已过弹题 " + H.popups + " 次";
  if (H.note) ps += " · " + H.note;
  $("playSub").textContent = ps;

  const ansOk = Q.answers.filter(a => a.ok).length;
  $("ansOk").textContent = ansOk;

  const askWrap = $("askChips"); askWrap.innerHTML = "";
  const plan = Math.max(Q.ask_plan || 0, Q.ask_ok || 0, (T.state === "idle" ? 0 : (T.qa_ask || 0)));
  for (let i = 0; i < plan; i++) {
    if (i < Q.ask_ok) askWrap.appendChild(chip("提问 " + (i + 1) + " 已发布", "ok"));
    else askWrap.appendChild(chip("提问 " + (i + 1) + " 待发布", "muted"));
  }
  if (!plan && T.state !== "idle") askWrap.appendChild(chip("本次不发布提问", "muted"));

  const ansWrap = $("ansChips"); ansWrap.innerHTML = "";
  Q.answers.forEach(a => ansWrap.appendChild(chip("作答 " + a.id + (a.ok ? " 成功" : " 失败"), a.ok ? "ok" : "bad")));
  if (!Q.answers.length && T.state === "running") ansWrap.appendChild(chip("等待作答", "muted"));
  if (Q.note && T.state === "running" && !Q.answers.length) ansWrap.appendChild(chip(Q.note, "warn"));

  let qs = Q.phase || "等待开始";
  if (Q.questions) qs += " · 题库 " + Q.questions + " 条";
  if (Q.candidates) qs += " · 可答候选 " + Q.candidates + " 条";
  if (Q.done_ok || Q.recip) qs += " · 本轮答成 " + Q.done_ok + " 条 / 互惠 " + Q.recip + " 条";
  $("qaSub").textContent = qs;

  let meta = ["已耗时 " + fmtDur(T.elapsed)];
  if (T.exit !== null && T.exit !== undefined) meta.push("退出码 " + T.exit);
  if (T.log) meta.push("日志 " + T.log);
  $("taskMeta").textContent = meta.join(" · ");
  $("logFile").textContent = T.log || "—";

  $("btnStart").disabled = T.state === "running";
  $("btnStop").hidden = T.state !== "running";

  // ---------- 日志 ----------
  const pre = $("log");
  const atBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 60;
  const text = (T.tail || []).join("\n") || "尚无日志：点击「开始今日任务」后，这里实时滚动输出。";
  if (pre.textContent !== text) pre.textContent = text;
  if (atBottom) pre.scrollTop = pre.scrollHeight;
}

async function tick() {
  try {
    const r = await fetch("/api/state", { cache: "no-store" });
    render(await r.json());
    $("offline").hidden = true;
  } catch (e) {
    $("offline").hidden = false;
  }
}

async function post(path, body) {
  try {
    const r = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    });
    const j = await r.json();
    if (j && j.ok === false && j.error) alert(j.error);
    tick();
  } catch (e) {
    $("offline").hidden = false;
  }
}

$("btnLogin").onclick = () => post("/api/login/start");
$("btnCancelLogin").onclick = () => post("/api/login/cancel");
$("btnProbe").onclick = () => post("/api/probe");
$("btnStart").onclick = () => post("/api/task/start", {
  minutes: parseInt($("inMin").value || "25", 10),
  qa_max: parseInt($("inMax").value || "3", 10),
  qa_ask: parseInt($("inAsk").value || "2", 10)
});
$("btnStop").onclick = () => { if (confirm("确认停止当前任务？")) post("/api/task/stop"); };

tick();
setInterval(tick, 1500);
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------
def open_window(url, no_open=False):
    """优先用 Edge/Chrome 应用窗口弹出（无地址栏，像独立小应用），否则退回默认浏览器。"""
    if no_open:
        return "none"
    for app in ("/Applications/Microsoft Edge.app", "/Applications/Google Chrome.app"):
        if os.path.exists(app):
            subprocess.Popen(["open", "-na", app, "--args", "--app=" + url,
                              "--window-size=1180,960"])
            return app
    subprocess.Popen(["open", url])
    return "default-browser"


def main():
    ap = argparse.ArgumentParser(description="智慧树每日任务可视化控制台（登录二维码 + 实时进度）")
    ap.add_argument("--minutes", type=int, default=25, help="播放分钟数（默认 25）")
    ap.add_argument("--max", dest="qamax", type=int, default=3, help="作答上限（默认 3）")
    ap.add_argument("--ask", type=int, default=2, help="发布提问条数（默认 2）")
    ap.add_argument("--port", type=int, default=0, help="监听端口，0=随机空闲端口")
    ap.add_argument("--autostart", action="store_true",
                    help="打开后自动开始今日任务；若登录失效则先等扫码，登录成功后自动开始")
    ap.add_argument("--no-open", action="store_true", help="只启动本地服务，不弹窗")
    args = ap.parse_args()

    ctrl = Controller()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    srv.ctrl = ctrl
    port = srv.server_address[1]
    url = "http://127.0.0.1:%d/" % port
    print("[ui] 控制台地址: %s" % url, flush=True)

    if args.autostart:
        ctrl.pending_autostart = {"minutes": args.minutes, "qa_max": args.qamax, "qa_ask": args.ask}
        print("[ui] 自动开始模式：登录有效将直接开始 %d 分钟播放 / 最多 %d 条作答 / %d 条提问；"
              "登录失效则等待页面扫码后自动开始" % (args.minutes, args.qamax, args.ask), flush=True)
    ctrl.start_monitor()
    ctrl.probe_async()
    opened = open_window(url, args.no_open)
    if opened != "none":
        print("[ui] 打开方式: %s" % opened, flush=True)
    print("[ui] 服务运行中，按 Ctrl+C 结束", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[ui] 已退出", flush=True)
    finally:
        ctrl.shutdown()
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
