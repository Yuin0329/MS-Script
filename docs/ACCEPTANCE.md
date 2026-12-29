# 0.1.0 驗收紀錄

2026-12-30，Windows 11 x64，組建 26300，專案內 CPython 3.12.15。可重現環境版本見 [requirements-tested.txt](requirements-tested.txt)。Qt 使用離屏平台與 150% 縮放，未實測桌面上的實體螢幕排列。開發過程未發送實機觸控。

## 離線檢查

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

## Windows 建置

PyInstaller 6.22.3 已產生視窗版資料夾。環境的 PowerShell 執行原則為 Restricted，兩份 PS1 以 PowerShell Parser 檢查，各 0 個語法錯誤。實際安裝、播放、建置分別使用 venv、Start.cmd 與 Python 模組入口，未變更執行原則。

```powershell
# 從專案根目錄執行。重複驗收請換用新的輸出資料夾。
$assistantIcon = (Resolve-Path -LiteralPath 'assets\MarbleAssistant.ico').Path
.\.venv\Scripts\python.exe -m PyInstaller --windowed --onedir --icon $assistantIcon --name MarbleAssistant --paths src --specpath build --distpath build\Verify scripts\launcher.py
Start-Process -FilePath '.\build\Verify\MarbleAssistant\MarbleAssistant.exe' -ArgumentList '--smoke-test' -WindowStyle Hidden -Wait
Get-Content -LiteralPath '.\build\Verify\MarbleAssistant\build-smoke.json' -Encoding UTF8
```

使用整理後的 `assets/MarbleAssistant.ico` 和 `scripts/launcher.py` 建置成功。封裝版離屏啟動後，透過首頁入口播放示範，返回碼 0，`build-smoke.json` 顯示 `ok=true`。工作紀錄最後狀態為 DONE、通關 2、原因「完成 2 / 2 場，已達上限」。未在第二台 Windows 電腦驗證。

## 實機證據與待驗收項目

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
