# 介面審查　0.2.2

2027-01-01　Windows x64 · PySide6 · 本機離線驗收

開啟 [index.html](preview/index.html) 可在本機切換明暗模式、新版和前後對照。用左右鍵切換畫面，點圖片檢查原尺寸，Esc 還原。直接瀏覽原始碼時可從下表開啟 PNG。

## 霧藍配色

在相同的首頁比較霧藍、灰靛與藍綠後，選用霧藍搭配松綠操作色。淺色球體 `#607F96` 搭配紙白細線，深色球體 `#68869D` 搭配深墨綠細線，兩版箭頭與球面的對比都超過 3∶1。示範圖片、校準原圖及辨識用的次佳位置標記保留原色。

## 畫面索引

| 畫面 | 淺色 | 深色 | 0.1.0 與 0.2.2 |
|---|---|---|---|
| 首頁目錄 | [淺色](preview/home.png) | [深色](preview/dark.png) | [淺色對照](preview/compare/home.png) · [深色對照](preview/compare/home-dark.png) |
| 鍵盤焦點 | [淺色](preview/focus.png) | [深色](preview/focus-dark.png) | — |
| 示範播放 | [淺色](preview/demo.png) | [深色](preview/demo-dark.png) | [淺色對照](preview/compare/demo.png) · [深色對照](preview/compare/demo-dark.png) |
| 展開辨識與事件 | [淺色](preview/expanded.png) | [深色](preview/expanded-dark.png) | — |
| 多工作分頁 | [淺色](preview/multi.png) | [深色](preview/multi-dark.png) | — |
| 暫停播放 | [淺色](preview/paused.png) | [深色](preview/paused-dark.png) | — |
| 示範完成 | [淺色](preview/done.png) | [深色](preview/done-dark.png) | [淺色對照](preview/compare/done.png) · [深色對照](preview/compare/done-dark.png) |
| 工作紀錄 | [淺色](preview/history.png) | [深色](preview/history-dark.png) | — |
| 辨識與紀錄設定 | [淺色](preview/preferences.png) | [深色](preview/preferences-dark.png) | — |
| 未找到裝置 | [淺色](preview/connection.png) | [深色](preview/connection-dark.png) | — |
| 校準入口 | [淺色](preview/editor.png) | [深色](preview/editor-dark.png) | [淺色對照](preview/compare/editor.png) · [深色對照](preview/compare/editor-dark.png) |
| 框選模板 | [淺色](preview/selection.png) | [深色](preview/selection-dark.png) | [淺色對照](preview/compare/selection.png) · [深色對照](preview/compare/selection-dark.png) |
| 設定拖曳 | [淺色](preview/gesture.png) | [深色](preview/gesture-dark.png) | — |
| 驗證與缺件 | [淺色](preview/validation.png) | [深色](preview/validation-dark.png) | — |
| 儲存摘要 | [淺色](preview/save.png) | [深色](preview/save-dark.png) | — |
| 關卡路線 | [淺色](preview/route.png) | [深色](preview/route-dark.png) | — |
| 載入設定 | [淺色](preview/ready.png) | [深色](preview/ready-dark.png) | — |
| 啟動核對 | [淺色](preview/confirm.png) | [深色](preview/confirm-dark.png) | — |
| 只觀察 | [淺色](preview/observe.png) | [深色](preview/observe-dark.png) | — |
| 未知畫面 | [淺色](preview/unknown.png) | [深色](preview/unknown-dark.png) | — |

對照圖以相同的 1070 × 800 視窗、100% 倍率、相同主題與測試內容擷取。左側使用改版前的程式，右側使用新版程式。工作台固定在第二場可出手的同一幀，校準圖使用相同的合成圖片與矩形。每張 2224 × 928，兩側均保留原始尺寸，未調整色彩。實際執行時間戳記依各自工作產生。

## 0.2.0 版面精修與逐輪審查

