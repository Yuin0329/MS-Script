# 驗收紀錄

## 0.2.3　Monster Strike Assistant

2027-01-01，Windows x64。100%、125%、150% 三種縮放各通過 149 項測試。Ruff 檢查與格式通過。重新核對十頁離線圖版的來源指紋，範例的辨識模板與操作範圍保持一致。

本機依執行原則以 PowerShell 語法分析器檢查 `build.ps1`，使用手冊中的 PyInstaller 命令驗收資料夾版。單檔版與資料夾版均完成兩場示範、七筆模擬動作。檔案總管的產品名稱為 `Monster Strike Assistant`，原始檔名與各自 EXE 相符，產品版本均為 `0.2.3`。

## 0.2.2　連接模擬器

2027-01-01，Windows x64。100%、125%、150% 三種縮放各通過 147 項測試，Ruff 檢查與格式通過。命令列與 Windows 單檔版均完成兩場示範、七筆模擬動作。

以替身模擬 `emulator-5554`、IPv4 與 IPv6 回送位址、`localhost` 及多種本機連接埠。分別檢查唯讀預覽、未授權提示、清單空白、非標準檔名及裝置切換。未連接實際模擬器，不能由這些結果推定特定品牌或版本可以通關。

## 0.2.1　霧藍配色

2027-01-01，Windows x64。更新首頁球體、圖記、校準入口和應用程式圖示。新增球體對相鄰底色、箭頭與紋路的對比檢查，明暗兩套均超過 3∶1。未變更辨識、動作授權或合成示範原圖。

- 在 Qt 離屏平台以 100%、125%、150% 各跑完 139 項測試。Ruff 檢查與格式驗證通過。
- 三組尺寸各重拍 40 張截圖，核對[新版圖集](UI_REVIEW.md)和十張原尺寸對照圖。圖集 ZIP 共 51 個檔案，逐一解壓核對通過。
- 命令列與打包後的 EXE 均完成兩場、七筆模擬動作。複製到空目錄重驗及 SHA-256 比對通過。本版未連接雷電。

