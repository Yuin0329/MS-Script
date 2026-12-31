# 從任意工作目錄執行。未傳入參數時開啟離線首頁，其他參數完整交給模組入口。
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    & '.\Start.cmd' --setup
    if ($LASTEXITCODE -ne 0) { throw '無法準備 Python 環境。' }
    & '.\.venv\Scripts\python.exe' -X utf8 -m ms_assistant @args
    # 在還原工作目錄前記下程式的結束代碼，讓呼叫端能判斷執行結果。
    $assistantExit = $LASTEXITCODE
}
finally {
    Pop-Location
}
exit $assistantExit
