"""每次執行獨立的本機 JSONL。紀錄寫入有誤時回報上層，禁止繼續送出觸控。"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Self

import cv2
import numpy as np

_MASK = secrets.token_bytes(16)  # 僅在同次程式執行期間可關聯同一台裝置。
_SNAPSHOTS = Lock()


class Journal:
    """背景工作專用。一個工作一檔，檔名不含關卡名稱、帳號或裝置序號。"""

    def __init__(
        self, mode: str, serial: str, session_id: str, root: Path = Path("runs"), keep: int = 0
    ):
        if mode not in {"demo", "replay", "observe", "step", "run"}:
            raise ValueError("未知的紀錄模式。")
        if type(keep) is not int or keep < 0:
            raise ValueError("異常圖片保留數量須為非負整數。")
        self.keep = keep
        self._serial = serial if mode in {"observe", "step", "run"} else ""
        self._alias = hashlib.blake2s(serial.encode(), key=_MASK, digest_size=6).hexdigest()
        self._meta = {"mode": mode, "device": self._alias, "session_id": session_id}
        self._started = time.monotonic()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.path = Path(root) / f"{stamp}-{mode}-{secrets.token_hex(4)}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._stream = self.path.open("x", encoding="utf-8", newline="\n")

    def _redact(self, value):
        # 只處理字串值，避免把數字、識別欄位或 JSON 符號一併取代。
        if isinstance(value, str):
            if value == self._serial:
                return self._alias
            return value.replace(self._serial, self._alias) if len(self._serial) >= 4 else value
        if isinstance(value, dict):
            return {key: self._redact(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._redact(item) for item in value]
        return value

    def write(self, **fields) -> None:
        # 固定欄位由本工作階段設定。禁止呼叫端覆寫模式或輸入實際序號。
        fields.pop("serial", None)
        fields.update(self._meta)
        fields.setdefault("t", round(time.monotonic() - self._started, 4))
        # 一併清除例外訊息與巢狀資料中的裝置字串。
        record = self._redact(fields) if self._serial else fields
        line = json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        self._stream.write(line + "\n")
        self._stream.flush()
        # 待確認動作必須先落盤，呼叫端接到寫入錯誤就停止。
        if fields.get("action_id") or fields.get("action"):
            os.fsync(self._stream.fileno())

    def snapshot(self, image: np.ndarray) -> Path | None:
        """保留上限跨工作階段計算，僅移除本程式命名的異常截圖。"""
        if not self.keep:
            return None
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise OSError("異常截圖編碼失敗。")
        with _SNAPSHOTS:
            folder = self.path.parent / "errors"
            folder.mkdir(exist_ok=True)
            path = folder / f"ms-{time.time_ns():020d}-{secrets.token_hex(6)}.png"
            with path.open("xb") as stream:
                stream.write(encoded.tobytes())
            # 固定長度的時間前綴可直接排序，不會碰到使用者自行命名的其他圖片。
            pattern = "ms-" + "[0-9]" * 20 + "-" + "[0-9a-f]" * 12 + ".png"
            for item in sorted(folder.glob(pattern))[: -self.keep]:
                item.unlink(missing_ok=True)
        self.write(event="snapshot", image=path.relative_to(self.path.parent).as_posix())
        return path

    def close(self) -> None:
        self._stream.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
