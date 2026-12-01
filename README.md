# zhs-auto

[![License: CC BY-NC-SA 4.0](https://img.shields.io/badge/License-CC%20BY--NC--SA%204.0-lightgrey.svg)](https://creativecommons.org/licenses/by-nc-sa/4.0/)

智慧树 / 知到 在线课程的**浏览器自动化**工具（Playwright 路线）。不逆向签名接口，而是驱动真实浏览器，让页面自己完成播放与进度上报；同时自动作答学习过程中的弹题。

> ⚠️ **免责声明**：本项目仅供技术学习与自动化测试研究。使用本工具刷课可能违反所在学校的学术诚信规定，也可能被平台判定为异常学习行为，导致进度清零、账号封禁、学分作废等后果。请自行评估风险，作者不承担任何责任。

---

## 特性

- **扫码登录**，登录态本地持久化，后续免重复扫码
- **自动遍历课程**：按章节顺序播放，已完成的自动跳过
- **自动作答弹题**：直接读取接口返回的正确答案，单选 / 多选 / 判断均支持，答完自动关窗续播
- **进度核对与补刷**：每节播完刷新核对真实进度，未满 90% 会拖回断点续刷
- **断点续刷**：随时中断，下次从上次位置继续
- **低检测风险**：真实鼠标点击、不修改静音状态（标签页层静音）、随机鼠标活动
- **每日规律学习**：可压缩到 25 分钟/天，满足「每日学习 ≥25 分钟记 1 天」的习惯分规则
- **课程问答互助**：自动挑「最新 + 回答少」的问题作答，并回评曾回答过我提问的同学；播放与问答可并发执行

## 环境要求

- Python 3.10+
- Edge 或 Chrome（推荐用系统真实浏览器，兼容性更好）

## 安装

```bash
git clone <本仓库地址>
cd zhs-auto
pip install -r requirements.txt
python -m playwright install chromium
```

## 使用

### 1. 登录（首次必须）

```bash
python main.py login
```

会弹出浏览器并自动截图二维码，用「知到」App 扫码即可。登录态保存在 `state/`，**不会**上传到任何地方。

> 登录态会过期。如果运行时报错、拉不到课程列表，多半是掉登录了，重新执行一次即可。

### 2. 取课程 ID

打开课程学习页，地址栏形如：

```
https://studyvideoh5.zhihuishu.com/stuStudy?recruitAndCourseId=xxxxxxxx
```

`recruitAndCourseId=` 后面那一串就是课程 ID。

### 3. 开始刷课

```bash
# 基本用法
python main.py run -c <课程ID>

# 指定倍速（默认 1.0）
python main.py run -c <课程ID> -s 1.0

# 从指定章节开始
python main.py run -c <课程ID> --start 2.1

# 只刷 3 个视频（试跑用）
python main.py run -c <课程ID> --limit 3
```

macOS 也可以双击 `start.command`，按提示输入课程 ID 即可。

### 4. 每日并发任务（播放 + 问答）

`daily_all.py` 会同时启动两个子进程：播放 25 分钟累计学习时长、抓问答区作答，互不阻塞。

```bash
# 默认：播放 25 分钟 + 答 3 题
python daily_all.py

# 自定义
python daily_all.py --habit-minutes 25 --qa-max 3 --chapter 6.14

# 只做其中一项
python daily_all.py --skip-qa
python daily_all.py --skip-habit
```

配合系统定时（cron / launchd）或本工具的自动化，即可每天固定时间执行。

### 5. 问答自动作答

```bash
python qa_daily.py --dry-run          # 只看候选，不提交
python qa_daily.py --max 3            # 最多答 3 题
python qa_daily.py --max-answers 3    # 只挑回答数 ≤3 的新问题
```

行为说明：

- 题目列表从页面运行时数据读取，按「最新」排序，优先回答**回复少**的问题
- 只答能匹配到课程知识点的题目，匹配不上就跳过，避免被判「无效回答」
- 已答题目记录在 `state/qa_history.json`，不会重复作答
- **互助逻辑**：读取「我的提问」下新增的回答者，去回答对方提的问题（每人一次）

首次使用需要单独扫码登录问答子站：

```bash
python qa_login.py     # 弹出二维码，扫码后保存 state/qa_state.json
```

## 配置说明

`config.json` 保存课程与问答参数（该文件已被 `.gitignore` 排除，不会提交）：

```json
{
  "recruitAndCourseId": "课程学习页 URL 里的 recruitAndCourseId",
  "recruitId": "数字型 recruitId",
  "courseId": "数字型 courseId",
  "myName": "你在问答区显示的昵称（可留空）",
  "qaRole": "2"
}
```

字段也可用环境变量覆盖，如 `ZHS_RECRUITID`、`ZHS_COURSEID`。参考 `config.example.json`。

## 参数说明

| 参数 | 说明 | 默认 |
|---|---|---|
| `-c, --course` | 课程 ID（`recruitAndCourseId`） | 必填 |
| `-s, --speed` | 播放倍速 | `1.0` |
| `--start` | 从指定章节开始，如 `2.1` | 从头 |
| `--limit` | 本次最多刷几个视频 | 不限 |
| `--channel` | 浏览器内核：`msedge` / `chrome` | `msedge` |
| `--headless` | 无头模式（不推荐，可能触发检测） | 关闭 |

## 关于倍速：为什么建议 1.0

实测平台的进度是按**真实观看时长**折算的：

- 以 1.5 倍速播放，一节刷完通常只记到 **~65%**（约等于 1/1.5），拿不到"已完成"
- 只有按 1.0 倍速完整观看，进度才会走到 100%

因此脚本默认 1.0。若你的课程只要求进度达标而不校验完成度，可以用更高倍速换取时间。

## 目录结构

| 文件 | 作用 |
|---|---|
| `main.py` | 命令行入口：`login` / `recon` / `run` |
| `commander.py` | 核心逻辑：遍历课程、播放控制、弹题作答、进度核对与补刷 |
| `browser.py` | 浏览器启动与登录态持久化 |
| `login.py` | 扫码登录 |
| `recon.py` | 侦察工具：采集课程列表与网络请求，便于二次开发 |
| `utils.py` | 节奏随机等辅助函数 |
| `logger.py` | 日志 |
| `habit_daily.py` | 每日规律学习：把视频拖回开头播放 N 分钟，播完自动重播 |
| `qa_daily.py` | 课程问答：挑回复少的新问题作答 + 互助回评 |
| `qa_login.py` | 问答子站单独扫码登录 |
| `daily_all.py` | 每日任务总入口，播放与问答并发执行 |
| `zhs_config.py` | 统一读取 `config.json` / 环境变量，避免硬编码课程参数 |

运行时会在 `state/` 存登录态、`shots/` 存巡检截图（每 15 分钟一张），两者都已被 `.gitignore` 排除。

## 实现说明

智慧树改版后接口统一走 `studyservice-api.zhihuishu.com/gateway/t/v1/`，请求体用 `secretStr` 加密。本项目**不重写加密**，而是：

1. 用 Playwright 驱动真实浏览器，让页面前端自己完成加密与上报
2. 弹题则从 `popupAnswer/lessonPopupExam` 的响应里读取答案（选项带 `result=1` 标记），按选项序号点选后关闭面板
3. 进度以页面 DOM 的进度环 `aria-valuenow` 为准，未满则拖回断点续播

这样做的好处是：平台改加密算法时不必跟着改代码。

## 常见问题

**Q：运行时提示"共检测到 0 个视频"？**
A：通常是登录态过期，执行 `python main.py login` 重新扫码。

**Q：某一节一直卡住 / 播放器黑屏？**
A：脚本会自动刷新重试一次；仍失败会跳过并在日志提示，可事后单独用 `--start` 补刷该节。

**Q：进度显示 100% 但状态没变？**
A：平台的进度刷新有延迟，重新进入课程页即可看到最新状态。

## 协议与版权

本项目采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) 协议：

- **署名（BY）**：转载或二次开发必须保留原作者署名与本仓库链接
- **非商业（NC）**：禁止任何商业用途，包括倒卖、出售、收费分发
- **相同方式共享（SA）**：衍生作品必须沿用相同协议

**任何形式的转售、倒卖均属违约。** 发现倒卖欢迎在本仓库提 Issue 举报。
