# 離線示範設定

[example.json](example.json) 對應 [synthetic.py](../../src/ms_assistant/synthetic.py) 的自製幾何畫面。尺寸為 420 × 720，套件欄位 `demo.offline` 只標記離線來源。示範工作不需要雷電或 ADB，程式在記憶體直接建立同類設定，無需載入此檔。

在專案根目錄執行以下命令，或按首頁的「播放兩場範例」。

```powershell
# 檢查合成畫面的辨識、動作及第二次勝利後的停止條件。
.\.venv\Scripts\python.exe -m ms_assistant demo --runs 2
```

| 畫面 | 預計動作 | 確認方式 |
|---|---|---|
| 第一場 `TURN_READY` | `SWIPE` | `IN_MOTION` 穩定出現，只等待動畫 |
| 第一場 `VICTORY` | `NEXT` | 計 1 勝，尚未達上限，進入 `RESULT_1` |
| `RESULT_1` | `NEXT` | 進入 `REPLAY_READY` |
| `REPLAY_READY` | `REPLAY` | 回到 `FRIEND_LIST` |
| `FRIEND_LIST` | `FRIEND` | 進入 `START_READY` |
| `START_READY` | `START` | 看到戰鬥畫面才建立第二場 |
| 第二場 `TURN_READY` | `SWIPE` | `IN_MOTION` 穩定出現，等待勝利 |
| 第二場 `VICTORY` | 停止 | 完成 2 / 2 場，已達上限 |

兩場共七筆模擬動作。每一筆都能在「工作紀錄」查看，並依場次篩選。這份設定含 `demo` 標記，模板與畫面也保有示範來源，無法直接套用到實際裝置。

檢視 JSON 時，`route` 是已確認的後繼頁面，`pages` 內的 `anchor` 是頁面模板、`targets` 是目標、`allowed` 是可點擊範圍。若有 `guards`，每個額外核對模板都要吻合。`strategy` 記錄手指拖曳參數，`relative` 提供相對座標供核對。JSON 內的 PNG 使用 Base64 儲存，修改設定請用校準精靈。

要建立實際關卡，請依[第一次取樣與校準說明](../../docs/GUIDE.md)開啟「建立關卡設定」，使用自己的原始截圖，另存至 `profiles/local/`。遊戲的解析度、操作位置與頁面順序都需實測。
