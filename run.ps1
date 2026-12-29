# 從任意工作目錄執行。未傳入參數時開啟離線首頁，其他參數完整交給模組入口。
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    & '.\Start.cmd' --setup
    if ($LASTEXITCODE -ne 0) { throw '無法準備 Python 環境。' }
    & '.\.venv\Scripts\python.exe' -X utf8 -m ms_assistant @args
    $assistantExit = $LASTEXITCODE
}
finally {
    Pop-Location
}
exit $assistantExit
