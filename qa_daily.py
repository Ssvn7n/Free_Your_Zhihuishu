"""课程问答每日任务：挑「最新 + 回答少」的问题作答，并对回过我提问的人做互惠回答。

用法：
    python3 qa_daily.py                  # 默认最多答 3 题
    python3 qa_daily.py --max 5
    python3 qa_daily.py --max-answers 3  # 只挑回答数 <= 3 的新问题
    python3 qa_daily.py --dry-run        # 只打印候选，不提交

设计要点：
- 题目列表从页面 Vue 实例读取（接口在自动化环境里抓不到响应体）
- 只答与思政课程知识点匹配的题目，匹配不上就跳过，避免「无效回答」
- 已答过的题目记录在 state/qa_history.json，避免重复
"""
import argparse
import json
import os
import random
import re
import time
from pathlib import Path

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

import zhs_config
from browser import LAUNCH_ARGS, build_ua

STATE = Path("state/qa_history.json")

# 关键词 -> 标准答案（教材表述，按点给分）
RULES = [
    (("人生观的核心",), "人生观的核心是人生目的。人生目的回答“人为什么活着”，决定人生态度的方向和人生价值的评价标准；"
                       "人生态度是人生目的的外在表现，人生价值是人生目的的实现程度。三者相互联系，人生目的处于核心地位。"),
    (("人生观主要", "人生观包括"), "人生观主要包括人生目的、人生态度和人生价值三个方面。人生目的是核心，回答为什么活着；"
                                  "人生态度回答怎样对待生活；人生价值回答怎样的人生才有意义。三者相互联系、相互制约。"),
    (("人生价值", "人生意义"), "评价人生价值要坚持能力有大小与贡献须尽力相统一、物质贡献与精神贡献相统一、完善自身与贡献社会相统一。"
                              "衡量人生价值的标准，最重要的是看一个人是否以自己的劳动和创造为社会和他人作出贡献。"),
    (("个人理想与社会理想", "个人理想和社会理想"), "个人理想与社会理想相互依存、相互制约。社会理想规定个人理想的方向，"
                                                 "个人理想是社会理想的体现和实现基础；只有把个人理想融入社会理想，才能在服务社会中实现自身价值。"),
    (("理想信念", "理想和信念"), "理想信念是人的精神世界的核心，是人生的精神支柱。理想信念对大学生成长成才具有重要意义："
                                "指引人生方向、提供前进动力、提高精神境界；是否确立理想信念，直接影响人能否走好人生之路。"),
    (("爱国主义", "爱国"), "爱国主义是民族精神的核心。新时代爱国主义的本质是坚持爱国和爱党、爱社会主义高度统一；"
                          "要维护祖国统一和民族团结，尊重和传承中华优秀传统文化，立足民族又面向世界。"),
    (("中国精神", "民族精神", "时代精神"), "中国精神就是以爱国主义为核心的民族精神和以改革创新为核心的时代精神。"
                                          "它是凝聚中国力量的精神纽带，是激发创新创造的精神动力，是推进民族复兴的精神支撑。"),
    (("社会主义核心价值观", "核心价值观"), "社会主义核心价值观把国家、社会、公民三个层面的价值要求融为一体。"
                                          "培育和践行它，要勤学、修德、明辨、笃实，把其要求内化为价值准则、外化为自觉行动。"),
    (("社会主义道德建设的核心",), "社会主义道德建设的核心是为人民服务。它体现社会主义道德的本质要求，"
                                 "是区别社会主义道德与私有制社会道德的根本标志；同时以集体主义为原则，倡导公民基本道德规范。"),
    (("道德", "道德观", "道德困境"), "道德是依靠社会舆论、传统习俗和内心信念维系的调整人与人、人与社会、人与自然关系的行为规范的总和。"
                                     "面对道德困境，应坚持集体主义原则，把国家和社会利益放在首位，同时尊重个人的正当利益。"),
    (("法治思维",), "法治思维主要包括法律至上、权力制约、公平正义、权利保障、正当程序五个方面。"
                    "它要求以法律规则作为判断是非的尺度，把权力关进制度笼子，保障公民权利，严格按法定程序办事。"),
    (("全面依法治国", "依法治国"), "全面依法治国要坚持党的领导、人民当家作主、依法治国有机统一；坚持科学立法、严格执法、"
                                   "公正司法、全民守法；建设完备的法律规范体系、高效的法治实施体系、严密的法治监督体系、"
                                   "有力的法治保障体系和完善的党内法规体系。"),
    (("法律权利", "法律义务", "权利和义务"), "法律权利与法律义务相互依存、相互贯通。权利与义务在总量上相等，在功能上互补；"
                                            "没有无义务的权利，也没有无权利的义务，公民既是权利主体也是义务主体。"),
    (("法律与道德", "道德与法律"), "法律与道德同属社会规范，相辅相成。法律是底线，靠国家强制力保障实施；道德是高线，靠舆论和信念维系。"
                                   "国家治理需要法律和道德共同发挥作用，实现法治与德治相结合。"),
    (("新时代", "民族复兴"), "中国特色社会主义进入新时代，意味着近代以来久经磨难的中华民族迎来了从站起来、富起来到强起来的伟大飞跃，"
                             "意味着科学社会主义在二十一世纪的中国焕发出强大生机活力，意味着中国特色社会主义道路、理论、制度、文化不断发展。"),
]


