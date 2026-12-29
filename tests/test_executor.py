"""只以替身重現複查、停止、逾時和兩台裝置的競態。"""

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from threading import Event

import numpy as np
import pytest

from ms_assistant.device import DeviceError, Frame
from ms_assistant.executor import Executor, Gate


@dataclass(frozen=True)
class Action:
    id: str = "session.1.turn.1.swipe"
    kind: str = "SWIPE"
    start: tuple[int, int] = (5, 5)
    end: tuple[int, int] | None = (5, 30)
    duration: int = 180


class Device:
    """以 Event 精確控制慢速讀取與回應時點，測試不需要真的等待逾時。"""

    def __init__(self, serial="emulator-5554"):
        self.serial = serial
        image = np.full((80, 60, 3), 80, dtype=np.uint8)
        self.original = Frame(image, serial, 1, time.monotonic(), "org.sample.play", "r1")
        self.fresh = replace(self.original, seq=2, at=time.monotonic())
        self.calls = []
        self.started = Event()
        self.release = Event()
        self.release.set()
        self.fail = False

    def capture(self):
        self.started.set()
        assert self.release.wait(3)
        return self.fresh

    def _touch(self, start, end, duration, size, gate):
        gate.launch(lambda: self.calls.append((start, end, duration)))
        if self.fail:
            raise DeviceError("結果未知")


@pytest.mark.parametrize(
    "changes",
    [
        {"package": "org.shop.buy"},
        {"package": ""},
        {"revision": "r2"},
        {"serial": "emulator-5556"},
        {"seq": 1},
        {"at": -10},
        {"at": float("nan")},
        {"image": np.zeros((60, 80, 3), np.uint8)},
    ],
)
def test_identity_recheck(changes):
    device = Device()
    gate = Gate()
    device.fresh = replace(device.fresh, **changes)
    with pytest.raises(DeviceError):
        Executor(device, gate).send(Action(), device.original, lambda frame: True)
    assert not device.calls and gate.cancelled


@pytest.mark.parametrize("stop", [True, False])
def test_purchase_overlay_and_stop_during_recognition(stop):
    device = Device()
    gate = Gate()

    def verify(frame):
        # 同一 App 跳出購買頁，或使用者在辨識期間停止。
        if stop:
            gate.cancel()
        return stop

    with pytest.raises(DeviceError):
        Executor(device, gate).send(Action(), device.original, verify)
    assert not device.calls and gate.cancelled


def test_deadline_before_launch(monkeypatch):
    # 複查成功後才跨過任務截止時間。程序不得因此晚啟動。
    device = Device()
    gate = Gate()
    now = [time.monotonic()]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    touch = device._touch

    def delayed(*args):
        now[0] += 0.1
        touch(*args)

    device._touch = delayed
    with pytest.raises(DeviceError, match="期限"):
        Executor(device, gate).send(
            Action(), device.original, lambda frame: True, deadline=now[0] + 0.05
        )
    assert not device.calls and gate.cancelled


@pytest.mark.parametrize("fail", [True, False])
def test_no_second_attempt(fail):
    device = Device()
    device.fail = fail
    gate = Gate()
    sender = Executor(device, gate)
    if fail:
        with pytest.raises(DeviceError, match="結果未知"):
            sender.send(Action(), device.original, lambda frame: True)
        assert gate.cancelled
    else:
        assert sender.send(Action(), device.original, lambda frame: True) is device.fresh
    with pytest.raises(DeviceError):
        sender.send(Action(), replace(device.original, seq=3), lambda frame: True)
    assert device.calls == [((5, 5), (5, 30), 180)]


@pytest.mark.parametrize("all_stop", [True, False])
def test_independent_stop_while_capture_is_blocked(all_stop):
    devices = [Device("emulator-5554"), Device("emulator-5556")]
    gates = [Gate(), Gate()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = []
        for device, gate in zip(devices, gates):
            device.release.clear()
            sender = Executor(device, gate)
            futures.append(pool.submit(sender.send, Action(), device.original, lambda frame: True))
        assert all(device.started.wait(2) for device in devices)
        gates[0].cancel()
        if all_stop:
            gates[1].cancel()
        for device in devices:
            device.release.set()
        for gate, future in zip(gates, futures):
            if gate.cancelled:
                with pytest.raises(DeviceError, match="停止"):
                    future.result(timeout=2)
            else:
                assert future.result(timeout=2) is devices[1].fresh
    assert not devices[0].calls and len(devices[1].calls) == int(not all_stop)
