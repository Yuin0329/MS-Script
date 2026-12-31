# 彈珠周回助手 · MS-Script

台版《怪物彈珠》的 Windows 桌面工具。支援雷電模擬器截圖、框選模板、離線回放與單人限場周回。預設離線，示範使用自製圖形。

![彈珠周回助手首頁](docs/preview/home.png)

[深色首頁](docs/preview/dark.png) · [工作台前後對照](docs/preview/compare/demo.png) · [框選範例](docs/preview/selection.png) · [介面圖集](docs/UI_REVIEW.md)

## Windows x64 免安裝版

下載 **[v0.2.1 霧藍版 EXE](https://github.com/Yuin0329/MS-Script/releases/download/v0.2.1/MarbleAssistant-v0.2.1-Windows-x64.exe)**，放到可寫入的資料夾後雙擊開啟。選「播放兩場範例」，不用安裝 Python 或雷電即可試用。[發行說明與 SHA-256 校驗檔](https://github.com/Yuin0329/MS-Script/releases/tag/v0.2.1)

從原始碼啟動時，請先安裝 Python 3.12 或 uv，再雙擊 `Start.cmd`。首次啟動會自動下載依賴。

## 連接雷電

選「連接雷電」並核對裝置與畫面。在「建立關卡設定」擷取可出手、移動中及勝利畫面，框選特徵與拖曳範圍。先用「只觀察」核對結果，再自行決定是否啟動「單步操作」或跑一場。按 **Esc** 停止全部工作，異常可查「工作紀錄」。

實際關卡需自行校準，目前僅完成離線驗收。使用前請留意[官方公告](https://www.monster-strike.com.tw/news/20261021_km.html)所列的帳號風險。

[操作與疑難排解](docs/GUIDE.md) · [開發指引](agent.md) · [驗收紀錄](docs/ACCEPTANCE.md) · [版本紀錄](CHANGELOG.md)
