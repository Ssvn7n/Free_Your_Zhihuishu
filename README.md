<h1 align="center">Free Your Zhihuishu</h1>

<p align="center">
  <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/"><img src="https://img.shields.io/badge/License-CC%20BY--NC--SA%204.0-lightgrey.svg" alt="License: CC BY-NC-SA 4.0"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.10+">
</p>

<p align="center">智慧树 / 知到 在线课程的浏览器自动化工具 · 本地运行 · 不破解接口</p>

> **懒人通道**：不想看文档？直接跳到第二节，把那段 prompt 复制给 AI 助手——下载、装依赖、填配置、等你扫码，都由它来做。

---

不逆向加密算法，而是用 Playwright 驱动你本机的真实浏览器：页面自己完成加密与进度上报，脚本只负责「点播放、答弹题、核对进度」。同时覆盖每日学习时长与课程问答。

> ⚠️ **先读这段**
>
> 本工具仅用于技术学习与自动化测试研究。用它刷课可能违反学校的学术诚信规定，也可能被平台判定为异常学习行为，导致进度清零、账号受限或学分作废。**请自行评估风险后再决定是否使用**，作者不承担任何后果。

---

## 一、它能做什么

| 功能 | 说明 |
|---|---|
| 播放 | 按章节顺序播放，已完成的自动跳过；支持从指定章节开始、断点续刷 |
| 弹题 | 读取接口返回的正确答案，单选 / 多选 / 判断都能答，答完自动关窗续播 |
| 进度 | 每节播完刷新核对真实进度，未满 90% 会拖回断点补刷 |
| 时长 | 每天播放固定时长（默认 25 分钟），满足「每日学习 ≥25 分钟记 1 天」的规律学习规则 |
| 问答 | 从「最新」列表挑回复少的问题作答，并对回答过自己提问的同学做互惠回答 |
| 提问 | 每天从内置题库发 1 条与课程相关的问题，按顺序轮换、不重复；问答分同时看提问与回答 |
| 并发 | 播放与问答可同时跑，互不阻塞 |

> 平台按**真实观看时长**折算进度。实测 1.5 倍速只能刷到约 65%（≈1/1.5），所以默认 1.0 倍速。

---

## 二、最省事：让 AI 帮你装

不想敲命令的话，把下面**整段**复制，发给 WorkBuddy、豆包工作、Claude Code、Cursor 这类**能读写本地文件、执行终端命令**的 AI 助手，它会自己完成下载、装依赖、填配置、等你扫码、试跑。

```text
你现在帮我在这台电脑上部署并跑通一个开源项目：
https://github.com/Ssvn7n/Free_Your_Zhihuishu

它是一个用 Playwright 驱动本机真实浏览器（Edge / Chrome）完成智慧树网课学习的工具，不破解接口。

请按顺序执行，每完成一步用一句话汇报「做了什么 + 结果如何」；遇到需要我操作的地方，停下来等我确认：

【1. 环境检查】
- 确认 python3 版本 ≥ 3.10、git 可用、已安装 Edge 或 Chrome。
- 缺什么告诉我怎么装，不要擅自安装系统级软件。
- 如果我在 Windows 上，把下文所有 python3 换成 py。

【2. 下载代码】
- git clone 到一个方便的位置（建议 ~/zhs-auto，Windows 为 %USERPROFILE%\zhs-auto）。
- 如果目录已存在，先问我是否覆盖，不要直接删除。

【3. 安装依赖】
- 进入项目目录，执行 pip install -r requirements.txt。
- 若提示 pip 不是命令，改用 python3 -m pip。

【4. 生成配置】
- 复制 config.example.json 为 config.json。
- 然后向我要下面这几个值（不要自己猜，也不要用示例值凑）：
  · recruitAndCourseId —— 我打开课程学习页后，地址栏 ?recruitAndCourseId= 后面那一串
  · recruitId 和 courseId —— 我打开「成绩分析」页后，地址栏里 recruitId= 与 courseId= 后面的数字
  · myName —— 我在课程问答区显示的昵称，可以不填
- 拿到后写入 config.json。

【5. 扫码登录】
- 用后台方式启动 python3 main.py login（它会一直阻塞等待扫码）。
- 脚本会把二维码截图保存到 state/ 下，并在日志里打印路径；把这个路径发给我，等我回复「扫好了」再继续。
- 需要问答功能的话，再用同样方式运行一次 python3 qa_login.py。

【6. 小范围验证】
- 运行 python3 main.py run -c <课程ID> --limit 1
- 把日志里「完成」「进度」相关的行贴给我，确认进度百分比确实有变化。
- 成功后停下来问我是否要全量执行，不要擅自全量。

【7. 日常自动化（可选）】
- 如果我需要每天自动跑，在本机配置每天 20:30 执行 daily_all.py 的定时任务：
  macOS 用 launchd，Windows 用任务计划程序，Linux 用 cron。
- 配好后告诉我在哪里看日志、怎么临时停用。

【硬性要求】
1. config.json、state/、日志和截图只留在本机：不要上传，不要提交到 git，不要粘贴到任何在线服务。
2. 不要改代码里的倍速（保持 1.0），不要开无头模式，不要多开窗口。
3. 浏览器窗口必须保持可见：扫码和弹题都需要真实窗口。
4. 命令报错时先把完整报错读完再动手；同一个错误试两次仍不行就停下来，把完整报错发给我。
5. 全程用中文沟通。
6. 如果你运行在云端、无法访问我本机的终端或文件，请直接说明，不要假装执行。
```

