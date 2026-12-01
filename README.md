# zhs-auto

[![License: CC BY-NC-SA 4.0](https://img.shields.io/badge/License-CC%20BY--NC--SA%204.0-lightgrey.svg)](https://creativecommons.org/licenses/by-nc-sa/4.0/)

智慧树 / 知到 在线课程的**浏览器自动化**工具。不逆向加密接口，而是驱动真实浏览器，让页面自己完成播放与进度上报；同时处理学习过程中的弹题、每日学习时长与课程问答。

> ⚠️ **先读这段**
> 本工具仅用于技术学习与自动化测试研究。用它刷课可能违反学校的学术诚信规定，也可能被平台判定为异常学习行为，导致进度清零、账号受限或学分作废。**请自行评估风险后再决定是否使用**，作者不承担任何后果。

---

## 一、它能做什么

| 功能 | 说明 |
|---|---|
| 自动播放 | 按章节顺序播放，已完成的自动跳过；支持从指定章节开始、断点续刷 |
| 弹题作答 | 读取接口返回的正确答案，单选 / 多选 / 判断都能答，答完自动关窗续播 |
| 进度核对 | 每节播完刷新核对真实进度，未满 90% 会拖回断点补刷 |
| 每日学习 | 每天播放固定时长（默认 25 分钟），满足「每日学习 ≥25 分钟记 1 天」的规律学习规则 |
| 课程问答 | 从「最新」列表挑回复少的问题作答，并对回答过自己提问的同学做互惠回答 |
| 并发执行 | 播放与问答可同时跑，互不阻塞 |

> 说明：平台按**真实观看时长**折算进度。实测 1.5 倍速只能刷到约 65%（≈1/1.5），所以默认 1.0 倍速。

---

## 二、准备工作

需要三样东西，都没装的话按顺序来：

1. **Python 3.10 或更高**
   - macOS：终端执行 `python3 --version` 能输出版本号即可；没有就去 python.org 下载安装包
   - Windows：安装时**务必勾选 “Add Python to PATH”**
2. **Edge 或 Chrome 浏览器**（推荐系统自带的 Edge，兼容性最好）
3. **手机上的「知到」App**（用于扫码登录，无法用账号密码替代）

---

## 三、快速开始（5 步）

### 第 1 步：把项目下到本地

```bash
git clone https://github.com/Ssvn7n/Free_Your_Zhihuishu.git zhs-auto
cd zhs-auto
```

没有 git 的话，点仓库右上角 **Code → Download ZIP**，解压后进入目录。

### 第 2 步：安装依赖

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

> Windows 若提示 `pip` 不是命令，把 `pip` 换成 `python -m pip`；`python` 也可换成 `py`。

### 第 3 步：填写配置文件

```bash
cp config.example.json config.json
```

用记事本 / VS Code 打开 `config.json`，填四个字段：

```json
{
  "recruitAndCourseId": "课程学习页 URL 里的那一长串",
  "recruitId": "数字型 recruitId",
  "courseId": "数字型 courseId",
  "myName": "你在问答区显示的昵称"
}
```

**怎么找这三个值？**

1. 浏览器打开课程学习页，地址栏形如
   `https://studyvideoh5.zhihuishu.com/stuStudy?recruitAndCourseId=xxxxxxxx`
   → `xxxxxxxx` 就是 `recruitAndCourseId`
2. 进入课程后点「成绩分析」，页面地址里会出现
   `...stuLearnReportNew/index?recruitId=XXXXXX&courseId=YYYYYY`
   → 分别填入 `recruitId` 与 `courseId`
3. `myName` 填问答区显示的昵称，用于识别「我的提问」；不填也能跑，只是没有互惠回答

> `config.json` 已被 `.gitignore` 排除，不会被提交到仓库。

### 第 4 步：扫码登录

```bash
python main.py login
```

会弹出浏览器并自动打开二维码图片，用「知到」App 扫一下即可。登录态保存在 `state/`，之后不用重复扫。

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

## 四、日常使用

### 刷课

```bash
python main.py run -c <课程ID>                 # 全量
python main.py run -c <课程ID> -s 1.0          # 指定倍速
python main.py run -c <课程ID> --start 2.1     # 从第 2 章第 1 节开始
python main.py run -c <课程ID> --limit 3       # 只刷 3 个
```

### 每日学习 + 问答（推荐）

```bash
python daily_all.py
```

等价于同时执行：

- `habit_daily.py --minutes 25`：播放 25 分钟，播完自动重播，累计当日学习时长
- `qa_daily.py --max 3`：挑 3 条回复少的新问题作答

也可以单独跑：

```bash
python habit_daily.py --minutes 25      # 只刷学习时长
python qa_daily.py --dry-run            # 只看候选题目，不提交
python qa_daily.py --max 3              # 只做问答
```

---

## 五、让它每天自动跑

脚本不常驻，用系统自带的定时任务即可。**建议固定一个时间（例如 20:30）**，贴近真实作息更稳妥。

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
    <string>/绝对路径/zhs-auto/daily_all.py</string>
  </array>
  <key>WorkingDirectory</key><string>/绝对路径/zhs-auto</string>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>20</integer><key>Minute</key><integer>30</integer></dict>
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
# 每天 20:30 执行
30 20 * * * cd /绝对路径/zhs-auto && /usr/bin/python3 daily_all.py >> /tmp/zhs-daily.log 2>&1
```

### Windows（任务计划程序）

1. 打开「任务计划程序」→ 创建基本任务
2. 触发器选「每天」，时间填 20:30
3. 操作选「启动程序」：
   - 程序：`python`
   - 参数：`daily_all.py`
   - 起始位置：项目文件夹的绝对路径
4. 若勾选「不管用户是否登录都要运行」，需一并配置好用户凭据

> 定时任务的前提：到点时电脑**开机且联网**。笔记本合盖会挂起，建议插电并关闭休眠。

---

## 六、参数速查

| 命令 | 参数 | 说明 |
|---|---|---|
| `main.py run` | `-c` | 课程 ID（必填） |
| | `-s` | 倍速，默认 1.0 |
| | `--start` | 起始章节，如 `2.1` |
| | `--limit` | 本次最多刷几个视频 |
| | `--channel` | `msedge` / `chrome`，默认 `msedge` |
| `daily_all.py` | `--habit-minutes` | 每日播放分钟数，默认 25 |
| | `--qa-max` | 问答最多答几题，默认 3 |
| | `--skip-habit` / `--skip-qa` | 跳过其中一个子任务 |
| `qa_daily.py` | `--max-answers` | 只挑回答数 ≤ 该值的题目，默认 3 |
| | `--dry-run` | 只列候选，不提交 |

---

## 七、常见问题

**Q1：提示「未检测到课程列表」，或一直显示 0 个视频？**
页面加载慢或登录态失效。先在浏览器手动打开一次课程页，确认能正常显示；仍不行就重新 `python main.py login`。

**Q2：视频播完进度只有 60%~70%？**
用了倍速。平台按真实时长折算，改成 1.0 倍速重跑，脚本会把进度条拖回断点自动补刷。

**Q3：被安全软件拦截？**
自动化需要驱动浏览器，属正常行为，按提示放行即可。请只在本机运行，不要放到公网服务器。

**Q4：问答提示登录失效？**
问答是独立子站，会话会过期。运行 `python qa_login.py` 重新扫码。

**Q5：问答一条都没发出去？**
脚本只答能匹配到课程知识点的题目，匹配不上会跳过（宁少勿滥，避免被判「无效回答」）。可先用 `--dry-run` 看候选。

**Q6：能不能多开、能不能加速？**
不建议。多账号并发与异常速度都是风控重点，收益远小于风险。

**Q7：会不会被封号？**
有概率。平台具备行为分析能力，本工具只是尽量贴近真人操作，**不承诺安全**。是否使用请自行判断。

---

## 八、目录结构

| 文件 | 作用 |
|---|---|
| `main.py` | 主入口：`login` / `recon` / `run` |
| `commander.py` | 核心逻辑：遍历课程、播放控制、弹题作答、进度补刷 |
| `browser.py` | 浏览器启动与登录态持久化 |
| `login.py` | 扫码登录 |
| `habit_daily.py` | 每日学习时长 |
| `qa_daily.py` | 课程问答作答与互惠 |
| `qa_login.py` | 问答子站登录 |
| `daily_all.py` | 每日任务并发入口 |
| `zhs_config.py` | 统一读取 `config.json` / 环境变量 |
| `recon.py` | 侦察工具：采集课程列表与网络请求，便于二次开发 |
| `utils.py` / `logger.py` | 节奏随机、日志 |

运行时数据：`state/`（登录态、问答记录）、`shots/`（巡检截图），均不会提交。

---

## 九、工作原理（一句话版）

不破解签名：用 Playwright 驱动真实浏览器，页面自己完成加密与上报；脚本只负责「点播放、答弹题、核对进度」。因此平台改动加密算法时，本工具通常不必跟着改。

---

## 十、安全与隐私

- 仓库内**不含**任何账号、课程 ID、Cookie 或截图
- 登录态只保存在本地 `state/`，已加入 `.gitignore`
- 所有请求都由你本机浏览器发出，不经过任何第三方服务器
- 建议仅在本机运行，不要部署到公网服务器

---

## 十一、协议

本项目采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)：**署名 - 非商业性使用 - 相同方式共享**。

- 可以自由使用、修改、分享
- **禁止任何形式的倒卖、收费分发**
- 二次发布须保留作者署名与本仓库链接，并采用相同协议

发现问题或有改进建议，欢迎在仓库提 Issue。
