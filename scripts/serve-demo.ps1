# 演示启动：真模型 + 质量门 + 本机 8010，打开浏览器即可演示。
#
# 为什么单独一个脚本：演示最怕「忘了设环境变量，结果模型没加载，全判 unknown」。
# 这里把必需的变量写死，只在 server 目录下启动，确保 server/.env 也会被读到。

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "找不到虚拟环境：$python。先按 README 建 .venv。"
}

$env:PYTHONPATH = Join-Path $root "server\src"
$env:SHEDGUARD_PORT = "8010"
$env:SHEDGUARD_DATA_DIR = Join-Path $root ".tmp\demo"
$env:SHEDGUARD_DETECTOR_MODEL = Join-Path $root "ml\models\gecko-det.onnx"
$env:SHEDGUARD_STATE_MODEL = Join-Path $root "ml\models\gecko-state-v2.onnx"
$env:SHEDGUARD_QUALITY_GATE_ENABLED = "true"
$env:PYTHONIOENCODING = "utf-8"

Write-Host "演示服务启动中：http://127.0.0.1:8010" -ForegroundColor Green
Write-Host "手机同一 Wi-Fi 下访问：http://<本机局域网 IP>:8010" -ForegroundColor Green
Write-Host "按 Ctrl+C 停止。" -ForegroundColor DarkGray

Push-Location (Join-Path $root "server")
try {
    & $python -m shedguard_server
}
finally {
    Pop-Location
}
