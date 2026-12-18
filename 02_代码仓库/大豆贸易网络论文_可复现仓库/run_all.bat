@echo off
setlocal enabledelayedexpansion
REM 一键复现（Windows）：按依赖顺序运行 4 个脚本，任一步失败立即退出。
REM 用法：双击 run_all.bat，或在命令行执行 run_all.bat

REM 固定哈希种子，保证字节级可复现；必须在所有 python 调用之前设置。
set PYTHONHASHSEED=0

REM 显式切到脚本所在目录；脚本本身也能自定位仓库根，双重保险。
cd /d "%~dp0"
echo ==^> 仓库根目录：%CD%

REM 优先使用 python3；若系统只提供 python 则自动回退。
where python3 >nul 2>nul
if errorlevel 1 (
    set PY=python
) else (
    set PY=python3
)

%PY% -c "import sys, networkx as nx; print('环境：Python ' + sys.version.split()[0] + ' / networkx ' + nx.__version__)"
if errorlevel 1 (
    echo [ERROR] 依赖缺失：请先运行 pip install -r requirements.txt
    exit /b 1
)

echo [1/4] bridge_experiment.py  -- 2023 拆桥实验 + 跨界者
%PY% src\bridge_experiment.py
if errorlevel 1 (echo [ERROR] bridge_experiment.py 执行失败 & exit /b 1)

echo [2/4] soy_analysis.py       -- 2016/2023 双期网络分析
%PY% src\soy_analysis.py
if errorlevel 1 (echo [ERROR] soy_analysis.py 执行失败 & exit /b 1)

echo [3/4] soy_eval_function.py  -- 显式评价函数与前提反转
%PY% src\soy_eval_function.py
if errorlevel 1 (echo [ERROR] soy_eval_function.py 执行失败 & exit /b 1)

echo [4/4] community_map_data.py -- 社区分区图数据
%PY% src\community_map_data.py
if errorlevel 1 (echo [ERROR] community_map_data.py 执行失败 & exit /b 1)

echo.
echo 全部复现完成！results\ 产物清单：
dir results\*.json
echo.
echo 交互看板为 web\ 下的内联单文件，可直接用浏览器打开 web\index.html。
endlocal
