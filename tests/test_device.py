"""以記憶體中的 ADB 與 PNG 替身驗證，不呼叫任何真實裝置。"""

import subprocess
from types import SimpleNamespace
from typing import ClassVar

import cv2
import numpy as np
import pytest

from ms_assistant import device
from ms_assistant.device import Adb, DeviceError, decode_png, devices, parse_foreground
from ms_assistant.executor import Executor, Gate


# 人工建立多種 Android 輸出文字，刻意保留歷史頁面測試是否誤抓套件。
@pytest.mark.parametrize(
    "sample",
    [
        "  mResumedActivity: ActivityRecord{ac01 u0 org.sample.play/.Main t15}",
        "  topResumedActivity=ActivityRecord{abc u0 org.sample.play/org.sample.Entry t3}",
        "  ResumedActivity: ActivityRecord{f3 u0 org.sample.play/.Launch t20}\n * Hist #1: com.fake.ad/.Main",
        (
            "mCurrentFocus=Window{bb u0 org.sample.play/.Launch}\r\nmFocusedApp=AppWindowToken{a "
            "token=Token{b ActivityRecord{d u0 org.sample.play/.Main t5}}}"
        ),
    ],
)
def test_focus_variants(sample):
    assert parse_foreground(sample) == "org.sample.play"


@pytest.mark.parametrize(
    "text",
    [
        "  Hist #0: ActivityRecord{c u0 org.fake/.History}",
        "  mCurrentFocus=null\n  mFocusedApp=ActivityRecord{de u0 org.sample.play/.Main}",
        "  mCurrentFocus=Window{abc u0 NotificationShade}",
        "mCurrentFocus=Window{a u0 org.sample.play/.Main}\nmFocusedApp=ActivityRecord{f u0 org.shop/.Buy}",
        "mCurrentFocus=\nmFocusedApp=ActivityRecord{a u0 org.sample.play/.Main}",
        "mFocusedApp=ActivityRecord{a u0 org.sample.play/.Main}",
    ],
)
def test_focus_uncertain(text):
    with pytest.raises(DeviceError):
        parse_foreground(text)


def _png(color=77):
    image = np.full((120, 70, 3), color, np.uint8)
    return cv2.imencode(".png", image)[1].tobytes()


def test_decode_fail_closed():
    for bad in (b"", b"jpeg", _png()[:-1], _png(0), _png()[:16] + b"\xff" * 8 + _png()[24:]):
        with pytest.raises(DeviceError):
            decode_png(bad)


@pytest.fixture
def binary(tmp_path):
    # 非 ASCII 與空白均需保留，所有程序建立一律由測試攔截。
    directory = tmp_path / "本機 模擬器"
    directory.mkdir()
    path = directory / "adb.exe"
    path.touch()
    return str(path)


@pytest.fixture
def stub(monkeypatch):
    # 多裝置及斷線測試均沿用同一個可改寫回覆的替身。
    class Process:
        calls: ClassVar[list] = []
        returncode = 0
        timeout = False
        killed = False
        outputs: ClassVar[dict] = {
            "devices -l": (
                b"List of devices attached\n"
                b"emulator-5554 device model:tester transport_id:7\n"
                b"127.0.0.1:8999 device transport_id:3\n"
                b"phone-123 device usb:1-2\n"
                b"emulator-5558 offline\n"
                b"localhost:6000 unauthorized\n"
                b"192.168.1.10:5050 device\n"
                b"emulator-5556 device usb:1-5\n"
            ),
            "exec-out screencap -p": _png(),
            "shell dumpsys window": b"mCurrentFocus=Window{123 u0 org.sample.play/.Main}",
            "shell dumpsys activity activities": b"mResumedActivity: ActivityRecord{ab u0 org.sample.play/.Main}",
            "shell input tap 0 119": b"",
            "shell input swipe 5 5 65 90 120": b"",
        }

        def __init__(self, argv, **options):
            assert options["shell"] is False and options["stdout"] == subprocess.PIPE
            assert "ADB_SERVER_SOCKET" not in options["env"]
            self.calls.append(argv)
            self.key = " ".join(argv[3:] if argv[1] == "-s" else argv[1:])

        def communicate(self, timeout=None):
            if self.timeout and not self.killed:
                raise subprocess.TimeoutExpired(self.key, timeout)
            return self.outputs[self.key], b""

        def kill(self):
            Process.killed = True

    monkeypatch.setenv("ADB_SERVER_SOCKET", "tcp:192.168.1.9:7777")
    monkeypatch.setattr(device.subprocess, "Popen", Process)
    return Process


def test_manual_select_only(binary, stub):
    assert [d.serial for d in devices(binary) if d.eligible] == ["emulator-5554", "127.0.0.1:8999"]
    for serial in (
        "",
        "phone-123",
        "emulator-5558",
        "localhost:6000",
        "192.168.1.10:5050",
        "emulator-5556",
        "emulator-5554;reboot",
        "127.0.0.1:65536",
    ):
        with pytest.raises(DeviceError):
            Adb(binary, serial)
    assert all(args[1:] == ["devices", "-l"] for args in stub.calls)