**怎么用这段 prompt**

1. 在 WorkBuddy / 豆包工作里新建会话，确认它跑在**你自己的电脑**上（能读写本地文件、能执行命令），而不是云端沙箱——云端没有你的浏览器，也没法扫码
2. 把上面整段粘进去发送
3. 它问你要课程 ID 时，照第四节的说明找给它；弹出二维码时用手机扫
4. 其余步骤它会自己做完，你只需要在「扫码」和「是否全量」两处点确认

全程只有两件事必须你亲自做：**提供课程 ID**、**手机扫码**。装好之后，日常只需要跟它说一句「跑一下今天的 daily_all.py」。

> 如果 AI 助手没有终端或文件读写权限，它会提示你授权；按提示打开即可。实在不行就走下面的手动流程。

---

## 三、准备工作

需要三样东西：

1. **Python 3.10 或更高**
   - macOS：终端执行 `python3 --version` 能输出版本号即可；没有就去 python.org 下载安装包
   - Windows：安装时**务必勾选 “Add Python to PATH”**
2. **Edge 或 Chrome 浏览器**（推荐系统自带的 Edge，兼容性最好；只装了 Chrome 的话，把配置里的 `browserChannel` 改成 `chrome`）
3. **手机上的「知到」App**（用于扫码登录，无法用账号密码替代）

---

## 四、手动安装（5 步）

### 第 1 步：把项目下到本地

```bash
git clone https://github.com/Ssvn7n/Free_Your_Zhihuishu.git zhs-auto
cd zhs-auto
```

没有 git 的话，点仓库右上角 **Code → Download ZIP**，解压后进入目录。

### 第 2 步：安装依赖

```bash
pip install -r requirements.txt
```

> Windows 若提示 `pip` 不是命令，把 `pip` 换成 `python -m pip`；`python` 也可换成 `py`。
>
> 不需要额外下载浏览器内核：脚本默认调用系统已安装的 Edge。

### 第 3 步：填写配置文件

```bash
cp config.example.json config.json
```

> Windows 上把这条换成 `copy config.example.json config.json`。

用记事本 / VS Code 打开 `config.json`：

```json
{
  "recruitAndCourseId": "课程学习页 URL 里的那一长串",
  "recruitId": "数字型 recruitId",
  "courseId": "数字型 courseId",
  "myName": "你在问答区显示的昵称",
  "qaRole": "2",
  "habitChapter": "",
  "browserChannel": "msedge"
}
```

**怎么找这几个值？**

1. 浏览器打开课程学习页，地址栏形如
   `https://studyvideoh5.zhihuishu.com/stuStudy?recruitAndCourseId=xxxxxxxx`
   → `xxxxxxxx` 就是 `recruitAndCourseId`