GitHub Actions 在 Windows 上重新建置，執行測試與兩場離線示範後才發布。公開 EXE 請以 [v0.2.1 發行頁](https://github.com/Yuin0329/MS-Script/releases/tag/v0.2.1) 同批產生的 `SHA256SUMS.txt` 核對。本機另行建置的檔案可能有不同雜湊值。

## 0.2.0　本機介面版

2027-01-01 在 Windows x64 執行。使用 Qt 離屏平台、合成畫面與替身裝置。三個倍率各在獨立程序執行完整回歸，未啟動實機輸入。版面截圖、各尺寸及對比值見[介面審查](UI_REVIEW.md)。

| 檢查 | 結果 |
|---|---|
| pytest，100%、125%、150% | 各 139 項通過，無失敗或跳過 |
| Ruff 檢查與格式 | 39 個 Python 檔案通過 |
| `Start.cmd demo --runs 2` | 虛擬時間 9.40 秒，七筆模擬動作，第二次勝利即停止 |
| Qt 截圖 | 九組尺寸與倍率，每組 20 頁各兩色，共 360 張。逐一解碼並核對主畫面實體尺寸 |
| 原圖與對照圖 | 明暗主題下檢查原圖、目標中心與框選座標。十張前後圖的兩側均與來源截圖逐像素一致 |
| Windows 單檔封裝 | 建置時完成離屏檢查。交付檔再複製至空目錄執行 `--smoke-test`，結果 `DONE`，2 場、7 筆 |
| 完整性 | 重新計算 EXE 與第三方聲明的 SHA-256，均與同目錄的 `SHA256SUMS.txt` 一致 |

驗收動作依序為 `SWIPE → NEXT → NEXT → REPLAY → FRIEND → START → SWIPE`。新測試包含鍵盤目錄、預設取消、長名稱、單張 PNG 拖放、明暗配色、控制列穩定性、裝置清單重整與紀錄篩選。

```powershell
# 在專案根目錄執行。每個倍率使用新的 Qt 程序。
$env:QT_QPA_PLATFORM = 'offscreen'
foreach ($scale in '1', '1.25', '1.5') {
    $env:QT_SCALE_FACTOR = $scale
    .\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short
    if ($LASTEXITCODE -ne 0) { throw "測試失敗，倍率 $scale" }
}
.\.venv\Scripts\python.exe -m ruff check src tests scripts
.\.venv\Scripts\python.exe -m ruff format --check src tests scripts
.\Start.cmd demo --runs 2
```

本次以 `scripts/release.py` 建立 `dist/releases/v0.2.0/MarbleAssistant-v0.2.0-Windows-x64.exe`。檔案版本 0.2.0，90,467,581 位元組，未簽章，未上傳。既有同版目錄會阻止重複建置。手動重驗請複製 EXE 到全新的可寫目錄，避免與個人工作紀錄混用。

EXE SHA-256 為 `db84fcf81ce0782d7d816c320aea117aae4e2dbda0a1935926390ad4f7c993cf`。

本版未連接雷電、未使用遊戲截圖，也未測試跨實體螢幕移動、原生檔案選擇器或另一台電腦上的首次啟動。以下為 0.1.0 的歷史測試，裝置查詢只代表當時狀況。

## 0.1.0　原版驗收

2026-12-30，Windows 11 x64，組建 26300，專案內 CPython 3.12.15。可重現環境版本見 [requirements-tested.txt](requirements-tested.txt)。Qt 使用離屏平台與 150% 縮放，未實測桌面上的實體螢幕排列。開發過程未發送實機觸控。

### 離線檢查

```powershell
# 在專案根目錄執行。兩個 Qt 環境變數只設定在目前 PowerShell 工作階段。
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_SCALE_FACTOR = '1.5'
.\.venv\Scripts\python.exe -m pytest -q --tb=short
.\.venv\Scripts\python.exe -m ruff check src tests scripts
.\.venv\Scripts\python.exe -m ruff format --check src tests scripts
.\Start.cmd demo --runs 2
```

如要開啟可見的 GUI，另開未設定 `QT_QPA_PLATFORM` 的 PowerShell 或直接雙擊啟動程式。

| 類別 | 檢查檔案或命令 | 通過 | 失敗 | 證據與終止條件 |
|---|---|---:|---:|---|
| 合成控制器 | test_controller.py、cases.csv | 20 | 0 | 含 T01～T12，重複可出手、孤立勝利、結果未明、未知畫面和停止均符合規格 |
| 合成影像與回放 | test_vision.py、test_replay.py | 13 | 0 | T02、T04、T10 逐張跑 OpenCV，另測壞模板、次佳候選、遮罩、阻擋、核對特徵與時間差 |
| 座標與拖曳 | test_strategy.py | 15 | 0 | 中心映射、四向線段、固定種子、越界與禁區 |
| 裝置與輸出替身 | test_device.py、test_executor.py | 34 | 0 | 手機及非本機位址排除、前景解析、損壞 PNG、二次截圖、取消與逾時 |
| 工作與多開 | test_live.py | 19 | 0 | 額外確認幀、兩頁結算、雙機互停隔離、取消後丟棄遲到的勝利、故障停止與異常截圖 |
| 紀錄 | test_journal.py | 3 | 0 | 匿名序號、獨立檔案、選用原圖輪替 |
| Qt 離屏 | test_editor.py、test_ui.py | 12 | 0 | 框選、分步校準、兩場示範、展開細節、離線返回、多工作按鈕、紀錄篩選、慢速複查時按停止、Esc、關閉視窗 |
| 合計 | pytest | **116** | **0** | 9.76 秒，Ruff 檢查與 31 個 Python 檔案格式檢查亦通過 |

`Start.cmd demo --runs 2` 與模組入口皆可播放兩場，七筆模擬動作依序為 SWIPE、NEXT、NEXT、REPLAY、FRIEND、START、SWIPE。第二次 VICTORY 穩定時停止。本機紀錄位於 `runs/`，不隨原始碼發佈。範例 JSON 重新載入後，十個已建模頁面均辨識為各自的狀態，另有 UNKNOWN 負例。

### Windows 建置

PyInstaller 6.22.3 已產生視窗版資料夾。環境的 PowerShell 執行原則為 Restricted，兩份 PS1 以 PowerShell Parser 檢查，各 0 個語法錯誤。實際安裝、播放、建置分別使用 venv、Start.cmd 與 Python 模組入口，未變更執行原則。

```powershell
# 從專案根目錄執行。重複驗收請換用新的輸出資料夾。
$assistantIcon = (Resolve-Path -LiteralPath 'assets\MonsterStrikeAssistant.ico').Path
.\.venv\Scripts\python.exe -m PyInstaller --windowed --onedir --icon $assistantIcon --name MonsterStrikeAssistant --paths src --specpath build --distpath build\Verify scripts\launcher.py
Start-Process -FilePath '.\build\Verify\MonsterStrikeAssistant\MonsterStrikeAssistant.exe' -ArgumentList '--smoke-test' -WindowStyle Hidden -Wait
Get-Content -LiteralPath '.\build\Verify\MonsterStrikeAssistant\build-smoke.json' -Encoding UTF8
```

使用專案圖示和 `scripts/launcher.py` 建置成功。封裝版離屏啟動後，透過首頁入口播放示範，返回碼 0，`build-smoke.json` 顯示 `ok=true`。工作紀錄最後狀態為 DONE、通關 2、原因「完成 2 / 2 場，已達上限」。未在第二台 Windows 電腦驗證。

### 實機證據與待驗收項目

| 場景 | 環境與步驟 | 通過／失敗 | 目前結果 |
|---|---|---|---|
| 使用者截圖回放 | 個人設定及 PNG 序列，見[操作手冊](GUIDE.md)的 replay 命令 | 未執行 | 樣本 0 張，未量測辨識率 |
| ADB 清單 | 下方本機唯讀命令 | 1／0 | 啟動本機 ADB 後回傳成功，清單空白 |
| 雷電唯讀觀察 | 在 GUI 手選雷電序號、核對前景、按「只觀察」 | 未執行 | 0 台可用裝置，未驗證雷電的實際前景格式、截圖延遲或原圖尺寸 |
| 真機輸入 | 由使用者核對後啟動單步，再限一場 | 未執行 | 0 筆實機觸控，沒有實機通關結論。多開只驗證替身 |

```powershell
# 依本機安裝位置選擇 ADB，只列出裝置。
$adbPath = (Read-Host '請輸入 adb.exe 完整路徑').Trim('"')
& $adbPath devices -l
```

當時僅找到雷電多開器，使用已安裝的 Google Play Games ADB 查詢清單。未猜連接埠、開啟遠端連線或操作遊戲帳號。