def now():
    return time.strftime("%H:%M:%S")


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"answered": {}, "myQuestions": [], "reciprocated": []}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def pick_answer(title):
    for keys, ans in RULES:
        if any(k in title for k in keys):
            return ans
    return None


def extract_questions(page):
    """从页面任意 Vue 实例里找题目数组。"""
    return page.evaluate("""() => {
      let best = null;
      const seen = new Set();
      document.querySelectorAll('*').forEach(el => {
        const vm = el.__vue__;
        if (!vm || seen.has(vm)) return;
        seen.add(vm);
        const d = vm.$data || {};
        Object.keys(d).forEach(k => {
          const v = d[k];
          if (!Array.isArray(v) || !v.length) return;
          const f = v[0];
          if (!f || typeof f !== 'object') return;
          if (!(f.content || f.title) || !(f.id || f.questionId)) return;
          if (!best || v.length > best.length) best = v;
        });
      });
      return (best || []).map(x => ({
        id: x.questionId || x.id,
        title: (x.content || x.title || '').replace(/<[^>]+>/g, '').trim(),
        answers: x.answerCount ?? x.answerNum ?? 0,
        author: x.userName || x.nickName || x.userNickName || ''
      }));
    }""")


def switch_tab(page, name):
    box = page.evaluate("""(kw) => {
      const els = Array.from(document.querySelectorAll('div,span,li,a'))
        .filter(e => (e.innerText||'').trim() === kw);
      const el = els.map(e => ({e, r: e.getBoundingClientRect()}))
        .filter(o => o.r.width > 20 && o.r.height > 12 && o.r.top < 400)
        .sort((a,b) => a.r.top - b.r.top)[0];
      if (!el) return null;
      return {x: Math.round(el.r.x + el.r.width/2), y: Math.round(el.r.y + el.r.height/2)};
    }""", name)
    if box:
        page.mouse.click(box["x"], box["y"])
        time.sleep(4)
        return True
    return False


def load_my_questions(page):
    """点开「我的提问」列表，返回自己的问题 ID 列表。"""
    box = page.evaluate("""() => {
      const els = Array.from(document.querySelectorAll('*')).filter(e => (e.innerText||'').trim() === '我的提问');
      const el = els.map(e => ({e, r: e.getBoundingClientRect()}))
        .filter(o => o.r.width > 10 && o.r.height > 10)[0];
      return el ? {x: Math.round(el.r.x + el.r.width/2), y: Math.round(el.r.y + el.r.height/2)} : null;
    }""")
    if not box:
        return []
    page.mouse.click(box["x"], box["y"])
    time.sleep(5)
    ids = page.evaluate("""() => {
      let arr = null;
      const seen = new Set();
      document.querySelectorAll('*').forEach(el => {
        const vm = el.__vue__; if (!vm || seen.has(vm)) return; seen.add(vm);
        const d = vm.$data || {};
        Object.keys(d).forEach(k => {
          const v = d[k];
          if (!Array.isArray(v) || !v.length) return;
          const f = v[0];
          if (f && typeof f === 'object' && (f.content || f.title) && (f.id || f.questionId)) arr = v;
        });
      });
      return (arr || []).map(x => String(x.questionId || x.id));
    }""")
    return ids