2. 进入课程后点「成绩分析」，页面地址里会出现
   `...stuLearnReportNew/index?recruitId=XXXXXX&courseId=YYYYYY`
   → 分别填入 `recruitId` 与 `courseId`
3. `myName` 填问答区显示的昵称，用于识别「我的提问」；不填也能跑，只是没有互惠回答
4. `habitChapter` 是每日学习从哪一节开始循环播放，形如 `2.1`；留空则播列表第一个视频
5. `browserChannel` 填 `msedge` 或 `chrome`，决定用哪个浏览器；只装了 Chrome 就改成 `chrome`

> `config.json` 已被 `.gitignore` 排除，不会被提交到仓库。

### 第 4 步：扫码登录

```bash
python main.py login
```

会弹出浏览器并把二维码截图到 `state/qrcode.png`（macOS 会自动打开图片），用「知到」App 扫一下即可。登录态保存在 `state/`，之后不用重复扫。

若还要用问答功能，再单独登录一次问答子站：

```bash
python qa_login.py
```

### 第 5 步：先小范围试跑

```bash
# 只刷 1 个视频，确认能播放且进度会上报
python main.py run -c <你的 recruitAndCourseId> --limit 1
```

看到「完成: xxx」且进度百分比有变化，说明链路通了。之后去掉 `--limit` 全量跑。

---

## 五、日常使用

### 刷课

```bash
python main.py run -c <课程ID>                # 全量
python main.py run -c <课程ID> -s 1.0          # 指定倍速
python main.py run -c <课程ID> --start 2.1     # 从第 2 章第 1 节开始
python main.py run -c <课程ID> --limit 3       # 只刷 3 个
```

### 每日学习 + 问答（推荐）

```bash
python daily_guard.py --minutes 25 --max 3   # 带登录校验与自动补跑的守护入口（推荐）
python daily_all.py                          # 不带任何校验的裸入口
```

`daily_guard.py` 在 `daily_all.py` 外面加了三层保护：

1. **前置校验**：先探测学习报告页，被重定向到登录域即判定登录失效；
2. **自动续期**：失效时自动调用 `login_qr3.py` 出二维码（含定时换码），最多 2 轮；
3. **自动补跑**：播放中途检测到掉登录（`LOGIN_LOST`）或时长不足，重新扫码后只补跑剩余分钟；问答因掉登录拿到 0 条题目时补跑一次。

等价于同时执行：

- `habit_daily.py --minutes 25`：播放 25 分钟，播完自动重播，累计当日学习时长
- `qa_all.py`：先发 1 条与课程相关的提问，再挑 3 条回复少的新问题作答

也可以单独跑：

```bash
python habit_daily.py --minutes 25      # 只刷学习时长
python habit_daily.py --chapter 2.1     # 指定从哪一节开始
python qa_ask.py --dry-run              # 只看下一条要发什么
python qa_ask.py --count 1              # 只发提问
python qa_daily.py --dry-run            # 只看候选题目，不提交
python qa_daily.py --max 3              # 只做回答
```

### 可视化控制台（可选）

不想盯着终端滚动日志，或者登录过期时想让二维码直接出现在屏幕上，可以用网页控制台（零额外依赖，只用 Python 标准库）：

```bash
python progress_ui.py                 # 打开控制台，手动点「开始今日任务」
python progress_ui.py --autostart     # 打开并自动开始（登录失效则先等扫码，扫完自动开始）
python daily_all.py --ui              # 同上，等价于 progress_ui.py --autostart
```

启动后会在本机 `127.0.0.1` 起一个只供本机访问的小服务，并用 Edge/Chrome 应用窗口（无地址栏）弹出页面，包含三个区域：

- **登录态**：自动探测本地会话是否有效（空闲时每 5 秒校验一次）；失效时点「扫码登录」，二维码直接显示在页面里（页面每 5 秒刷新二维码、登录态每 5 秒校验，二维码本身每 200 秒自动换码），扫码成功后显示「登录态已注册 · 时间」。同时会写入 `state/login_status.json` 供下次核对；
- **今日任务**：可调播放分钟 / 作答上限 / 发布提问数，实时显示已播分钟、视频进度、提问与作答结果；
- **实时日志**：滚动显示 `daily_all.py` 的输出（同时落盘 `run_ui_*.log`）。