1. **構圖與層級**　先檢視原有五張預覽，再以原程式補拍相同操作狀態。首輪工作台的主狀態、操作和事件擠在右欄上方，預覽下方的控制較分散。改為一組播放控制與右側狀態欄，保留三筆最新事件，將分數、下一頁和完整紀錄收在可展開的列。首頁移除預設出現的雙重焦點。
2. **字體與操作**　檢視 960 × 640 緊湊版及 1440 × 900 寬版。外軌穿過圖號，長關卡名稱在核對視窗中顯示不完整。調整軌道、圖號與定位星的位置，擴充核對欄並為超長值保留捲動。切換目錄只移動箭頭，移出後恢復鍵盤選項。保留獨立停止鍵及預設取消。
3. **明暗逐頁核對**　擷取並逐組檢視表列 20 個畫面的明暗版本。標準寬度下拖曳圖說曾蓋到球體，分頁關閉圖示也過於突出。圖說優先排進預覽側邊，保留箭頭和目標中心。分頁關閉改用細線，完整事件可用到右欄底端，超過一分鐘的倒數改以分秒呈現。
4. **修正後複查**　九組尺寸和倍率重新擷取，以圖檢視主要修正、緊湊表單、寬版圖文比例及十張前後對照。校準精靈在矮視窗允許表單垂直捲動，圖版、步驟與底部導覽不隨表單移動。個別長名稱在工作台以省略號顯示，停留可查看全文。

## 尺寸與色彩

0.2.2 統一使用「連接模擬器」，重拍 960 × 640（125%）、1070 × 800（100%）與 1440 × 900（150%）三組校樣。其餘尺寸的截圖紀錄來自 0.2.0。

下表左欄為 Qt 邏輯像素，其餘為主視窗擷取的實體像素。對話框各自依內容排版。九組均完成雙主題擷取，另以測試檢查待命控制、焦點、明細展開及長名稱時的幾何位置。

| 視窗 | 100% | 125% | 150% |
|---|---|---|---|
| 960 × 640 | 960 × 640 | 1200 × 800 | 1440 × 960 |
| 1070 × 800 | 1070 × 800 | 1338 × 1000 | 1605 × 1200 |
| 1440 × 900 | 1440 × 900 | 1800 × 1125 | 2160 × 1350 |

刊頭與主狀態優先使用 Noto Serif TC，表單採微軟正黑體 UI，序號用 Georgia 斜體，主要數值使用 Consolas。色票集中在 [style.py](../src/ms_assistant/style.py)，插畫及圖示以 QPainter 繪製。下表為 [test_palette.py](../tests/test_palette.py) 所列色組的最低對比值，採 sRGB 相對亮度計算。

| 色組 | 淺色 | 深色 |
|---|---:|---:|
| 文字對背景、局部底色與懸停底色 | 5.02∶1 | 5.53∶1 |
| 主按鈕文字對一般、移入和按下底色 | 7.31∶1 | 6.85∶1 |
| 必要控制框線對背景和局部底色 | 3.28∶1 | 3.44∶1 |

## 如何重拍

以下命令使用專案虛擬環境。擷取程式在獨立暫存目錄內執行並禁止 ADB，使用實際 Qt 元件與合成輸入。裝置名稱、套件與路線均為測試資料。啟動核對只開啟後取消，觀察替身沒有觸控介面。

```powershell
# 輸出雙主題 PNG 和並排巡檢圖。
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_SCALE_FACTOR = '1'
.\.venv\Scripts\python.exe -B -X utf8 scripts\preview.py build\review --size 1070x800
.\.venv\Scripts\python.exe -B -X utf8 scripts\proof.py build\review build\sheets
# 比對時另備同尺寸、同場景的舊版截圖資料夾。
.\.venv\Scripts\python.exe -B -X utf8 scripts\proof.py build\review build\compare --before build\before-ui\plates
```

`build/` 內為本機校樣，不隨原始碼保存。擷取工具產生的深色首頁為 `home-dark.png`，正式圖集沿用 `dark.png`。視窗內容已透過 Qt 離屏檢查，原生檔案選擇器、真實多螢幕切換與遊戲畫面仍待實機驗證。完整結果見[驗收紀錄](ACCEPTANCE.md)。
