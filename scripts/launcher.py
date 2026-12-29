"""Windows 封裝入口。一般啟動只開離線首頁，建置檢查在離屏環境執行。"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path


def main() -> int:
    # 原始碼放在 scripts，封裝後則將工作資料存放在執行檔旁。
    root = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[1]
    )
    os.chdir(root)
    if sys.argv[1:] != ["--smoke-test"]:
        from ms_assistant.ui import launch

        return launch()

    # 必須在匯入 Qt 前指定離屏外掛。檢查與實際 GUI 使用同一個入口與離線回放。
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.argv = sys.argv[:1]
    report = {"mode": "offline", "planned_runs": 2, "ok": False, "exit_code": 1}
    destination = root / "build-smoke.json"
    try:
        from ms_assistant.ui import launch

        result = launch(smoke=True)
        if type(result) is not int:
            raise RuntimeError("離屏檢查沒有回傳有效的結束碼。")
        report.update(ok=result == 0, exit_code=result)
    except Exception:  # noqa: BLE001
        # 這是無主控台的建置驗收邊界，連同模組缺失、外掛與未知故障都需寫入失敗報告。
        report["error"] = traceback.format_exc()
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
