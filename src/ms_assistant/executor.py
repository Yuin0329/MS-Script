"""所有實機觸控的共同出口。離線回放及純觀察不建立實機輸出器。"""

from __future__ import annotations

import math
import subprocess
import time
from collections.abc import Callable
from threading import Event, Lock
from typing import Protocol

from .device import MAX_AGE, Adb, DeviceError, Frame


class ActionSpec(Protocol):
    """只依賴不可變的動作資料，不在送出時重新抽角度或變更座標。"""

    id: str
    kind: str
    start: tuple[int, int]
    end: tuple[int, int] | None
    duration: int


class Gate:
    """每個工作階段持有獨立、不可復原的停止旗標。"""

    def __init__(self):
        self._cancel = Event()
        self._lock = Lock()
        self._deadline: float | None = None

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def cancel(self) -> None:
        # 先中斷所有等候，再與正在建立子程序的瞬間同步，不等 ADB 指令回傳。
        self._cancel.set()
        with self._lock:
            pass

    def wait(self, timeout: float) -> bool:
        return self._cancel.wait(timeout)

    def check(self) -> None:
        if self.cancelled:
            raise DeviceError("已停止，此工作階段的觸控資格已撤銷。")
        if self._deadline is not None and (
            not math.isfinite(self._deadline) or time.monotonic() >= self._deadline
        ):
            raise DeviceError("工作、動作或複查畫面已超過期限，已取消觸控。")

    def launch(self, start: Callable[[], subprocess.Popen]) -> subprocess.Popen:
        # 取得鎖之前已被取消的工作絕不能在使用者停止後啟動。
        with self._lock:
            self.check()
            return start()


class Executor:
    """序號、畫面及提案只要有一項不符，即撤銷資格，絕不嘗試補送。"""

    def __init__(self, device: Adb, gate: Gate):
        self.device = device
        self.gate = gate
        self._serial = device.serial
        self._used: set[str] = set()
        self._busy = Lock()
        self._last = -1

    def _check(self, frame: Frame) -> None:
        self.gate.check()
        if not self._serial or frame.serial != self._serial or self.device.serial != self._serial:
            raise DeviceError("工作階段的裝置不符。")
        if not frame.package or not 0 <= time.monotonic() - frame.at <= MAX_AGE:
            raise DeviceError("前景不明或畫面過期。")

    def send(
        self,
        action: ActionSpec,
        previous_frame: Frame,
        verify: Callable[[Frame], bool],
        deadline: float | None = None,
    ) -> Frame:
        """回傳複查畫面。使用者需看見不同的穩定後繼畫面，才能確認動作生效。"""
        if not self._busy.acquire(blocking=False):
            self.gate.cancel()
            raise DeviceError("前一動作尚未完成，已取消重疊請求。")
        try:
            self.gate._deadline = deadline
            self._check(previous_frame)
            if not action.id or action.id in self._used or previous_frame.seq <= self._last:
                raise DeviceError("動作或畫面已使用，禁止重送。")
            self._used.add(action.id)  # 先鎖定再複查，逾時或失敗也不回收識別碼。
            if action.kind == "SWIPE":
                if action.end is None:
                    raise DeviceError("拖曳動作缺少終點。")
            elif (
                action.kind not in {"NEXT", "REPLAY", "QUEST", "FRIEND", "START"}
                or action.end is not None
            ):
                raise DeviceError("未知或未允許的動作。")

            fresh = self.device.capture()
            self._check(fresh)
            # 最後一次啟動子程序前仍須檢查期限，避免慢速前景查詢使複查過期。
            expiry = fresh.at + MAX_AGE
            self.gate._deadline = expiry if deadline is None else min(deadline, expiry)
            if fresh.seq <= previous_frame.seq or fresh.at < previous_frame.at:
                raise DeviceError("複查沒有取得新畫面。")
            if (fresh.package, fresh.size, fresh.revision) != (
                previous_frame.package,
                previous_frame.size,
                previous_frame.revision,
            ):
                raise DeviceError("前景、解析度或設定已變更。")
            # 複查需重新比對同一頁、同一目標與策略，不能只比較前景與尺寸。
            if not verify(fresh):
                raise DeviceError("複查未通過，已丟棄動作。")
            self._check(fresh)
            if isinstance(self.device, Adb):
                self.device.check_connection()
                if self.device.foreground() != fresh.package:
                    raise DeviceError("辨識期間前景已切換。")
            self._check(fresh)
            self._last = fresh.seq
            self.device._touch(action.start, action.end, action.duration, fresh.size, self.gate)
            return fresh
        except Exception:
            self.gate.cancel()
            raise
        finally:
            self.gate._deadline = None
            self._busy.release()
