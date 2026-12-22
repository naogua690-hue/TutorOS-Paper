@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [TutorOS Paper] 正在创建 Python 虚拟环境...
    python -m venv .venv || (
        echo 未检测到 Python 3.11+，请先安装 Python 并勾选 Add to PATH。
        pause
        exit /b 1
    )
    echo [TutorOS Paper] 正在安装后端依赖...
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\python.exe -m pip install -r requirements.txt || (
        echo 依赖安装失败，请检查网络连接后重试。
        pause
        exit /b 1
    )
)

if not exist "web\dist\index.html" (
    echo [TutorOS Paper] 正在构建前端界面...
    pushd web
    call npm install && call npm run build
    if errorlevel 1 (
        popd
        echo 前端构建失败，请确认已安装 Node.js 20+。
        pause
        exit /b 1
    )
    popd
)

echo [TutorOS Paper] 正在启动本地服务 http://127.0.0.1:18799 ...
start "" http://127.0.0.1:18799
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 18799
endlocal
