# 从任意目录启动项目。首次安装和重建由显式参数控制。
param([switch]$Setup, [switch]$Build)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = '.\.venv\Scripts\python.exe'

# 外部程序失败时中止，避免用残留构建产物启动。
function Assert-ProjectStep {
    if ($LASTEXITCODE -ne 0) { throw "Project step failed with exit code $LASTEXITCODE" }
}
if ($Setup) {
    if (!(Test-Path $python)) {
        uv venv --python 3.12
        Assert-ProjectStep
    }
    uv pip install --python $python -r requirements.txt
    Assert-ProjectStep
    npm.cmd --prefix frontend ci
    Assert-ProjectStep
}
if ($Setup -or $Build -or !(Test-Path 'frontend/dist/index.html')) {
    npm.cmd --prefix frontend run build
    Assert-ProjectStep
}
& $python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
Assert-ProjectStep
