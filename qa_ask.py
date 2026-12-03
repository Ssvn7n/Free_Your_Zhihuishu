"""每日提问：从内置题库挑题发布到课程问答区。

问答分同时看「提问」和「回答」，只答不问拿不满。题库按顺序轮换，
已发过的记录在 state/qa_asked.json，避免重复；同一天重复运行会跳过已发内容。

用法：
    python3 qa_ask.py              # 发 1 条
    python3 qa_ask.py --count 2    # 发 2 条
    python3 qa_ask.py --dry-run    # 只打印下一条要发什么

入口与学生门户一致：onlineweb → 课程卡片「问答」→ 点右下角提问按钮。
"""
import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

import zhs_config
from qa_daily import open_qa

STATE = Path("state/qa_asked.json")

# 与课程知识点相关、以问号结尾、不像标准答案的问题，按章节轮换
BANK = [
    "新时代大学生应该如何把个人理想融入国家和民族的事业？",
    "人生观的核心是什么？它如何影响一个人对人生道路的选择？",
    "为什么说服务人民、奉献社会的人生追求是科学而高尚的？",
    "大学生在面对拜金主义、享乐主义等错误人生观时，应该如何辨别和抵制？",
    "个人理想与社会理想发生冲突时，应当如何取舍？",
    "中国精神包含哪些内容？为什么说爱国主义是民族精神的核心？",
    "新时代爱国主义有哪些具体要求？爱国和爱党、爱社会主义为什么要统一？",
    "大学生如何在实际生活中践行社会主义核心价值观？",
    "道德的本质是什么？为什么说道德主要依靠内心信念和社会舆论来维系？",
    "社会公德、职业道德、家庭美德、个人品德之间是什么关系？",
    "在网络空间中，大学生应当如何遵守网络道德、避免参与网络暴力？",
    "为什么说诚信是大学生立身处世之本？学术不端会带来哪些后果？",
    "法律与道德在维护社会秩序中分别起什么作用？二者如何互补？",
    "宪法在我国法律体系中处于什么地位？大学生应该如何树立宪法意识？",
    "法治思维包括哪些内容？大学生可以通过哪些方式培养法治思维？",
    "法律权利与法律义务是什么关系？为什么说没有无义务的权利？",
    "大学生在兼职或实习中遇到劳动权益受损时，可以通过哪些法律途径维权？",
    "中国特色社会主义法律体系由哪些部分构成？",
    "为什么说党的领导是中国特色社会主义法治之魂？",
    "全面依法治国的基本要求包括哪些内容？它们之间是什么关系？",
    "大学生在日常生活中如何做到尊法学法守法用法？",
    "为什么说理想信念是共产党人精神上的“钙”？对青年学生有什么启示？",
    "个人与社会的关系是什么？为什么说人的本质是一切社会关系的总和？",
    "大学生应该如何看待人生价值？评价人生价值的标准是什么？",
]


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"asked": []}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def pick_questions(count, st):
    used = {x.get("q") for x in st.get("asked", [])}
    rest = [q for q in BANK if q not in used]
    if len(rest) < count:
        # 题库轮完一遍后从头开始，但跳过最近 7 天发过的，避免短期重复
        recent = {x.get("q") for x in st.get("asked", []) if x.get("days_ago", 99) < 7}
        rest += [q for q in BANK if q not in recent]
    return rest[:count]


def _dialog_open(page):
    try:
        return page.evaluate(
            """() => { const d = document.querySelector('.dialog-question');
                       return d ? d.getBoundingClientRect().width > 0 : false; }""")
    except Exception:
        return False


def _messages(page):
    try:
        return [t for t in page.evaluate(
            """() => [...document.querySelectorAll('.el-message, .el-message-box__message, .el-notification__content')]
                .map(e => (e.innerText || '').trim()).filter(Boolean)""") if t]
    except Exception:
        return []


def post_one(page, text):
    """点提问 → 填写 → 发布；返回是否成功关闭弹窗。"""
    try:
        page.locator(".ask-btn").first.click(timeout=6000)
    except Exception:
        page.evaluate("() => { const b = document.querySelector('.ask-btn'); if (b) b.click(); }")
    time.sleep(1.5)
    if not _dialog_open(page):
        print("  提问弹窗未出现", flush=True)
        return False

    ta = page.locator(".dialog-question textarea").first
    ta.click(timeout=4000)
    ta.fill(text)
    time.sleep(0.8)
    page.locator(".dialog-question .up-btn").first.click(timeout=6000)

    for _ in range(12):
        time.sleep(1)
        if not _dialog_open(page):
            msgs = _messages(page)
            if msgs:
                print(f"  页面提示: {' | '.join(msgs)[:100]}", flush=True)
            return True
    print(f"  发布后弹窗未关闭，提示: {_messages(page)}", flush=True)
    return False


def verify(page, texts):
    """在「我的提问」列表里确认刚发的问题出现。"""
    try:
        page.get_by_text("我的提问", exact=True).first.click(timeout=6000)
        time.sleep(5)
        body = page.evaluate("() => document.body.innerText || ''") or ""
        return [t for t in texts if t[:12] in body], body
    except Exception as e:
        print("  校验失败:", str(e)[:60], flush=True)
        return [], ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1, help="本次发布几条")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    st = load_state()
    texts = pick_questions(max(1, args.count), st)
    print(f"本次拟提问 {len(texts)} 条：", flush=True)
    for t in texts:
        print("  -", t, flush=True)
    if args.dry_run or not texts:
        return

    with sync_playwright() as pw:
        channel = zhs_config.load().get("browserChannel") or "msedge"
        b = pw.chromium.launch(channel=channel, headless=True,
                               args=["--disable-blink-features=AutomationControlled",
                                     "--no-proxy-server", "--mute-audio"])
        ctx = b.new_context(storage_state="state/qa_state.json",
                            viewport={"width": 1440, "height": 1000},
                            locale="zh-CN", timezone_id="Asia/Shanghai")
        page = ctx.new_page()
        page = open_qa(page)
        time.sleep(2)

        ok_list = []
        for i, text in enumerate(texts, 1):
            print(f"[{i}/{len(texts)}] 发布: {text}", flush=True)
            ok = post_one(page, text)
            print(f"  结果: {'已发布' if ok else '失败'}", flush=True)
            if ok:
                ok_list.append(text)
                st["asked"].append({"q": text, "date": time.strftime("%Y-%m-%d")})
                save_state(st)
            time.sleep(3)

        if ok_list:
            found, body = verify(page, ok_list)
            print(f"我的提问校验: {len(found)}/{len(ok_list)} 条已出现", flush=True)
            if len(found) < len(ok_list):
                print("  列表片段:", body[:300].replace("\n", " | "), flush=True)

        ctx.storage_state(path="state/qa_state.json")
        b.close()


if __name__ == "__main__":
    main()