def answer_one(page, qid, text):
    # 先回空白页，避免上一次发布的遮罩/路由状态影响下一次
    try:
        page.goto("about:blank", timeout=15000)
    except Exception:
        pass
    page.goto(zhs_config.qa_detail_url(qid), wait_until="commit", timeout=60000)
    for _ in range(8):
        time.sleep(2)
        if "问答详情" in (page.evaluate("() => document.body.innerText||''")):
            break
    # 按钮可能因渲染时序缺失，最多重试 3 轮
    for attempt in range(3):
        page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
        time.sleep(2)
        box = page.evaluate("""() => {
          const els = Array.from(document.querySelectorAll('button,div,span,a'))
            .filter(e => (e.innerText||'').trim() === '我来回答');
          const el = els.map(e => ({e, r: e.getBoundingClientRect()}))
            .filter(o => o.r.width > 30 && o.r.height > 14)
            .sort((a,b) => a.r.top - b.r.top)[0];
          if (!el) return null;
          el.e.scrollIntoView({block: 'center'});
          const r = el.e.getBoundingClientRect();
          return {x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2)};
        }""")
        if box:
            page.mouse.click(box["x"], box["y"])
        try:
            page.wait_for_selector("textarea.el-textarea__inner", timeout=8000)
        except Exception:
            # 再滚一次，有些页面的按钮固定在底部，需要滚动后才出现
            page.evaluate("() => window.scrollBy(0, -400)")
            time.sleep(2)
            continue
        try:
            ta = page.locator("textarea.el-textarea__inner").first
            ta.click(timeout=4000)
            ta.fill(text)
            time.sleep(0.8)
            page.get_by_text("立即发布", exact=True).first.click(timeout=5000)
            time.sleep(6)
            return True
        except Exception:
            time.sleep(2)
    return False


def answerers_of(page, qid, my_name):
    """读取我某条提问下的回答者昵称（排除自己）。"""
    page.goto(zhs_config.qa_detail_url(qid), wait_until="domcontentloaded", timeout=60000)
    time.sleep(3)
    for _ in range(8):
        try:
            if "问答详情" in (page.evaluate("() => document.body.innerText||''") or ""):
                break
        except Exception:
            # SPA 路由切换时旧执行上下文可能被销毁，等页面稳定后重试
            pass
        time.sleep(2)
    names = []
    for _ in range(3):
        try:
            names = page.evaluate("""() => Array.from(document.querySelectorAll('[class*=answer-item],[class*=answerItem]'))
                .map(e => (e.innerText||'').trim().split('\\n')[0]).filter(Boolean)""")
            break
        except Exception:
            time.sleep(2)
    return [n for n in names if n and n != my_name]


PORTAL = "https://onlineweb.zhihuishu.com/onlinestuh5"


