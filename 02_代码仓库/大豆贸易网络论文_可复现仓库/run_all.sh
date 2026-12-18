#!/usr/bin/env bash
# 一键复现：按依赖顺序运行 4 个脚本，任一步失败立即退出并报错。
# 用法：bash run_all.sh   （或 chmod +x run_all.sh && ./run_all.sh）
set -euo pipefail

# 固定字符串哈希种子，保证多次运行的 JSON 字节级一致（社区显示名的平局决胜不随 seed 波动）。
export PYTHONHASHSEED=0

# 显式切到脚本所在目录；脚本本身也能自定位仓库根，双重保险。
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
echo "==> 仓库根目录：$ROOT"

# 依赖自检：给出可读的报错，而不是半途抛栈。
python3 - <<'PY' || { echo "❌ 依赖缺失：请先运行 pip install -r requirements.txt" >&2; exit 1; }
import sys
try:
    import networkx as nx
except ImportError as exc:
    raise SystemExit(str(exc))
print("环境：Python %s / networkx %s" % (sys.version.split()[0], nx.__version__))
PY

echo "[1/4] bridge_experiment.py  —— 2023 拆桥实验 + 跨界者"
python3 src/bridge_experiment.py

echo "[2/4] soy_analysis.py       —— 2016/2023 双期网络分析"
python3 src/soy_analysis.py

echo "[3/4] soy_eval_function.py  —— 显式评价函数与前提反转"
python3 src/soy_eval_function.py

echo "[4/4] community_map_data.py —— 社区分区图数据"
python3 src/community_map_data.py

echo ""
echo "✅ 全部复现完成！results/ 产物清单："
ls -lh results/*.json
echo ""
echo "交互看板为 web/ 下的内联单文件，可直接用浏览器打开 web/index.html。"