控制台只是 `daily_all.py` / `login_qr3.py` 的可视化外壳，不改变原有的播放倍速、问答策略与自动化行为；`daily_guard.py` 等命令行入口保持原样可用。

---

## 六、让它每天自动跑

脚本不常驻，用系统自带的定时任务即可。**建议固定一个时间（例如 19:30）**，贴近真实作息更稳妥。

推荐用**可视控制台 + 无头浏览器**方案：定点启动 `progress_ui.py --autostart`，自动弹出控制台窗口；课程播放与问答仍由无头浏览器在后台执行，登录失效时二维码直接显示在控制台里，登录态与二维码每 5 秒校验/刷新一次，扫码成功后自动续期并开始当日任务。

### macOS（launchd）

创建 `~/Library/LaunchAgents/com.zhs.daily.plist`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.zhs.daily</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>/绝对路径/zhs-auto/progress_ui.py</string>
    <string>--autostart</string>
    <string>--minutes</string><string>25</string>
    <string>--max</string><string>3</string>
    <string>--ask</string><string>2</string>
  </array>
  <key>WorkingDirectory</key><string>/绝对路径/zhs-auto</string>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>19</integer><key>Minute</key><integer>30</integer></dict>
  <key>StandardOutPath</key><string>/tmp/zhs-daily.log</string>
  <key>StandardErrorPath</key><string>/tmp/zhs-daily.log</string>