@pytest.mark.parametrize(
    "serial",
    [
        "emulator-5554",
        "127.0.0.1:5555",
        "127.0.0.1:62001",
        "127.0.0.1:62032",
        "localhost:5557",
        "[::1]:5559",
    ],
)
def test_local_emulator_preview(binary, stub, serial):
    """只測標準 ADB 的序號與唯讀擷取。範例埠號不作為品牌識別或自動連線依據。"""
    stub.outputs["devices -l"] = (
        f"List of devices attached\nemulator-5560 device transport_id:1\n{serial} device transport_id:2\n"
    ).encode()
    # 另有可用裝置時，截圖與前景查詢仍須綁定使用者指定的序號。
    frame = Adb(binary, serial).capture()
    assert (frame.serial, frame.size, frame.package) == (serial, (70, 120), "org.sample.play")
    assert stub.calls == [
        [binary, "devices", "-l"],
        [binary, "-s", serial, "exec-out", "screencap", "-p"],
        [binary, "-s", serial, "shell", "dumpsys", "window"],
    ]


@pytest.mark.parametrize("name", ["HD-Adb.exe", "nox_adb.exe"])
def test_only_standard_adb_filename(tmp_path, stub, name):
    """即使安裝目錄有其他廠商工具，也只允許選用 adb.exe。"""
    path = tmp_path / name
    path.touch()
    with pytest.raises(DeviceError, match="模擬器或 Android Platform Tools"):
        devices(str(path))
    assert not stub.calls


def test_bound_commands_and_disconnect(binary, stub):
    adb = Adb(binary, "emulator-5554", "rv1")
    first = adb.capture()
    assert (first.size, first.package, first.revision) == ((70, 120), "org.sample.play", "rv1")
    stub.outputs["shell dumpsys window"] = b""
    next_frame = adb.capture()
    assert next_frame.seq > first.seq and next_frame.at >= first.at
    assert next_frame.package == first.package
    assert all(args[0] == binary and args[1:3] == ["-s", "emulator-5554"] for args in stub.calls[1:])
    # 同序號重新連線也必須人工重新綁定，更不能改選另一台。
    stub.outputs["devices -l"] = b"emulator-5554 device transport_id:12\n127.0.0.1:8999 device"
    with pytest.raises(DeviceError):
        adb.check_connection()
    stub.outputs["devices -l"] = b"127.0.0.1:8999 device"
    with pytest.raises(DeviceError):
        adb.check_connection()
    assert all("127.0.0.1:8999" not in args for args in stub.calls)


def test_unusable_screenshot_never_recycled(binary, stub, monkeypatch):
    adb = Adb(binary, "127.0.0.1:8999")
    assert adb.capture().seq == 1
    stub.outputs["exec-out screencap -p"] = _png(0)
    with pytest.raises(DeviceError):
        adb.capture()
    stub.outputs["exec-out screencap -p"] = _png()
    with monkeypatch.context() as m:
        m.setattr(device.time, "monotonic", iter((1, 10)).__next__)
        with pytest.raises(DeviceError, match="過期"):
            adb.capture()
    stub.returncode = 1
    with pytest.raises(DeviceError):
        adb.capture()


def test_command_whitelist_and_timeout(binary, stub):
    adb = Adb(binary, "emulator-5554")
    gate = Gate()
    size = (70, 120)
    for start, end, duration in [
        ((70, 0), None, 0),
        ((-1, 20), None, 0),
        ((True, 10), None, 0),
        ((5, 5), (5, 5), 120),
        ((5, 5), (6, 6), 3001),
        (("5;echo", 5), None, 0),
    ]:
        with pytest.raises(DeviceError):
            adb._touch(start, end, duration, size, gate)
    assert len(stub.calls) == 1
    adb._touch((0, 119), None, 0, size, gate)
    assert stub.calls[-1] == [binary, "-s", "emulator-5554", "shell", "input", "tap", "0", "119"]
    stub.timeout = True
    with pytest.raises(DeviceError, match="結果未知"):
        adb._touch((5, 5), (65, 90), 120, size, gate)
    assert stub.killed and len(stub.calls) == 3
    gate.cancel()
    with pytest.raises(DeviceError):
        adb._touch((0, 119), None, 0, size, gate)
    assert len(stub.calls) == 3


@pytest.mark.parametrize("scenario", ["foreground", "removed", "stop", "verified"])
def test_preflight_at_process_boundary(binary, stub, scenario):
    # 模擬圖像比對完成前一刻，原本正確的裝置、視窗或授權遭到變更。
    adb = Adb(binary, "emulator-5554")
    gate = Gate()
    sender = Executor(adb, gate)
    frame = adb.capture()
    proposal = SimpleNamespace(id="test.1.start", kind="START", start=(0, 119), end=None, duration=0)

    def verify(fresh):
        assert fresh.seq > frame.seq
        if scenario == "foreground":
            stub.outputs["shell dumpsys window"] = b"mCurrentFocus=Window{123 u0 org.other/.Main}"
        elif scenario == "removed":
            stub.outputs["devices -l"] = b"127.0.0.1:8999 device transport_id:3"
        elif scenario == "stop":
            gate.cancel()
        return True

    if scenario == "verified":
        sender.send(proposal, frame, verify)
    else:
        with pytest.raises(DeviceError):
            sender.send(proposal, frame, verify)
        assert gate.cancelled
    touches = [args for args in stub.calls if "input" in args]
    assert len(touches) == int(scenario == "verified")
