#!/bin/bash
# zhs-auto 一键启动脚本（macOS 双击运行，或命令行传参）
cd "$(dirname "$0")" || exit 1

echo "========================================"
echo "  zhs-auto  智慧树刷课一键启动"
echo "========================================"

# 检查 Python
if ! command -v python3 &>/dev/null; then
    echo "[错误] 未找到 python3，请先安装 Python 3.10+"
    read -p "按回车退出..."
    exit 1
fi

# 检查并安装依赖
if ! python3 -c "import playwright" &>/dev/null; then
    echo "[1/3] 检测到依赖未安装，开始安装..."
    python3 -m pip install -r requirements.txt
fi

# 需要系统里有一个真实浏览器：默认驱动 Edge，只装 Chrome 就在 config.json 里设 browserChannel
if [ ! -d "/Applications/Microsoft Edge.app" ] && [ ! -d "/Applications/Google Chrome.app" ]; then
    echo "[提示] 未检测到 Edge 或 Chrome，请先安装其中之一（推荐 Edge）"
    read -p "按回车退出..."
    exit 1
fi

# 检查登录态
if [ ! -f "state/storage_state.json" ]; then
    echo "[2/3] 首次使用，请扫码登录（知到 App）..."
    python3 main.py login
else
    echo "[2/3] 已登录，复用登录态（若已过期请执行 python3 main.py login）"
fi

# 参数：$1 课程ID  $2 倍速  $3 起始章节
COURSE_ID="${1:-}"
SPEED="${2:-}"
START="${3:-}"

if [ -z "$COURSE_ID" ]; then
    echo ""
    echo "[3/3] 请填写刷课参数"
    echo "      课程 ID 从浏览器地址栏获取："
    echo "      https://studyvideoh5.zhihuishu.com/stuStudy?recruitAndCourseId=<这一串就是课程ID>"
    read -p "  课程 ID（必填）: " COURSE_ID
    if [ -z "$COURSE_ID" ]; then
        echo "[错误] 课程 ID 不能为空。"
        read -p "按回车退出..."
        exit 1
    fi
    read -p "  播放倍速（回车=1.0，建议 1.0 才能真正刷满）: " SPEED
    SPEED="${SPEED:-1.0}"
    read -p "  起始章节（如 2.1，回车=从头刷）: " START
else
    SPEED="${SPEED:-1.0}"
fi

echo ""
echo "启动刷课：课程 ${COURSE_ID}，倍速 ${SPEED}${START:+，从章节 $START 开始}"
echo "----------------------------------------"

if [ -n "$START" ]; then
    python3 main.py run -c "$COURSE_ID" -s "$SPEED" --start "$START"
else
    python3 main.py run -c "$COURSE_ID" -s "$SPEED"
fi

echo ""
read -p "刷课结束，按回车关闭窗口..."