def open_qa(page):
    """进入问答首页：主路径是学生门户 → 课程卡片「问答」→ qah5。

    qah5 直链会被判未授权、反复 400，故只在门户跳转失败时才退回直链。
    返回实际承载问答页的 page（门户可能开新标签）。
    """
    ctx = page.context
    try:
        page.goto(PORTAL, wait_until="domcontentloaded", timeout=90000)
        time.sleep(6)
        # 门户卡片渲染有延迟，先等「问答」入口出现再点
        try:
            page.wait_for_function("""() => [...document.querySelectorAll('*')].some(e =>
                e.children.length === 0 && ['问答', '课程问答'].includes((e.innerText || '').trim()))""",
                timeout=20000)
        except Exception:
            pass
        if "login.zhihuishu.com" in page.url or "passport.zhihuishu.com" in page.url:
            print(f"[{now()}] 门户登录态已过期，请先运行 python3 qa_login.py", flush=True)
        else:
            # 门户的「问答」挂在 a 标签上，坐标点击在 headless 下不生效，改用 DOM 点击 + 监听 popup
            js_click = """() => {
              const leaf = [...document.querySelectorAll('*')].find(e =>
                e.children.length === 0 && ['问答', '课程问答'].includes((e.innerText || '').trim()));
              if (!leaf) return 'no-leaf';
              let n = leaf;
              for (let i = 0; i < 5 && n; i++) {
                if (n.tagName === 'A' || getComputedStyle(n).cursor === 'pointer') {
                  n.click();
                  return 'clicked-' + n.tagName;
                }
                n = n.parentElement;
              }
              leaf.click();
              return 'clicked-leaf';
            }"""
            clicked = "not-run"
            pop = None
            try:
                with page.expect_popup(timeout=15000) as info:
                    clicked = page.evaluate(js_click)
                pop = info.value
            except Exception as e:
                print(f"[{now()}] popup 未出现: {str(e)[:60]}", flush=True)
            print(f"[{now()}] 门户问答点击: {clicked}", flush=True)
            if pop is not None:
                pop.wait_for_load_state("domcontentloaded", timeout=30000)
                pop.wait_for_timeout(5000)
                print(f"[{now()}] 已从门户进入问答", flush=True)
                return pop
            if "qah5.zhihuishu.com" in page.url:
                time.sleep(4)
                print(f"[{now()}] 已从门户进入问答（同页）", flush=True)
                return page
            print(f"[{now()}] 门户问答按钮无响应", flush=True)
    except Exception as e:
        print(f"[{now()}] 门户跳转异常: {str(e)[:80]}", flush=True)

    # 兜底：直链（部分账号可用）
    print(f"[{now()}] 退回直链入口", flush=True)
    page.goto(zhs_config.qa_url(), wait_until="commit", timeout=60000)
    time.sleep(8)
    return page


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=3, help="本次最多回答几题")
    ap.add_argument("--max-answers", type=int, default=3, help="只挑回答数不超过该值的题目")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = zhs_config.load()
    my_name = cfg.get("myName") or ""
    st = load_state()

    with sync_playwright() as pw:
        channel = zhs_config.load().get("browserChannel") or None
        launch_kwargs = {"headless": True, "args": list(LAUNCH_ARGS)}
        if channel:
            launch_kwargs["channel"] = channel
        b = pw.chromium.launch(**launch_kwargs)
        ctx = b.new_context(storage_state="state/qa_state.json",
                            viewport={"width": 1440, "height": 900},
                            locale="zh-CN", timezone_id="Asia/Shanghai",
                            user_agent=build_ua(b, channel))
        page = ctx.new_page()
        page = open_qa(page)
        time.sleep(2)

        qs = []
        for attempt in range(4):
            switch_tab(page, "最新")
            time.sleep(6)
            qs = extract_questions(page)
            if qs:
                break
            print(f"[{now()}] 列表为空，重试 {attempt + 1}/4", flush=True)
            switch_tab(page, "热门")
            time.sleep(4)

        print(f"[{now()}] 拿到 {len(qs)} 条题目", flush=True)

        # 先读取「我的提问」列表，供互惠回评使用
        if my_name:
            mine = load_my_questions(page)
            if mine:
                merged = list(dict.fromkeys(st.get("myQuestions", []) + mine))
                if merged != st.get("myQuestions"):
                    st["myQuestions"] = merged
                    save_state(st)
                print(f"[{now()}] 我的提问 {len(mine)} 条（累计 {len(st['myQuestions'])}）", flush=True)

        # 记录自己的提问，供互惠回评使用
        if my_name:
            mine = [str(q["id"]) for q in qs if q["author"] == my_name and q["id"]]
            if mine:
                merged = list(dict.fromkeys(st.get("myQuestions", []) + mine))
                if merged != st.get("myQuestions"):
                    st["myQuestions"] = merged
                    save_state(st)
                print(f"[{now()}] 识别到我的提问 {len(mine)} 条", flush=True)

        # 未答过、非本人、回答数少、能匹配答案
        # 单批内同一段答案文本只用一次：避免同批复读被判「重复帖」而无效
        cands = []
        used_text = set()
        for q in qs:
            if not q["id"] or str(q["id"]) in st["answered"]:
                continue
            if my_name and q["author"] == my_name:
                continue
            if q["answers"] > args.max_answers:
                continue
            text = pick_answer(q["title"])
            if not text:
                continue
            if text in used_text:
                continue
            used_text.add(text)
            cands.append((q, text))

        print(f"[{now()}] 可答候选 {len(cands)} 条", flush=True)
        for q, _ in cands[:args.max]:
            print(f"   - {q['id']} 答{q['answers']}  {q['title'][:30]}", flush=True)

        if args.dry_run:
            b.close()
            return

        done = 0
        for q, text in cands[:args.max]:
            ok = answer_one(page, q["id"], text)
            if not ok:
                print(f"[{now()}] 回答 {q['id']} 首次失败，重载页面后重试 1 次", flush=True)
                try:
                    page.reload(wait_until="domcontentloaded", timeout=45000)
                    time.sleep(4)
                except Exception:
                    pass
                ok = answer_one(page, q["id"], text)
            print(f"[{now()}] 回答 {q['id']} -> {'成功' if ok else '失败'}", flush=True)
            if ok:
                st["answered"][str(q["id"])] = time.strftime("%Y-%m-%d %H:%M")
                done += 1
                save_state(st)
            time.sleep(random.randint(12, 30))

        # 互惠：回我提问的人，答一条他提的问题
        recip = 0
        for qid in st.get("myQuestions", []):
            for name in answerers_of(page, qid, my_name):
                if name in st["reciprocated"]:
                    continue
                target = next((x for x in qs if x["author"] == name
                               and str(x["id"]) not in st["answered"]), None)
                if not target:
                    continue
                text = pick_answer(target["title"])
                if not text:
                    continue
                if answer_one(page, target["id"], text):
                    st["answered"][str(target["id"])] = time.strftime("%Y-%m-%d %H:%M")
                    st["reciprocated"].append(name)
                    save_state(st)
                    recip += 1
                    print(f"[{now()}] 互惠回答 {name} 的问题 {target['id']}", flush=True)
                if recip >= 2:
                    break
            if recip >= 2:
                break

        ctx.storage_state(path="state/qa_state.json")
        print(f"[{now()}] 完成：新回答 {done} 条，互惠 {recip} 条", flush=True)
        b.close()


if __name__ == "__main__":
    main()
