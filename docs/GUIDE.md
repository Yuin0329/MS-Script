# 彈珠周回助手操作手冊

[回到首頁](../README.md)

在 Windows 上用自己的模擬器截圖校準台版《怪物彈珠》單人關卡。程式預設開啟離線首頁。**第一次請先播放兩場範例，再從戰鬥中的單場開始校準。** 沒有模擬器或 ADB 也能播放示範、編輯 PNG、檢查辨識結果。

![彈珠周回助手的雙欄首頁](preview/home.png)

首頁參考 [UI Shelf](https://yuin0329.github.io/UI-Shelf/) 的分欄封面。用滑鼠或 Tab 選取目錄，右側圖號和下方提示會跟著切換。按 Enter 開啟選中的工作。右上角可切換明暗主題。

工作台左邊保留原圖比例，右邊顯示模式、場次和下一步。按「辨識細節」看判斷依據，將滑鼠停在分數上可檢查其他比對位置。最近三筆事件直接顯示，按「近期事件」展開完整紀錄。

[深色首頁](preview/dark.png) · [拖曳預覽](preview/demo.png) · [關卡校準](preview/editor.png) · [已框選的模板](preview/selection.png) · [兩場完成畫面](preview/done.png) · [全部畫面與前後對照](UI_REVIEW.md)

程式只處理你已開啟的固定關卡與現有隊伍。使用實際觸控前，請先查閱規格所列的[台版官方公告](https://www.monster-strike.com.tw/news/20261021_km.html)與[使用條款](https://www.monster-strike.com.tw/legal/)，了解模擬器及自動操作可能造成的帳號風險。示範圖全部由程式自製，尚無台版實機模板或通關成績。

## 1　安裝與啟動

**免安裝版**　將 `MonsterStrikeAssistant-v0.2.3-Windows-x64.exe` 放在可寫入的資料夾並雙擊，首次載入請稍候。程式會把紀錄和預設儲存位置放在 EXE 旁。升級時請保留原本的 `profiles/local/` 和 `runs/`。可用 `Get-FileHash` 比對同一版本的 `SHA256SUMS.txt`。

**原始碼版**

在可寫入的資料夾解壓縮專案。**雙擊 `Start.cmd`** 即可開啟。若已有 `.venv`，啟動器直接使用它。未建環境時會優先尋找已打包的程式，若兩者皆無，才嘗試以本機 Python 或 uv 建立環境並安裝一般依賴。首次下載套件需要網路。

已有打包版可直接開啟 `dist\MonsterStrikeAssistant\MonsterStrikeAssistant.exe`。請保留同一資料夾下的相依檔案，並放在可寫入的位置。離線播放不需要安裝 ADB。

若要自行安裝或開發，請在專案資料夾開啟 PowerShell。建議使用 64 位元 Python 3.12，也支援 3.11 與 3.13。已有可用環境時略過第一行。

```powershell
# 以 Python Launcher 建立獨立環境，再安裝應用程式與開發工具。
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m ms_assistant gui
```

只需要執行時可將 `".[dev]"` 改為 `.`。若沒有 Python Launcher 而已安裝 uv，可改用 `uv venv --python 3.12 --seed .venv` 建立環境。允許執行本機腳本的電腦也可用 `.\run.ps1` 或 `.\run.ps1 gui`。若 PowerShell 顯示 `Restricted`，用 `Start.cmd` 或直接執行上方的 Python 命令即可，無需變更執行原則。Windows PowerShell 透過管線顯示中文若有亂碼，請用 `.\.venv\Scripts\python.exe -X utf8 -m ms_assistant demo --runs 2`。

## 2　播放兩場範例

按「播放兩場範例」。左側會標出頁面特徵、操作位置與手指拖曳線，右側顯示辨識結果及下一步。觀察第一次勝利後的結算與再戰，第二次勝利會顯示「示範完成」與「完成 2 / 2 場，已達上限」。預覽下方可暫停、調速或按「下一格」逐張檢查。結束後選「返回首頁」或「再播一次」。

```powershell
# 快速執行同一段離線流程。允許執行腳本時也可用 .\run.ps1 demo --runs 2。
.\.venv\Scripts\python.exe -m ms_assistant demo --runs 2
```

範例全程只記錄預計動作。可在[示範設定說明](../profiles/demo/README.md)核對兩場間的狀態順序、七筆模擬動作及限制。

## 3　連接模擬器

連線依據是標準 `adb.exe` 列出的本機裝置。程式不會掃描連接埠，也不會自動執行 `adb connect`。不同模擬器及 Android 版本的前景資訊可能不同，目前未完成各品牌的實機驗證。

1. 開啟模擬器和遊戲，固定解析度與方向。依模擬器的設定啟用本機 ADB。可參考 [BlueStacks 5 設定](https://support.bluestacks.com/hc/zh-tw/articles/23925869130381)和[夜神 Nox 裝置查詢](https://support.bignox.com/zh-TW/regular/adb)。
2. 按「連接模擬器」，選擇 Android SDK Platform-Tools 或模擬器提供的 `adb.exe`。清單會尋找系統、SDK、雷電等常見路徑，找不到時按「瀏覽」。請使用標準檔名，不要將 `HD-Adb.exe` 或 `nox_adb.exe` 改名使用。
3. 按「重新整理」，依序號手選目標。只接受狀態為 `device` 的本機模擬器候選，例如 `emulator-5554` 或 `127.0.0.1:連接埠`。USB 手機、遠端位址、離線與未授權裝置不可選取。序號本身無法證明是哪台模擬器。
4. 核對畫面內容、前景套件、序號、原始寬高與方向。若看到啟動器、系統視窗或其他應用程式，先切回遊戲並重新擷取。確認無誤後按「確認並連接」。連接與擷取都只讀取畫面。

## 4　第一次取樣

按「建立關卡設定」，輸入易辨識的關卡名稱，核對套件，先選「戰鬥中」。可連線時選「擷取目前畫面」，再用上方工具逐頁擷取。已經有截圖時點畫布中央「匯入 PNG」，或將一張本機 PNG 拖到圖版上。用 Android 原始 PNG，避免桌面截圖、模擬器外框、縮圖或通訊軟體壓縮。

**第一輪先收前三列。** 在出手前按「暫存 5 秒」，再自己拉珠。程式會自此連續擷取約 5 秒，完成後可從上方清單挑選不同時點。暫存僅在記憶體，最多 30 張或 96 MiB，超出時先移除舊圖。要保存原圖請按「另存原圖」。

| 擷取時機 | 在精靈選擇 | 需要辨識的內容 |
|---|---|---|
| 可以拉珠時 | `TURN_READY` | 穩定的戰鬥介面與另一個可出手提示。換角色後再取樣。 |
| 珠子移動或敵方行動中 | `IN_MOTION` | 已出手後會顯示的明確特徵。只看回合提示消失可能誤判。 |
| 第一次穩定顯示勝利 | `VICTORY` | 可以區別勝敗的標誌。跑單場可只框此標誌，多場另框繼續按鈕。 |
| 已開啟指定關卡清單 | `QUEST_LIST` | 清單標題及指定關卡列，保留相鄰關卡作反例。 |
| 選擇好友 | `FRIEND_LIST` | 頁首、可選角色列。另取不可選、同名或找不到目標的樣本。 |
| 出擊確認 | `START_READY` | 核對關卡、固定隊伍、一般體力消耗與出擊按鈕。 |
| 每張中間結算頁 | `RESULT_1`、`RESULT_2` 等 | 每頁各自的識別特徵與繼續按鈕。 |
| 可以再次挑戰 | `REPLAY_READY` | 指定關卡的再戰入口，記下按下後實際前往哪一頁。 |
| 遇到敗北、補體、復活、付費、滿箱、公告或斷線 | `BLOCKED` | 每種不同視窗從「管理模板」選「新增阻擋頁」另存特徵。遇到再取樣，無需花費資源。 |

## 5　框選與驗證

在「01　關卡」選擇**起始位置**。首次單場可保留「戰鬥中」。若要從清單開始，選「關卡清單」，在展開的「清單與再戰路線」中填入實際經過的選角及出擊路線。多場請展開同一區，另填勝利到再次挑戰之間的結算頁數，兩端都不計入。若直接到再戰，填 0。再選擇再挑戰後的實際頁面。尚未確認的路線先保留空白。

按「下一步，選取特徵」進入「02　辨識」。選**取樣時機**，確認左圖上方的工具名稱，再按住滑鼠框選。

1. 框此頁獨有的穩定特徵，避開日期、倒數、名稱、動態傷害與發光邊緣。
2. 另框按鈕或可出手提示，兩個模板不要重疊。好友可依優先順序增加目標，優先候選有兩個相似位置時會停下。已出手與阻擋頁只需頁面特徵。
3. 需要點擊的頁面另框允許點擊區。命中中心必須落在其中。用「新增固定核對特徵」分別框隊伍、關卡、一般消耗等關鍵位置，所有核對特徵都要吻合。不要把通用「確定」當作頁面特徵。
4. 預設搜尋區比模板向外擴大 8 像素。若按鈕位置可能移動，調整搜尋區並保留含相似按鈕的反例。藍虛線表示搜尋區，綠框表示通過，橘虛線表示次佳位置，紅框表示未通過，黃圈是預計點擊位置。

在「03　拖曳」框**安全區**、點手指起點，再把按鈕等不可通過的位置加為禁區。先用固定角度，設定長度與手勢時間。0° 向右，90° 向下。檢查箭頭表示的手指移動方向。選用的「彈射預估」偏移角只影響顯示，需以實測校準。範圍取樣依種子、場次與回合重現角度。任何一段越界或穿越禁區會暫停。

在「04　驗證」用**其他時點的圖片**按「標為正例」或「標為反例」。建議每頁至少兩張獨立正例及兩張易混淆反例。模板原圖與重複圖片不列入。樣本不足顯示「待驗證」，與缺少必要模板分開列出。若驗證失敗，重新建立該頁特徵並重驗。修改模板或門檻會重設該頁驗證紀錄。

在「驗證」中可按「回到辨識」或「回到關卡」補齊缺件。按「儲存設定」檢查摘要，核對後按「選擇儲存位置」。可分次儲存未完成的草稿，再用「載入設定」繼續。設定會保存原始與相對座標、PNG 模板、16 × 24 色塊摘要及樣本指紋。寫入後先重新解碼檢查，通過才替換前一版。請將個人設定留在 `profiles/local/`。

## 6　只觀察

選定裝置及個人設定，回到設定中的起點，按「只觀察」，核對右側的裝置與「只預覽，不會操作」提示。自行操作遊戲，比對預計動作、實際後繼頁與框線位置。觀察模式不送觸控。若頁面、目標或方向有誤，先停止、修正設定並重做正反例驗證。

辨識使用 OpenCV 的 `TM_CCOEFF_NORMED`。預設相似門檻 0.90、最佳與次佳位置的最低分差 0.05，分數只適合比較同一模板內的不同位置。程式另檢查局部色差與畫面中央大幅變化。**未見過的彈窗仍可能漏判，戰鬥特效也可能誤觸阻擋。** 請用實際樣本驗證相似頁與額外消耗提示。相似分數無法推算通關率。

## 7　單步操作

準備好實際輸入時，選「單步操作」，核對啟動摘要的裝置、前景、關卡、角度、場數與期限。預設選擇「取消」。按「已核對，啟動」後，等畫面穩定，確認點位或線段後按「執行這一步」。每次只授權當前一個動作，送出前還會重新截圖複查。等畫面出現已出手、勝利或下一頁證據後，再檢查新提案。

## 8　跑一場

回到起點，將上限設為 **1 場**，按「開始周回」並核對摘要。從戰鬥開始時，第一次穩定辨識勝利即結束，停在勝利頁。多場僅在尚未達上限且完整路線已校準時才會點擊結算與再戰。正常出擊可能消耗體力。流程不涵蓋補體、復活、購買、抽卡、變更帳號、多人配對或自動捲動。

多開時按「＋ 新增工作」，為每台模擬器分別核對序號、前景、設定和場數。每個工作有自己的回合鎖與紀錄，可獨立停止。先驗證單台，其他執行個體也要逐台校準。相同序號只能有一個工作。Esc 與「全部停止」會取消所有分頁的工作。

## 9　暫停、停止與查看異常

「暫停」會撤銷輸入資格。恢復前核對最新畫面與待確認動作。右上角「停止」或 Esc 可停止工作。多開時用「停止此工作」結束目前分頁，或按右上角「全部停止」或 Esc 停止所有分頁。停止可以取消尚未送出的操作，已交給 Android 的手勢仍可能完成。遇到 ADB 逾時、斷線或前景改變，先人工檢查結果，確認目前位置再重新啟動，避免重複出手。

「更多」中的「辨識與紀錄設定」可調整後續工作的參數。初值如下。

| 項目 | 初值 | 判斷方式 |
|---|---:|---|
| 擷取間隔與穩定畫面 | 200 ms、3 張 | 以新擷取序號計算。阻擋、過期或前景異常立即生效。 |
| 動作回應期限 | 8 秒 | 需看到已確認的後繼畫面。ADB 命令回應成功仍需等待。 |
| 動畫期限 | 60 秒 | 只在確認進入移動或敵方行動後使用。 |
| 未知畫面期限 | 5 秒 | 第一張未知就停止提案，原有動作期限持續計時。 |
| 工作最長時間 | 30 分鐘 | 到期即停。 |
| 保留異常原圖 | 0 張 | 預設關閉。開啟後，保留上限由本機工作共用。 |

開啟「工作紀錄」，選工作與場次，停留在列上查看詳細資料。「匯出篩選結果」包含所有符合的紀錄，畫面最多顯示最近 1,000 筆。每次工作產生獨立的 `runs/*.jsonl`，記錄匿名裝置代號、模式、相對時間、分數、提案、待確認動作、回應、確認與停止原因。若寫入失敗會停止工作。選用的異常原圖存於 `runs/errors/`。這些資料與個人設定皆保留在本機，分享前請檢查圖片與模板是否包含個人資訊。

## 常見問題

| 現象 | 先做的檢查 |
|---|---|
| 尚未找到模擬器 | 確認模擬器已開機、本機 ADB 已連線。用下方唯讀命令檢查同一個 `adb.exe` 的清單。 |
| 沒有可連接的本機模擬器 | 清單有裝置但都無法使用。核對序號、狀態與授權，確認是本機模擬器後按「重新整理」。 |
| 一直 `UNKNOWN` | 核對原始尺寸與方向，確認已建立此頁及對應操作模板。用另一張 PNG 查看最佳與次佳框，排除倒數、特效或重複字樣，再調整搜尋區。 |
| 一直等待已出手 | 從暫存挑出拉珠後的連續畫面，確認 `IN_MOTION` 特徵能穩定出現。若畫面太短或擷取太慢，檢查擷取速度。勿藉由重送手勢解鎖。 |
| 預覽和點擊位置不同 | 停止後比對正確裝置、旋轉方向、模板命中中心與允許點擊區。以同尺寸的 Android 原圖重驗，勿手動乘上 Windows DPI 或模擬器視窗縮放比例。 |
| 登入、公告、付費或不同頁面被判成可操作 | 立即停止，另存成反例並新增阻擋特徵。縮小可點擊區，為目標頁補上獨立核對特徵。 |

```powershell
# 從檔案總管複製實際 adb.exe 路徑後貼入，僅列舉裝置。
$adbPath = (Read-Host '請輸入 adb.exe 完整路徑').Trim('"')
& $adbPath devices -l
```

## 回放、測試與打包

要離線檢查自己的連續畫面，將同尺寸 PNG 按順序命名為 `0001.png`、`0002.png` 等，保留每次擷取的原始檔案修改時間。離線載入關卡設定後，按場數旁的「回放 PNG」。已連接裝置時，從「更多」選「回放 PNG」。也可使用以下命令。回放按檔名字典順序讀取，以修改時間差推進虛擬時鐘，遇到時間倒退會停止。逐頁只存一張照片適合編輯模板，若要測試狀態切換，請保留足夠的連續畫面。

```powershell
# 將下列兩個範例路徑換成個人設定與 PNG 資料夾。
.\.venv\Scripts\python.exe -m ms_assistant replay ".\profiles\local\關卡一.json" ".\captures\第一場" --runs 1

# 執行離線測試，包含狀態機資料表、OpenCV 圖像、裝置替身與 GUI。
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests scripts
```

打包需安裝 `dev` 依賴。建立單檔發行版時，在 Windows x64 使用 `.\.venv\Scripts\python.exe -X utf8 scripts\release.py`。通過兩場示範後，EXE、校驗檔及第三方聲明會存入 `dist/releases/v版本號/`。為避免覆蓋同版發行檔，重建前請先將該版本資料夾移往備份位置。

建立資料夾版時，在允許執行腳本的 PowerShell 執行 `.\scripts\build.ps1`，輸出至 `dist\MonsterStrikeAssistant\`。交付時複製整個資料夾。打包程式以執行檔所在資料夾作為本機資料位置。

若本機限制執行 PowerShell 腳本，可用以下命令產生新版本。另建輸出目錄可避免覆蓋既有版本旁的個人設定與紀錄。

```powershell
# 將版本放在獨立資料夾，再用離屏介面自動播放兩場檢查封裝。
$releaseDir = Join-Path 'dist' (Get-Date -Format 'yyyyMMdd-HHmmss')
$versionFile = Join-Path (New-Item -ItemType Directory -Path $releaseDir).FullName 'version.txt'
$assistantName = & .\.venv\Scripts\python.exe -X utf8 scripts\release.py --onedir-info $versionFile
if ($LASTEXITCODE -ne 0) { throw '無法準備版本資訊。' }
$assistantIcon = (Resolve-Path -LiteralPath "assets\$assistantName.ico").Path
.\.venv\Scripts\python.exe -m PyInstaller --windowed --onedir --icon $assistantIcon --version-file $versionFile --name $assistantName --paths src --specpath build --distpath $releaseDir scripts\launcher.py
$releaseExe = Join-Path $releaseDir 'MonsterStrikeAssistant\MonsterStrikeAssistant.exe'
Start-Process -FilePath $releaseExe -ArgumentList '--smoke-test' -WindowStyle Hidden -Wait
Get-Content -Encoding UTF8 -LiteralPath (Join-Path $releaseDir 'MonsterStrikeAssistant\build-smoke.json')
```

本機測試環境使用 Python 3.12.15、NumPy 2.6.0、opencv-python-headless 4.14.0.94、PySide6-Essentials 6.12.1。開發工具為 pytest 9.2.0、pytest-qt 4.5.0、PyInstaller 6.22.3、Ruff 0.17.8。支援範圍見 [pyproject.toml](../pyproject.toml)。驗收結果與仍待實測的項目分別記在 [ACCEPTANCE.md](ACCEPTANCE.md)、[PROGRESS.md](PROGRESS.md)，版本變更見 [CHANGELOG.md](../CHANGELOG.md)。

## 接續開發

程式位於 [src/ms_assistant](../src/ms_assistant/)。`device.py` 和 `replay.py` 提供實機或離線畫面，`profiles.py` 管理校準資料，`controller.py` 依穩定狀態與單調時鐘產生提案，`engine.py` 整合辨識與規劃。`live.py` 隔離每台裝置，`executor.py` 負責實際輸入前的複查與取消，`journal.py` 儲存紀錄。`ui.py`、`editor.py` 與 `canvas.py` 負責介面、校準和座標換算。

- **擴充辨識**　實作 `vision.Recognizer`，經 `Engine(detector=...)` 注入。輸入 BGR 原圖與設定，回傳 `Recognition`，包含狀態、判斷原因、命中位置與可選目標。不確定時回傳 `UNKNOWN` 或 `BLOCKED`。
- **擴充彈射**　實作 `strategy.Planner`，經 `Engine(planner=...)` 注入。以策略、場次和回合產生不可變的 `Gesture`。若需即時戰場資訊，可由辨識器提供同一工作階段的觀測資料。新策略必須保留安全區、禁區與末端複查，禁止在策略內直接操作裝置。
- **新增回歸案例**　把狀態序列補到 [tests/cases.csv](../tests/cases.csv)，另以合成圖或本機 PNG 覆蓋視覺誤判。實際樣本、模板與執行紀錄請保留在版本控制以外。
