# MS-Script 開發指引

維護 Windows 上的繁體中文桌面程式「彈珠周回助手」。先讀[開發規格](docs/specs/02_MS_LDPLAYER_SPEC.md)與[目前進度](docs/PROGRESS.md)，再確認工作區變更。優先維持單開、單場可驗證。

## 工作原則

- 以繁體中文撰寫文件與程式註解，使用英文識別字。說明座標轉換、狀態切換、取消及逾時的原因。
- 開發驗收只用合成畫面、替身裝置和離線回放。實機送出觸控須由使用者在介面選定裝置、設定和場數後主動啟動。
- 同一回合只提出一次拖曳。送出前複查前景、原始尺寸、辨識結果與取消狀態。結果不明或逾時不重送。達場次上限即停在勝利頁。
- 保持首頁精簡、繁中明暗主題與常駐停止鍵。長時間擷取和辨識放在背景執行，Esc 先撤銷所有工作的輸入資格。

## 從哪裡改

主要程式位於 [src/ms_assistant](src/ms_assistant/)。

| 工作 | 模組 |
|---|---|
| 工作台、框選與校準 | `ui.py`、`editor.py`、`canvas.py` |
| 色票、圖版、目錄與控制項 | `style.py`、`cover.py`、`press.py`、`widgets.py`、`connection.py` |
| 影像與設定 | `device.py`、`replay.py`、`synthetic.py`、`profiles.py` |
| 辨識、決策與彈射 | `vision.py`、`controller.py`、`strategy.py`、`engine.py` |
| 多開、輸入與紀錄 | `live.py`、`executor.py`、`journal.py` |

新辨識器或彈射策略透過 `Engine` 注入，保留 `executor.py` 的最終核對。回歸案例放在 [tests](tests/)，狀態序列可加入 [cases.csv](tests/cases.csv)。

## 本機驗證

在專案根目錄開啟 PowerShell。首次開發先準備環境。

```powershell
.\Start.cmd --setup
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

每次修改後執行相關測試，提交前執行完整檢查。

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests scripts
.\.venv\Scripts\python.exe -m ruff format --check src tests scripts
.\Start.cmd demo --runs 2
```

示範應記錄七筆模擬動作並完成兩場。改動打包路徑時，依[驗收紀錄](docs/ACCEPTANCE.md)重建並執行 `--smoke-test`。將離線與實機結果分開記錄。

變更畫面時，依[介面驗收](docs/UI_REVIEW.md)用 `scripts/preview.py` 產出合成截圖，再用 `scripts/proof.py` 對照。只以原始像素進行辨識，圖說與標記留在繪圖層。同步核對 `docs/preview/index.html` 的路徑。

## 提交前

- 所有 Git 提交標題只寫 `v` 加上 [pyproject.toml](pyproject.toml) 的 `project.version`，例如 `v0.2.2`。同一版本的多次提交沿用相同標題。變更說明放在提交內文或 [CHANGELOG](CHANGELOG.md)。
- 同步更新 [README](README.md)、[操作手冊](docs/GUIDE.md)、[進度](docs/PROGRESS.md)與 [CHANGELOG](CHANGELOG.md) 中受影響的內容。
- 執行 `git diff --cached --check` 並核對檔案清單。只收錄合成範例與公開預覽。個人設定、裝置識別碼、原始截圖、執行紀錄、虛擬環境及封裝產物留在本機。
