# zhs-auto 核心刷课逻辑
# 作者: Ssvn7n  |  仓库: https://github.com/Ssvn7n/zhs-auto
# 协议: CC BY-NC-SA 4.0（非商业使用，禁止倒卖）
import random
import re
import time

from logger import setup_logger


def _clean_html(s):
    if not s:
        return ""
    return re.sub(r"<[^>]+>", "", s).strip()


def _parse_duration(dur):
    """'HH:MM:SS' -> 秒"""
    parts = dur.split(":")
    parts = [int(x) for x in parts]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


class Commander:
    """核心刷课：打开课程 -> 遍历未完成视频 -> 播放/倍速/静音 -> 自动答弹题。"""

    COURSE_URL = "https://studyvideoh5.zhihuishu.com/stuStudy?recruitAndCourseId={}"

    def __init__(self, page, recruit_and_course_id, speed=1.25, log=None,
                 wait_timeout=1200, check_interval=3, start=None, limit=None):
        self.page = page
        self.rid = recruit_and_course_id
        self.speed = speed
        self.log = log or setup_logger()
        self.wait_timeout = wait_timeout
        self.check_interval = check_interval
        self.start = start
        self.limit = limit
        self.exam_questions = []
        self.exam_points = []
        self.answered = False
        self._exam_retry = 0
        self._exam_deadline = 0

    @staticmethod
    def _chapter_key(ch):
        """章节号 '1.10' -> (1, 10)，用于排序比较。"""
        try:
            a, b = str(ch).split(".")[:2]
            return (int(a), int(b))
        except Exception:
            return (0, 0)

    # ---------- 弹题 ----------
    def _hook_exam(self):
        """监听 lessonPopupExam 响应，解析题目结构（选项顺序 + 正确项）。

        注意：不能用 route 拦截返回空题目——实测弹题是进度上报的前置条件，
        跳过弹题会导致该视频进度不落库。
        """
        def on_response(resp):
            u = resp.url
            # 弹题触发点（明文响应）：提前知道什么时候会弹题，到点精确等待
            if "loadVideoPointerInfo" in u:
                try:
                    pts = ((resp.json().get("data") or {}).get("questionPoint")) or []
                except Exception:
                    return
                if pts:
                    self.exam_points = sorted(
                        [int(p.get("timeSec") or 0) for p in pts if p.get("timeSec") is not None])
                    self.log.info("本视频弹题触发点: %s 秒", self.exam_points)
                return
            if "lessonPopupExam" not in u:
                return
            try:
                body = resp.json()
            except Exception:
                return
            qs = (body.get("data") or {}).get("lessonTestQuestionUseInterfaceDtos") or []
            if not qs:
                return
            questions = []
            for q in qs:
                tq = q.get("testQuestion") or {}
                opts = []
                for o in tq.get("questionOptions") or []:
                    opts.append({
                        "id": str(o.get("id")),
                        "sort": o.get("sort"),
                        "content": _clean_html(o.get("content")),
                        "correct": str(o.get("result")) == "1",
                    })
                questions.append({
                    "id": str(tq.get("questionId") or ""),
                    "name": _clean_html(tq.get("name")),
                    "type": (tq.get("questionType") or {}).get("name", ""),
                    "options": opts,
                })
            if questions:
                self.exam_questions = questions
                self.answered = False
                self._exam_retry = 0
                self._exam_deadline = time.time() + 120
                names = [o["content"] for q in questions for o in q["options"] if o["correct"]]
                self.log.info("弹题 %d 题，正确项(%d): %s",
                              len(questions), len(names), " / ".join(n[:24] for n in names))
        self.page.on("response", on_response)

    # ---------- 弹题（在播放器 iframe 内，需跨 frame 查找）----------
    # ---------- 弹题（以题干定位可见弹窗，跨 frame）----------
    def _exam_keys(self):
        """用于定位弹窗的线索：题干前 16 字 + 首个正确选项前 12 字。"""
        qname = next((q.get("name") for q in self.exam_questions if q.get("name")), "")
        opt = ""
        for q in self.exam_questions:
            for o in q["options"]:
                if o["correct"]:
                    opt = o["content"]
                    break
            if opt:
                break
        return (qname[:16] if qname else ""), (opt[:12] if opt else "")

    def _find_exam_dialog(self):
        """返回 (frame, 定位用的文本)。优先用题干，其次正确选项，最后"提交"。"""
        qkey, okey = self._exam_keys()
        cands = [k for k in (qkey, okey, "提交") if k]
        for f in self.page.frames:
            for key in cands:
                try:
                    loc = f.get_by_text(key, exact=False)
                    n = min(loc.count(), 4)
                except Exception:
                    continue
                for i in range(n):
                    try:
                        if loc.nth(i).is_visible():
                            return f, key
                    except Exception:
                        continue
        return None, qkey

    def _click_in_frame(self, frame, text, exact=False):
        """在 frame 内按文本找元素并真实点击（Playwright click = 可信输入）。"""
        key = text[:12] if len(text) > 12 else text
        try:
            loc = frame.get_by_text(key, exact=exact)
            n = min(loc.count(), 6)
        except Exception:
            return False
        for i in range(n):
            el = loc.nth(i)
            try:
                if not el.is_visible():
                    continue
                el.click(timeout=2500)
                return True
            except Exception:
                try:
                    el.click(timeout=1200, force=True)
                    return True
                except Exception:
                    continue
        return False

    def _checked_in_frame(self, frame):
        try:
            return frame.evaluate(
                "() => document.querySelectorAll('.is-checked,input:checked').length")
        except Exception:
            return 0

    def _exam_alive(self, frame, key):
        """弹窗是否还在：用题干/选项/提交任一文本是否可见来判断。"""
        qkey, okey = self._exam_keys()
        for k in (key, qkey, okey, "提交"):
            if not k:
                continue
            try:
                loc = frame.get_by_text(k, exact=False)
                for i in range(min(loc.count(), 4)):
                    if loc.nth(i).is_visible():
                        return True
            except Exception:
                continue
        return False

    def _dump_visible_buttons(self, frame):
        """失败时打印弹窗里可见的按钮文字，便于定位真实文案。"""
        try:
            texts = frame.evaluate(r"""() => {
              const out = [];
              document.querySelectorAll('button,[class*=btn],[class*=Btn],.el-button').forEach(el => {
                if (el.offsetParent === null) return;
                const t = (el.innerText || '').trim().replace(/\s+/g, ' ');
                if (!t || t.length > 20) return;
                const r = el.getBoundingClientRect();
                if (r.width < 20 || r.height < 14) return;
                out.push(t);
              });
              return Array.from(new Set(out)).slice(0, 20);
            }""")
            if texts:
                self.log.warning("弹窗可见按钮: %s", " | ".join(texts))
        except Exception:
            pass

    def _mouse_click_text(self, frame, text, exact=True):
        """按文本定位后，用真实鼠标点它的行/元素中心（绕过 actionability 拦截）。"""
        try:
            loc = frame.get_by_text(text, exact=exact)
            n = min(loc.count(), 4)
        except Exception:
            return False
        for i in range(n):
            el = loc.nth(i)
            try:
                if not el.is_visible():
                    continue
                box = el.bounding_box()
                if not box:
                    continue
                self.page.mouse.click(box["x"] + box["width"] / 2,
                                      box["y"] + box["height"] / 2)
                return True
            except Exception:
                continue
        return False

    def _mouse_click_selector(self, frame, selector):
        """按选择器找可见元素，用真实鼠标点中心。"""
        try:
            loc = frame.locator(selector)
            n = min(loc.count(), 5)
        except Exception:
            return False
        for i in range(n):
            el = loc.nth(i)
            try:
                if not el.is_visible():
                    continue
                box = el.bounding_box()
                if not box or box["width"] < 6 or box["height"] < 6:
                    continue
                self.page.mouse.click(box["x"] + box["width"] / 2,
                                      box["y"] + box["height"] / 2)
                return True
            except Exception:
                continue
        return False

    def _close_exam_popup(self, frame, key):
        """提交后关窗：文字按钮 → 关闭图标 → ESC，全部用真实鼠标点击。"""
        for attempt in range(7):
            if not self._exam_alive(frame, key):
                return True
            done = False
            for txt in ("确定", "知道了", "关闭", "继续学习", "继续观看", "完成", "返回课程"):
                if self._mouse_click_text(frame, txt, exact=True):
                    done = True
                    break
            if not done:
                for sel in (".el-dialog__headerbtn", "[class*='close']", "[class*='Close']",
                            ".el-icon-close", "[class*='btn']"):
                    if self._mouse_click_selector(frame, sel):
                        done = True
                        break
            if not done or attempt >= 4:
                try:
                    self.page.keyboard.press("Escape")
                except Exception:
                    pass
            time.sleep(0.9)
        still = self._exam_alive(frame, key)
        if still:
            try:
                self.page.screenshot(path="exam_close_fail.png")
            except Exception:
                pass
        return not still

    # ---------- 出题面板（真实结构：ul.topic-list > li.topic-item）----------
    def _find_topic_panel(self):
        """返回含可见 li.topic-item 的 frame，找不到返回 None。"""
        for f in self.page.frames:
            try:
                loc = f.locator("li.topic-item")
                n = min(loc.count(), 3)
                for i in range(n):
                    if loc.nth(i).is_visible():
                        return f
            except Exception:
                continue
        return None

    def _panel_page_index(self, frame):
        """当前题目页码（0 基）：多题会用 el-pagination 分页。"""
        try:
            act = frame.locator(".el-pager li.number.active").first
            if act.count() > 0:
                return max(int((act.inner_text() or "1").strip()) - 1, 0)
        except Exception:
            pass
        return 0

    def _click_row(self, frame, index):
        """点击第 index 个选项行：多种方式依次尝试，直到 DOM 选中态真的变化。"""
        try:
            row = frame.locator("li.topic-item").nth(index)
            if row.count() == 0:
                return False
            try:
                row.scroll_into_view_if_needed()
            except Exception:
                pass
            before = self._rows_state(frame)
            strategies = [
                ("row.click", lambda: row.click(timeout=2500)),
                ("item-topic.click", lambda: row.locator(".item-topic").first.click(timeout=2000)),
                ("letter.click", lambda: row.locator(".topic-option-item").first.click(timeout=2000)),
                ("row.force", lambda: row.click(timeout=1200, force=True)),
                ("mouse", lambda: self._mouse_click_locator(row)),
                ("row.dispatch", lambda: row.dispatch_event("click")),
                ("item-topic.dispatch", lambda: row.locator(".item-topic").first.dispatch_event("click")),
            ]
            for name, fn in strategies:
                try:
                    fn()
                except Exception:
                    continue
                time.sleep(0.5)
                if self._rows_state(frame) != before:
                    self.log.debug("选项 %d 命中方式: %s", index, name)
                    return True
            return False
        except Exception:
            return False

    def _mouse_click_locator(self, loc):
        box = loc.bounding_box()
        if not box:
            return False
        self.page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        return True

    def _rows_state(self, frame):
        """选中态字符串：'1'=已选中。
        实测标志：svg use[href] 由 #iconxuan 变 #iconxuanzhong；.item-topic/.topic-option-item 加 active。
        """
        try:
            return frame.evaluate(
                "() => Array.from(document.querySelectorAll('li.topic-item')).map(el => {"
                "  const u = el.querySelector('use');"
                "  const href = u ? (u.getAttribute('xlink:href') || u.getAttribute('href') || '') : '';"
                "  const act = !!el.querySelector('.item-topic.active, .topic-option-item.active');"
                "  return (href.indexOf('xuanzhong') >= 0 || act) ? '1' : '0';"
                "}).join('')")
        except Exception:
            return ""

    def _selected_indices(self, frame):
        st = self._rows_state(frame)
        return [i for i, c in enumerate(st) if c == "1"]

    def _answer_exam(self):
        """出题面板：点选正确项（按序号）→ 校验选中 → 关闭 → 恢复播放。"""
        if self.answered or not self.exam_questions:
            return False
        if time.time() > self._exam_deadline:
            self.answered = True
            self.log.warning("弹题处理超时（面板未出现），放弃")
            return False

        frame = self._find_topic_panel()
        if frame is not None:
            self._dismiss_exam_blocker(frame)
        if frame is None:
            self._exam_miss = getattr(self, "_exam_miss", 0) + 1
            if self._exam_miss == 12 and not getattr(self, "_exam_probed", False):
                self._exam_probed = True
                self._probe_exam_frames()
            return False  # 面板还没渲染出来，下一轮再试

        try:
            page_idx = self._panel_page_index(frame)
            q = self.exam_questions[min(page_idx, len(self.exam_questions) - 1)]
            rows = frame.locator("li.topic-item")
            n_rows = rows.count()

            # 正确答案在列表中的序号（按 sort 排序后顺序即 DOM 顺序）
            opts = sorted(q["options"], key=lambda o: int(o.get("sort") or 0))
            targets = [i for i, o in enumerate(opts) if o["correct"]]
            targets = [i for i in targets if i < n_rows]

            time.sleep(0.8)  # 等面板可交互
            for i in targets:
                if i in self._selected_indices(frame):
                    continue
                self._click_row(frame, i)
                time.sleep(0.45)
            selected = set(self._selected_indices(frame)) & set(targets)
            clicked = len(selected)
            self.log.info("已选中 %d/%d 个正确项（选中行 %s）",
                          clicked, len(targets), sorted(selected))
            if clicked == 0:
                self._exam_retry += 1
                if self._exam_retry == 1:
                    try:
                        self.page.screenshot(path="exam_click_fail.png")
                        self.log.warning("点选失败，已截图 exam_click_fail.png")
                    except Exception:
                        pass
                if self._exam_retry >= 3:
                    self.answered = True
                    self.log.warning("选项点击一直失败，放弃")
                return False

            time.sleep(0.8)

            # 还有下一页题目：翻页继续答
            if page_idx + 1 < len(self.exam_questions):
                if self._click_next_page(frame):
                    new_idx = self._panel_page_index(frame)
                    if new_idx > page_idx:
                        self.log.info("翻到第 %d 题", new_idx + 1)
                        return self._answer_exam()
                    self.log.warning("翻页未生效（仍在第 %d 题）", page_idx + 1)

            # 关闭面板：没选全时点关闭会被"未作答的弹题不能关闭"拦住 → 补点后重试
            closed = False
            for round_i in range(4):
                if not self._panel_alive(frame):
                    closed = True
                    break
                if round_i > 0:
                    # 只补点还没选中的项，避免把已选中的又点掉
                    cur = set(self._selected_indices(frame))
                    for i in targets:
                        if i in cur:
                            continue
                        self._click_row(frame, i)
                        time.sleep(0.3)
                    selected = set(self._selected_indices(frame)) & set(targets)
                    self.log.info("补点后选中 %d/%d（行 %s）",
                                  len(selected), len(targets), sorted(selected))
                self._mouse_click_text(frame, "关闭", exact=True)
                time.sleep(1.0)
                # 关掉「未作答的弹题不能关闭」提示框
                for t in ("确定", "知道了"):
                    if self._mouse_click_text(frame, t, exact=True):
                        time.sleep(0.4)
                        break
            self.answered = True
            self._exam_retry = 0
            if closed:
                self.log.info("弹题完成并已关窗（本页 %d 个正确项）", clicked)
            else:
                self.log.warning("弹题已作答但面板未关闭")
                try:
                    self.page.screenshot(path="exam_close_fail.png")
                except Exception:
                    pass
                self._dump_visible_buttons(frame)
            self._resume_playback()
            return True
        except Exception as e:
            self.log.debug("弹题作答异常: %s", e)
            return False

    def _dismiss_exam_blocker(self, frame):
        """清掉压在面板上的「未作答的弹题不能关闭」提示框（带遮罩，会挡住所有选项点击）。"""
        try:
            loc = frame.get_by_text("未作答的弹题不能关闭", exact=False)
            if loc.count() == 0 or not loc.first.is_visible():
                return False
        except Exception:
            return False
        self.log.info("检测到「未作答不能关闭」提示，按坐标点它的右上角 X 关掉")
        # 1) 提示框右上角 X（按坐标，最可靠）
        try:
            rect = loc.first.evaluate(
                "e => { let p = e, best = null;"
                "  for (let i = 0; i < 6 && p; i++) {"
                "    const r = p.getBoundingClientRect();"
                "    if (r.width > 150 && r.height > 60 && r.width < 900) {"
                "      best = {x: r.x, y: r.y, w: r.width, h: r.height}; break; }"
                "    p = p.parentElement; }"
                "  return best; }")
            if rect:
                self.page.mouse.click(rect["x"] + rect["w"] - 22, rect["y"] + 20)
                time.sleep(0.7)
                try:
                    if not loc.first.is_visible():
                        return True
                except Exception:
                    return True
        except Exception:
            pass
        # 2) 文字按钮兜底
        for t in ("确定", "知道了"):
            if self._mouse_click_text(frame, t, exact=True):
                time.sleep(0.6)
                break
        # 3) ESC 兜底
        try:
            self.page.keyboard.press("Escape")
        except Exception:
            pass
        time.sleep(0.5)
        return True

    def _panel_alive(self, frame):
        try:
            loc = frame.locator("li.topic-item")
            for i in range(min(loc.count(), 3)):
                if loc.nth(i).is_visible():
                    return True
        except Exception:
            pass
        return False

    def _click_next_page(self, frame):
        """多点选题目：点下一页页码。"""
        try:
            act = frame.locator(".el-pager li.number.active").first
            if act.count() == 0:
                return False
            idx = int((act.inner_text() or "1").strip())
            nxt = frame.locator(".el-pager li.number").nth(idx)  # 下一个页码
            if nxt.count() == 0:
                return False
            box = nxt.bounding_box()
            if not box:
                return False
            self.page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            time.sleep(1.2)
            return True
        except Exception:
            return False


    def _probe_exam_frames(self):
        """抓现场：每个 frame 的 URL / 是否含『提交』/ 是否有题干，写入 exam_probe.json。"""
        info = []
        qname = ""
        for q in self.exam_questions:
            if q.get("name"):
                qname = q["name"]
                break
        key = qname[:12] if qname else ""
        for idx, f in enumerate(self.page.frames):
            item = {"idx": idx, "url": (f.url or "")[:120]}
            try:
                item["has_submit"] = f.get_by_text("提交", exact=False).count()
            except Exception:
                item["has_submit"] = -1
            if key:
                try:
                    item["has_question"] = f.get_by_text(key, exact=False).count()
                except Exception:
                    item["has_question"] = -1
            try:
                item["body_len"] = f.evaluate("() => document.body ? document.body.innerText.length : 0")
            except Exception:
                item["body_len"] = -1
            info.append(item)
        try:
            import json
            with open("exam_probe.json", "w", encoding="utf-8") as fh:
                json.dump({"question": qname, "frames": info}, fh, ensure_ascii=False, indent=2)
            self.log.warning("弹题弹窗定位失败，已写 exam_probe.json（frame 数 %d）", len(info))
        except Exception:
            pass

    def _resume_playback(self):
        """答题完成后确保视频继续播放（先 play()，不动再真实点击播放器）。"""
        for attempt in range(4):
            try:
                self._inject_controls()
            except Exception:
                pass
            if attempt >= 2:
                self._click_player_area()
            time.sleep(1)
            st = self._video_state()
            if st and not st.get("ended"):
                # 检查是否真的在走
                cur1 = st.get("cur") or 0
                time.sleep(1.2)
                st2 = self._video_state()
                if st2 and (st2.get("cur") or 0) > cur1 + 0.2:
                    return True
        self.log.warning("答题后视频未能恢复播放")
        return False

    # ---------- 通用 ----------
    def _click_button(self, text):
        try:
            b = self.page.get_by_text(text, exact=True).first
            if b.is_visible():
                b.click(timeout=1500)
                return True
        except Exception:
            pass
        return False

    def _dismiss_dialogs(self):
        """关闭引导弹窗。有弹题待处理时一律不关任何弹窗，避免误关弹题触发"未答题不能关闭"。"""
        if self.exam_questions and not self.answered:
            return
        # 出题面板打开时，任何"关闭"类点击都会触发「未作答不能关闭」提示并挡住选项
        if self._find_topic_panel() is not None:
            return
        for txt in ["我知道了", "下次再说", "已绑定，不再提示", "暂不", "跳过", "稍后再说"]:
            try:
                b = self.page.get_by_text(txt, exact=True).first
                if b.is_visible():
                    b.click(timeout=1200)
                    time.sleep(0.3)
            except Exception:
                pass
        # 点右上角 X 关闭无按钮弹窗（如"学习进度提醒"），跳过含"提交"的弹题弹窗
        try:
            dialogs = self.page.locator(".el-dialog__wrapper:visible")
            for i in range(dialogs.count()):
                d = dialogs.nth(i)
                try:
                    if "提交" in (d.inner_text() or ""):
                        continue
                    x = d.locator(".el-dialog__headerbtn").first
                    if x.count() > 0 and x.is_visible():
                        x.click(timeout=800)
                        time.sleep(0.3)
                except Exception:
                    continue
        except Exception:
            pass
        # 兜底：关掉 dialog/popup/modal 内的关闭图标（答题回顾面板等）
        for sel in ("[class*='dialog'] [class*='close']",
                    "[class*='popup'] [class*='close']",
                    "[class*='modal'] [class*='close']"):
            try:
                loc = self.page.locator(sel)
                for i in range(min(loc.count(), 3)):
                    el = loc.nth(i)
                    if not el.is_visible():
                        continue
                    box = el.bounding_box()
                    if box and box["width"] > 5:
                        self.page.mouse.click(box["x"] + box["width"] / 2,
                                              box["y"] + box["height"] / 2)
                        time.sleep(0.3)
            except Exception:
                continue

    def _force_close_dialogs(self):
        """强制关闭残留弹窗（ESC + 点击关闭按钮），用于清理挡路的弹题/异常弹窗。"""
        try:
            self.page.keyboard.press("Escape")
        except Exception:
            pass
        time.sleep(0.3)
        try:
            btn = self.page.locator(".el-dialog__headerbtn").first
            if btn.count() > 0 and btn.is_visible():
                btn.click(timeout=1000)
        except Exception:
            pass

    # ---------- 视频控制 ----------
    def _apply_player_settings(self):
        """每个视频只设置一次音量/倍速，不反复 play()——反复 play 会顶掉播放器弹题时的暂停。"""
        for frame in self.page.frames:
            try:
                frame.evaluate(
                    "(rate) => {"
                    "  document.querySelectorAll('video').forEach(v => {"
                    "    v.muted = false; v.playbackRate = rate; });"
                    "}", self.speed)
            except Exception:
                pass

    def _click_player_area(self):
        """真实鼠标点击播放器中部（暂停时点一下即恢复播放）。"""
        for frame in self.page.frames:
            try:
                loc = frame.locator("video").first
                if loc.count() == 0:
                    continue
                box = loc.bounding_box()
                if not box or box["width"] < 100:
                    continue
                self.page.mouse.click(box["x"] + box["width"] / 2,
                                      box["y"] + box["height"] / 2)
                return True
            except Exception:
                continue
        return False

    def _periodic_rate(self):
        """定期补设倍速：播放器自身会重置 playbackRate（UI 会显示 X 1.0）。
        只设速率/音量，不调用 play()，避免顶掉弹题时的暂停。"""
        now = time.time()
        if now - getattr(self, "_last_rate", 0) < 20:
            return
        self._last_rate = now
        for frame in self.page.frames:
            try:
                frame.evaluate(
                    "(rate) => { document.querySelectorAll('video').forEach(v => {"
                    "  v.muted = false; v.playbackRate = rate; }); }", self.speed)
            except Exception:
                pass

    def _periodic_shot(self):
        """每 15 分钟截一张图，便于巡检当前播放/弹题状态。"""
        now = time.time()
        if now - getattr(self, "_last_shot", 0) < 900:
            return
        self._last_shot = now
        try:
            path = "shots/shot_%s.png" % time.strftime("%H%M%S")
            self.page.screenshot(path=path)
            self.log.info("定时截图: %s", path)
        except Exception:
            pass

    def _keep_alive(self):
        """保活：只做真人行为（鼠标移动）；只有长时间暂停才真实点击恢复，避免干扰弹题。"""
        self._periodic_shot()
        self._periodic_rate()
        self._human_activity()
        if self.exam_questions and not self.answered:
            return  # 弹题待答，别干预播放器
        # 出题面板盖在播放器上，此时点"播放器中心"会点到面板（曾误触"关闭"导致未作答提示）
        if self._find_topic_panel() is not None:
            return
        st = self._video_state()
        if not st:
            return
        if st.get("ended"):
            return
        # currentTime 有前进说明在播（paused 可能是读到了隐藏 video），不要点，避免把真视频点暂停
        prev_cur = getattr(self, "_last_cur", None)
        cur = st.get("cur") or 0
        self._last_cur = cur
        advancing = prev_cur is not None and cur > prev_cur + 0.2
        if advancing:
            self._pause_since = None
            return
        if st.get("paused"):
            now = time.time()
            if getattr(self, "_pause_since", None) is None:
                self._pause_since = now
            elif now - self._pause_since > 10:
                self.log.info("视频暂停超过 10 秒，真实点击播放器恢复播放")
                self._click_player_area()
                self._pause_since = None
        else:
            self._pause_since = None

    def _inject_controls(self):
        """兼容旧调用：设置一次播放参数并确保在播。"""
        self._apply_player_settings()
        total = 0
        for frame in self.page.frames:
            try:
                total += frame.evaluate(
                    "(rate) => {"
                    "  const vids = document.querySelectorAll('video');"
                    "  vids.forEach(v => { v.muted = false; v.playbackRate = rate;"
                    "    const p = v.play(); if (p && p.catch) p.catch(() => {}); });"
                    "  return vids.length;"
                    "}", self.speed)
            except Exception:
                pass
        return total

    def _human_activity(self):
        """随机移动鼠标，模拟真人活动，规避不活跃检测。"""
        try:
            self.page.mouse.move(random.randint(200, 1000), random.randint(150, 600))
        except Exception:
            pass

    def _get_video_items(self):
        """从 DOM 解析视频列表，返回 [{index,name,duration,done}]。"""
        return self.page.evaluate(
            "() => {"
            "  const all = document.querySelectorAll('li');"
            "  const out = [];"
            "  for (let i = 0; i < all.length; i++) {"
            "    const t = (all[i].innerText || '').trim();"
            "    const m = t.match(/(\\d+:\\d{2}:\\d{2})/);"
            "    if (!m) continue;"
            "    const prog = all[i].querySelector('.el-progress');"
            "    const fin = all[i].querySelector('b.time_icofinish');"
            "    const pct = prog ? parseInt(prog.getAttribute('aria-valuenow') || '0', 10)"
            "                : (fin ? 100 : 0);"
            "    const lines = t.split('\\n').map(x => x.trim()).filter(Boolean);"
            "    const chapter = lines[0] || '';"
            "    const name = lines.filter(x => !/\\d+:\\d{2}:\\d{2}/.test(x) && !/^\\d+%$/.test(x)).pop() || '';"
            "    out.push({index: i, chapter: chapter, name: name, duration: m[1], done: pct >= 90, pct: pct});"
            "  }"
            "  return out;"
            "}")

    def _click_video(self, index):
        # 用 Playwright 真实输入点击（isTrusted=true），点击前先关掉可能挡路的弹窗
        loc = self.page.locator("li").nth(index)
        try:
            loc.scroll_into_view_if_needed()
        except Exception:
            pass
        for _ in range(3):
            self._dismiss_dialogs()
            try:
                # 点条目左侧（章节号附近）：右下角 AI 助手气泡会盖住条目中心导致点击被拦截
                loc.click(timeout=5000, position={"x": 30, "y": 22})
                return True
            except Exception:
                try:
                    loc.click(timeout=3000, force=True, position={"x": 30, "y": 22})
                    return True
                except Exception:
                    time.sleep(1)
        return False

    def _seek_video(self, ratio):
        """把播放位置拖到 ratio 处（补刷未完成部分时用，播放器默认会从结尾续播）。"""
        ratio = max(0.0, min(ratio, 0.98))
        ok = False
        for frame in self.page.frames:
            try:
                ok = frame.evaluate(
                    "(r) => { let n = 0; document.querySelectorAll('video').forEach(v => {"
                    "  if (v.duration && isFinite(v.duration)) {"
                    "    v.currentTime = Math.max(v.duration * r - 2, 0); n++; } });"
                    "  return n; }", ratio)
            except Exception:
                continue
            if ok:
                break
        time.sleep(1.5)
        return bool(ok)

    def _click_by_chapter(self, chapter):
        """按章节号现取列表再点击；连续点不动则刷新页面再试（清残留弹窗）。"""
        if not chapter:
            return False
        for _ in range(3):
            self._dismiss_dialogs()
            items = self._get_video_items()
            tgt = next((it for it in items if it.get("chapter") == chapter), None)
            if tgt is None:
                time.sleep(1)
                continue
            if self._click_video(tgt["index"]):
                return True
            time.sleep(1)
        # 仍点不动：多半是残留弹窗遮挡，刷新页面清干净再试一次
        self.log.warning("「%s」点击被拦截，刷新页面后重试", chapter)
        self._recover_page()
        items = self._get_video_items()
        tgt = next((it for it in items if it.get("chapter") == chapter), None)
        if tgt and self._click_video(tgt["index"]):
            return True
        return False

    def _try_next_episode_button(self):
        """播完后若页面出现"下一节/继续学习"入口，点它衔接下一节。"""
        for txt in ("下一节", "下一讲", "下一课", "继续学习"):
            try:
                loc = self.page.get_by_text(txt, exact=True).first
                if loc.count() > 0 and loc.is_visible():
                    loc.click(timeout=1500)
                    self.log.info("点击了「%s」进入下一节", txt)
                    return True
            except Exception:
                continue
        return False

    def _video_state(self):
        for frame in self.page.frames:
            try:
                st = frame.evaluate(
                    "() => {"
                    "  let best = null, area = 0;"
                    "  document.querySelectorAll('video').forEach(v => {"
                    "    const r = v.getBoundingClientRect();"
                    "    const a = (r.width || 0) * (r.height || 0);"
                    "    if (a >= area && (r.width > 80)) { area = a; best = v; }"
                    "  });"
                    "  if (!best) return null;"
                    "  return {cur: best.currentTime, dur: best.duration, ended: best.ended,"
                    "          paused: best.paused}; }")
                if st:
                    return st
            except Exception:
                pass
        return None

    def _on_course_page(self):
        """是否还在课程学习页（防止误跳去考试/登录页后继续操作）。"""
        return "studyvideoh5.zhihuishu.com/stuStudy" in self.page.url

    def _recover_page(self):
        """刷新课程页，清理卡住的弹题/弹窗，恢复干净状态。"""
        try:
            self.page.goto(self.COURSE_URL.format(self.rid), wait_until="domcontentloaded")
            time.sleep(6)
            self._dismiss_dialogs()
        except Exception as e:
            self.log.warning("页面恢复失败: %s", e)

    def _refresh_and_read_pct(self, chapter):
        """刷新页面读取真实进度（DOM 百分比是加载时快照，不刷新会一直是旧值）。"""
        try:
            self._recover_page()
            try:
                self.page.wait_for_function(
                    "() => Array.from(document.querySelectorAll('li'))"
                    ".some(li => /\\d+:\\d{2}:\\d{2}/.test(li.innerText || ''))",
                    timeout=20000)
            except Exception:
                pass
            time.sleep(1)
            items = self._get_video_items()
            tgt = next((x for x in items if x.get("chapter") == chapter), None)
            if not tgt:
                return None
            return tgt.get("pct")
        except Exception as e:
            self.log.debug("读取进度失败: %s", e)
            return None

    def _log_progress_snapshot(self):
        """打印一次真实进度快照（用于 15 分钟级别的进度确认）。"""
        try:
            self._recover_page()
            items = self._get_video_items()
            todo = [x for x in items if x.get("pct", 0) < 90]
            self.log.info("进度快照：已完成 %d/%d，未完成 %d 个",
                          len(items) - len(todo), len(items), len(todo))
            for x in todo[:12]:
                self.log.info("    待刷 %s  %d%%", x.get("chapter"), x.get("pct", 0))
        except Exception as e:
            self.log.debug("进度快照失败: %s", e)

    # ---------- 主流程 ----------
    def run(self):
        url = self.COURSE_URL.format(self.rid)
        self.log.info("打开课程: %s", url)
        self._hook_exam()  # 只需挂一次，重复挂会导致日志/解析重复
        self.page.goto(url, wait_until="domcontentloaded")
        # 等待视频列表渲染完成（含时长的 li 出现），比固定 sleep 更可靠
        try:
            self.page.wait_for_function(
                "() => Array.from(document.querySelectorAll('li')).some(li => /\\d+:\\d{2}:\\d{2}/.test(li.innerText || ''))",
                timeout=30000)
        except Exception:
            self.log.warning("等待视频列表超时，尝试继续")
        time.sleep(2)
        self._dismiss_dialogs()
        # 等进度环/完成图标渲染出来，避免把"还没渲染"误判成"已完成"而漏刷
        try:
            self.page.wait_for_function(
                "() => document.querySelectorAll('.el-progress, b.time_icofinish').length >= 20",
                timeout=15000)
        except Exception:
            self.log.warning("进度标记未全部渲染，稍等后继续")
        time.sleep(2)

        items = self._get_video_items()
        self.log.info("共检测到 %d 个视频", len(items))
        todo = [it for it in items if not it["done"]]
        if self.start:
            sk = self._chapter_key(self.start)
            todo = [it for it in todo if self._chapter_key(it.get("chapter", "")) >= sk]
            self.log.info("从章节 %s 开始，待刷 %d 个视频", self.start, len(todo))
        else:
            self.log.info("未完成 %d 个，已完成 %d 个", len(todo), len(items) - len(todo))

        if self.limit:
            todo = todo[:self.limit]
            self.log.info("本次限制刷 %d 个视频", len(todo))

        if not todo:
            self.log.info("没有需要刷的视频，全部完成。")
            return

        for i, it in enumerate(todo):
            self.log.info("[%d/%d] 播放: %s %s（%s）",
                          i + 1, len(todo), it.get("chapter", ""), it["name"], it["duration"])
            self._dismiss_dialogs()
            # 点击前清空上一节的弹题状态（必须在点之前，避免清掉新到达的弹题）
            self._reset_exam_state()
            # 按章节号点击（列表重渲染后索引会变，不能复用旧 index）
            ok = self._click_by_chapter(it.get("chapter"))
            if not ok and it.get("index") is not None:
                ok = self._click_video(it["index"])
            time.sleep(5)
            self._dismiss_dialogs()
            self._inject_controls()
            if not ok:
                self.log.warning("点击视频失败（可能被弹窗拦截），跳过: %s", it["name"])
                continue

            dur = _parse_duration(it["duration"])
            finished = self._watch_until_finish(dur)
            if not finished:
                self.log.warning("未完成，刷新后重试一次: %s", it["name"])
                self._recover_page()
                if self._click_by_chapter(it.get("chapter")):
                    time.sleep(5)
                    self._dismiss_dialogs()
                    self._inject_controls()
                    finished = self._watch_until_finish(dur)
            if finished:
                self.log.info("播放结束: %s", it["name"])
                time.sleep(2)
                # 强制刷新核对真实进度：没刷满就补刷（DOM 百分比只是加载时快照）
                pct = self._refresh_and_read_pct(it.get("chapter"))
                # 0% 多数是列表渲染读数缺失（实测补刷后仍为 0），不做补刷以免白耗一倍时间
                if pct == 0:
                    self.log.warning("进度读数异常（0%%），跳过补刷以免重复消耗: %s", it["chapter"])
                elif pct is not None and pct < 90:
                    # 补刷最多 3 次；某次没有提升就停止，避免死磕
                    for attempt in range(3):
                        if pct is None or pct >= 90:
                            break
                        self.log.warning("进度核对: %s 仅 %s%%，第 %d 次补刷",
                                         it["chapter"], pct, attempt + 1)
                        if not self._click_by_chapter(it.get("chapter")):
                            self.log.warning("补刷点击失败，稍后整体复刷")
                            break
                        time.sleep(4)
                        self._dismiss_dialogs()
                        self._apply_player_settings()
                        # 关键：把进度条拖回未完成位置，否则会从结尾续播、进度加不动
                        self.log.info("补刷：把播放位置拖回 %s%% 处", pct)
                        self._seek_video(pct / 100.0)
                        self._inject_controls()
                        self._watch_until_finish(dur)
                        new_pct = self._refresh_and_read_pct(it.get("chapter"))
                        self.log.info("补刷后 %s 进度: %s%%", it["chapter"], new_pct)
                        if new_pct is None or new_pct <= pct:
                            self.log.warning("补刷无提升（%s%% -> %s%%），停止本次补刷", pct, new_pct)
                            break
                        pct = new_pct
                else:
                    self.log.info("进度核对: %s = %s%%", it["chapter"], pct)
            else:
                self.log.warning("重试仍失败，跳过: %s", it["name"])
            time.sleep(2)

        self.log.info("本轮刷课结束。")

    def _reset_exam_state(self):
        """切换视频前清空弹题状态（注意：不能在视频开始播放后清，否则会丢掉已到达的弹题）。"""
        self.exam_questions = []
        self.exam_points = []
        self.answered = False
        self._exam_retry = 0
        self._exam_deadline = 0
        self._exam_miss = 0
        self._exam_probed = False

    def _watch_until_finish(self, duration_sec):
        target = max(duration_sec - 3, 1)
        # 等待当前视频真正开始播放（currentTime 归零），避免读到上一个视频的 ended 状态导致"秒过"
        # 等待新视频真正开始播放（currentTime 在 1~dur-2 之间，避免读到上一个视频的 ended 导致秒过）
        settle = time.time()
        while time.time() - settle < 40:
            if not self._on_course_page():
                return False
            st = self._video_state()
            if st and st.get("dur") and not st["ended"] and 1 <= st["cur"] < st["dur"] - 2:
                break
            time.sleep(2)

        start = time.time()
        last_cur = -1.0
        stuck = 0
        while time.time() - start < self.wait_timeout:
            if not self._on_course_page():
                self.log.warning("页面离开课程页，尝试等待恢复...")
                for _ in range(3):
                    time.sleep(5)
                    if self._on_course_page():
                        break
                if not self._on_course_page():
                    self.log.warning("页面未恢复，停止当前视频。")
                    return False
            self._answer_exam()
            self._dismiss_dialogs()
            self._keep_alive()
            st = self._video_state()
            if st and (st["ended"] or (st["dur"] and st["cur"] >= target)):
                # 双重确认，避免偶发误读导致"没刷完就跳"
                time.sleep(1)
                st2 = self._video_state()
                if st2 and (st2["ended"] or (st2["dur"] and st2["cur"] >= target)):
                    return True
                continue
            # 卡住检测：currentTime 连续 20 次（约 60 秒）不变，判定卡住
            # 弹题待答时视频本来就是暂停的，不算卡住
            if st and st.get("cur") is not None and not (self.exam_questions and not self.answered):
                if abs(st["cur"] - last_cur) < 0.3:
                    stuck += 1
                else:
                    stuck = 0
                last_cur = st["cur"]
                if stuck >= 20:
                    self.log.warning("视频停滞约 60 秒，判定卡住（可能弹题挡屏）")
                    return False
            time.sleep(self.check_interval)
        return False