</dict></plist>
```

```bash
launchctl load ~/Library/LaunchAgents/com.zhs.daily.plist
```

### Linux（cron）

```bash
crontab -e
# 每天 19:30 执行（控制台窗口 + 无头浏览器）
30 19 * * * cd /绝对路径/zhs-auto && /usr/bin/python3 progress_ui.py --autostart --minutes 25 --max 3 --ask 2 >> /tmp/zhs-daily.log 2>&1
```

### Windows（任务计划程序）

1. 打开「任务计划程序」→ 创建基本任务
2. 触发器选「每天」，时间填 19:30
3. 操作选「启动程序」：
   - 程序：`python`
   - 参数：`progress_ui.py --autostart --minutes 25 --max 3 --ask 2`
   - 起始位置：项目文件夹的绝对路径
4. 若勾选「不管用户是否登录都要运行」，需一并配置好用户凭据

> 若不需要弹窗、只跑后台，仍可把入口换成 `daily_all.py --habit-minutes 25 --qa-max 3 --qa-ask 2`（或 `daily_guard.py` 带自动补跑）。

---

## 七、参数速查

| 命令 | 参数 | 说明 |
|---|---|---|
| `main.py run` | `-c` | 课程 ID（必填） |
| | `-s` | 倍速，默认 1.0 |
| | `--start` | 起始章节，如 `2.1` |
| | `--limit` | 本次最多刷几个视频 |
| | `--channel` | `msedge` / `chrome`，默认读 `config.json` 的 `browserChannel` |
| `daily_all.py` | `--habit-minutes` | 每日播放分钟数，默认 25 |
| | `--chapter` | 从哪一节开始播放，默认读 `config.json` 的 `habitChapter` |
| | `--qa-max` | 问答最多答几题，默认 3 |
| | `--qa-ask` | 每日提问条数，默认 1；填 0 表示只答不问 |
| | `--skip-habit` / `--skip-qa` | 跳过其中一个子任务 |
| | `--ui` | 打开可视化控制台并自动开始（可选，等同 `progress_ui.py --autostart`） |
| `progress_ui.py` | `--autostart` | 打开控制台并自动开始今日任务 |
| | `--minutes` / `--max` / `--ask` | 预填并用于自动开始的参数 |
| | `--no-open` | 只起本地服务，不弹窗 |
| `qa_ask.py` | `--count` | 本次发布几条提问，默认 1 |
| | `--dry-run` | 只列选题，不发布 |
| `habit_daily.py` | `--minutes` | 播放分钟数，默认 25 |
| | `--chapter` | 从哪一节开始播放 |
| `qa_daily.py` | `--max` | 本次最多回答几题，默认 3 |
| | `--max-answers` | 只挑回答数不超过该值的题目，默认 3 |
| | `--dry-run` | 只列候选，不提交 |

---

## 八、常见问题

**Q1：提示「未检测到课程列表」，或一直显示 0 个视频？**
页面加载慢或登录态失效。先在浏览器手动打开一次课程页，确认能正常显示；仍不行就重新 `python main.py login`。

**Q2：视频播完进度只有 60%~70%？**
用了倍速。平台按真实时长折算，改成 1.0 倍速重跑，脚本会把进度条拖回断点自动补刷。

**Q3：启动报错找不到浏览器（`Chromium distribution 'msedge' is not found`）？**
没装 Edge。装一个 Edge，或把 `config.json` 里的 `browserChannel` 改成 `chrome`。

**Q4：被安全软件拦截？**
自动化需要驱动浏览器，属正常行为，按提示放行即可。请只在本机运行，不要放到公网服务器。

**Q5：问答提示登录失效？**
问答是独立子站，会话会过期。运行 `python qa_login.py` 重新扫码。

**Q6：问答一条都没发出去？**
脚本只答能匹配到课程知识点的题目，匹配不上会跳过（宁少勿滥，避免被判「无效回答」）。可先用 `--dry-run` 看候选。

**Q7：能不能多开、能不能加速？**
不建议。多账号并发与异常速度都是风控重点，收益远小于风险。

**Q8：会不会被封号？**
有概率。平台具备行为分析能力，本工具只是尽量贴近真人操作，**不承诺安全**。是否使用请自行判断。

---

## 九、目录结构

| 文件 | 作用 |
|---|---|
| `main.py` | 主入口：`login` / `recon` / `run` |
| `commander.py` | 核心逻辑：遍历课程、播放控制、弹题作答、进度补刷 |
| `browser.py` | 浏览器启动与登录态持久化 |
| `login.py` | 扫码登录 |
| `habit_daily.py` | 每日学习时长 |
| `qa_daily.py` | 课程问答作答与互惠 |
| `qa_ask.py` | 每日提问（内置题库轮换，记录在 `state/qa_asked.json`） |
| `qa_all.py` | 问答串行入口：先提问，再回答 |
| `qa_login.py` | 问答子站登录 |
| `daily_all.py` | 每日任务并发入口 |
| `daily_guard.py` | 每日任务守护入口：登录校验 + 自动续期 + 掉线补跑 |
| `progress_ui.py` | 可视化控制台（可选）：登录二维码面板 + 播放/问答进度看板 + 实时日志 |
| `zhs_config.py` | 统一读取 `config.json` / 环境变量 |
| `config.example.json` | 配置模板（复制为 `config.json` 后填写） |
| `recon.py` | 侦察工具：采集课程列表与网络请求，便于二次开发 |
| `utils.py` / `logger.py` | 节奏随机、日志 |

运行时数据：`state/`（登录态、二维码、问答记录）、`shots/`（巡检截图），均不会提交。

---

## 十、工作原理（一句话版）

不破解签名：用 Playwright 驱动真实浏览器，页面自己完成加密与上报；脚本只负责「点播放、答弹题、核对进度」。因此平台改动加密算法时，本工具通常不必跟着改。

---

## 十一、安全与隐私

- 仓库内**不含**任何账号、课程 ID、Cookie 或截图
- 登录态只保存在本地 `state/`，已加入 `.gitignore`
- 所有请求都由你本机浏览器发出，不经过任何第三方服务器
- 建议仅在本机运行，不要部署到公网服务器

---

## 十二、协议

本项目采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)：**署名 - 非商业性使用 - 相同方式共享**。

- 可以自由使用、修改、分享
- **禁止任何形式的倒卖、收费分发**
- 二次发布须保留作者署名与本仓库链接，并采用相同协议

发现问题或有改进建议，欢迎在仓库提 Issue。
