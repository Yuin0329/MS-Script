# 建立免安裝的 Windows 資料夾版。僅使用專案虛擬環境，不改變執行原則。
$ErrorActionPreference = 'Stop'
# 由 scripts 資料夾定位專案根目錄，所有相對路徑都以根目錄為準。
$projectRoot = Split-Path -LiteralPath $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    & '.\Start.cmd' --setup
    if ($LASTEXITCODE -ne 0) { throw '無法準備 Python 環境。' }
    $assistantPython = '.\.venv\Scripts\python.exe'
    & $assistantPython -c "import importlib.util as u,sys;sys.exit(u.find_spec('PyInstaller') is None)"
    if ($LASTEXITCODE -ne 0) {
        & $assistantPython -m pip install -e '.[dev]'
        if ($LASTEXITCODE -ne 0) { throw '安裝建置依賴失敗。' }
    }
    # 先輸出至新目錄。重新建置時只更新封裝檔案，保留程式旁的關卡設定和本機紀錄。
    $assistantStage = Join-Path 'build' ([guid]::NewGuid().ToString('N'))
    # PyInstaller 從 spec 所在位置尋找圖示，先轉成絕對路徑。
    $assistantIcon = (Resolve-Path -LiteralPath 'assets\MarbleAssistant.ico').Path
    & $assistantPython -m PyInstaller --windowed --onedir --icon $assistantIcon --name MarbleAssistant --paths src --specpath build --distpath $assistantStage scripts\launcher.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller 建置失敗。' }
    $assistantBundle = Join-Path $assistantStage 'MarbleAssistant'
    $assistantOutput = Join-Path $projectRoot 'dist\MarbleAssistant'
    New-Item -ItemType Directory -Path $assistantOutput -Force | Out-Null
    Get-ChildItem -LiteralPath $assistantBundle -Force | Copy-Item -Destination $assistantOutput -Force -Recurse
    Write-Host '已完成 dist\MarbleAssistant\MarbleAssistant.exe。移至其他電腦時請一併複製整個資料夾。'
}
finally {
    Pop-Location
}
