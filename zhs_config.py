"""统一配置读取：课程与问答参数从 config.json 或环境变量取，不写死在代码里。

优先级：命令行参数 > 环境变量 > config.json
config.json 已被 .gitignore 排除，请参考 config.example.json 自行创建。
"""
import json
import os
from pathlib import Path

_DEFAULTS = {
    "recruitAndCourseId": "",   # 课程学习页 URL 里的 recruitAndCourseId
    "recruitId": "",            # 数字型 recruitId，课程 URL 或接口里可查
    "courseId": "",             # 数字型 courseId，课程 URL 或接口里可查
    "myName": "",               # 自己在问答区显示的昵称，用于识别"我的提问"
    "qaRole": "2",
    "habitChapter": "",         # 每日学习从哪一节开始播放，如 "2.1"；留空则取列表第一个视频
    "browserChannel": "",       # 浏览器内核：留空=内置 Chromium（不打扰日常浏览器）；msedge / chrome
}

_cache = None


def load(path="config.json"):
    global _cache
    if _cache is not None:
        return _cache
    cfg = dict(_DEFAULTS)
    p = Path(path)
    if p.exists():
        try:
            cfg.update(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    # 环境变量覆盖
    for key in _DEFAULTS:
        env = os.environ.get("ZHS_" + key.upper())
        if env:
            cfg[key] = env
    _cache = cfg
    return cfg


def require(*keys):
    cfg = load()
    missing = [k for k in keys if not cfg.get(k)]
    if missing:
        raise SystemExit(
            "缺少配置项: %s\n请在 config.json 中补齐（参考 config.example.json），"
            "或设置环境变量 ZHS_<大写键名>。" % ", ".join(missing))
    return cfg


def course_url():
    cfg = require("recruitAndCourseId")
    return ("https://studyvideoh5.zhihuishu.com/stuStudy?recruitAndCourseId="
            + cfg["recruitAndCourseId"])


def qa_url():
    """问答首页。带 fromUrl=2：与从课程页「课程问答」入口跳转一致，直链容易被判未授权。"""
    cfg = require("courseId", "recruitId")
    return ("https://qah5.zhihuishu.com/qa.html#/web/home/%s?role=%s&recruitId=%s&fromUrl=2"
            % (cfg["courseId"], cfg.get("qaRole", "2"), cfg["recruitId"]))


def qa_detail_url(question_id):
    cfg = require("courseId", "recruitId")
    return ("https://qah5.zhihuishu.com/qa.html#/web/questionDetail/%s/%s?recruitId=%s&role=%s"
            % (cfg["courseId"], question_id, cfg["recruitId"], cfg.get("qaRole", "2")))
