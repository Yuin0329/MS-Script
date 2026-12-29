"""以獨立測試圖與記憶體裝置貫穿 Session、OpenCV、控制器、輸出閘及 JSONL。"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import numpy as np
import pytest

from ms_assistant import live
from ms_assistant.controller import AGAIN, FRIEND, MOTION, QUEST, START, TURN, WIN, Timing
from ms_assistant.device import DeviceError, Frame, decode_png
from ms_assistant.journal import Journal
from ms_assistant.live import Fleet, Session
from ms_assistant.profiles import Page, Profile, make_template
from ms_assistant.strategy import Strategy
from ms_assistant.synthetic import demo_profile
from ms_assistant.vision import recognize

FAST = Timing(interval=0.001, total=10)
FIRST, SECOND = "RESULT_1", "RESULT_2"
ROUTE = {
    QUEST: (FRIEND,),
    FRIEND: (START,),
    START: (TURN,),
    WIN: (FIRST,),
    FIRST: (SECOND,),
    SECOND: (AGAIN,),
    AGAIN: (FRIEND,),
}


@pytest.fixture
def samples():
    # 每個頁面有兩組不重疊紋理，點擊區域與頁面識別區獨立。這些圖不存入使用者設定。
    rng = np.random.default_rng(9821)
    pages, images = {}, {}
    for index, state in enumerate([*ROUTE, TURN, MOTION, "BLOCKED"]):
        image = np.full((128, 80, 3), 36, np.uint8)
        left = 5 + index * 4
        image[4:16, 8:20] = rng.integers(0, 256, (12, 12, 3), dtype=np.uint8)
        image[94:106, left : left + 12] = rng.integers(0, 256, (12, 12, 3), dtype=np.uint8)
        page = Page(make_template(image, (8, 4, 20, 16)))
        if state not in (MOTION, "BLOCKED"):
            page.targets.append(make_template(image, (left, 94, left + 12, 106)))
            page.allowed = (left, 94, left + 12, 106)
        pages[state] = page
        images[state] = image
    profile = Profile(
        "獨立替身",
        "org.offline.test",
        (80, 128),
        TURN,
        Strategy((35, 60), (5, 20, 75, 90), 18, 180, 90),
        ROUTE.copy(),
        pages,
    )
    return profile, images


class ScriptedDevice:
    """裝置每次只回傳一張新畫面。模擬送出前複查所需的額外幀由測試序列明列。"""

    def __init__(self, samples, script, serial="emulator-5554"):
        self.profile, self.images = samples
        self.serial = serial
        self.script = iter(script)
        self.seq = 0
        self.calls = []
        self.timeout = False
        self.before_return = lambda frame: frame

    def capture(self):
        self.seq += 1
        state = next(self.script, None)
        if state is None:
            raise DeviceError("測試序列用盡，未正常終止")
        frame = Frame(
            self.images[state],
            self.serial,
            self.seq,
            time.monotonic(),
            self.profile.package,
            self.profile.revision,
        )
        return self.before_return(frame)

    def _touch(self, start, end, duration, size, gate):
        # 測試僅留下線段，沒有 ADB 路徑或程序建立能力。
        gate.check()
        self.calls.append((start, end, duration))
        if self.timeout:
            raise DeviceError("觸控逾時，結果未知")


def records(session):
    text = session.path.read_text(encoding="utf-8")
    assert session.serial not in text
    return [json.loads(line) for line in text.splitlines()]


def test_two_wins_multiple_results_then_stop(tmp_path, samples):
    # 一頁四幀代表三次穩定判定及一次複查。非操作頁、最後一場勝利都不應多讀一幀。
    samples[0].start = QUEST
    pages = [QUEST, FRIEND, START, TURN, WIN, FIRST, SECOND, AGAIN, FRIEND, START, TURN]
    stream = [name for name in pages for _ in range(4)] + [WIN] * 3 + [SECOND] * 4
    device = ScriptedDevice(samples, stream)
    session = Session(device, samples[0], "run", 2, timing=FAST, root=tmp_path)
    shown = []
    result = session.run(shown.append)
    assert (result.status, result.wins, result.battle, result.state) == ("DONE", 2, 2, WIN)
    assert device.seq == len(stream) - 4
    assert len(device.calls) == len(pages)
    assert device.calls[3] == device.calls[-1] == ((35, 60), (35, 78), 180)
    assert shown[-1].action is None
    log = records(session)
    pending = [row for row in log if row["event"] == "pending"]
    assert [row["state"] for row in pending] == pages
    identifiers = [row["action_id"] for row in pending]
    assert len(set(identifiers)) == len(pages)
    assert identifiers == [r["action_id"] for r in log if r["event"] == "response"]
    assert identifiers == [r["confirmed"] for r in log if r.get("confirmed")]
    assert log[-1]["wins"] == 2 and log[-1]["pending"] is None


def test_observe_requires_no_input_or_confirmation(tmp_path, samples):
    # 使用者手動遊玩時提示可持續顯示，不應產生任何送出紀錄。
    device = ScriptedDevice(samples, [TURN] * 5 + [MOTION] * 3 + [TURN] * 4 + [WIN] * 3)
    session = Session(device, samples[0], "observe", 1, timing=FAST, root=tmp_path)
    suggestions = set()

    def publish(update):
        if update.action:
            suggestions.add(update.action.id)
            assert not session.approve(update.action.id)

    result = session.run(publish)
    assert result.status == "DONE" and len(suggestions) == 2 and not device.calls
    assert not any(row["event"] in {"pending", "response"} for row in records(session))


def test_step_approval_once_and_session_not_reusable(tmp_path, samples):
    # 單步提案在第一回合送出後，即使同一個位置再次出現也要重新取得授權。
    device = ScriptedDevice(samples, [TURN] * 8 + [MOTION] * 3 + [TURN] * 5)
    session = Session(device, samples[0], "step", 1, timing=FAST, root=tmp_path)
    assert not session.approve("future")
    tokens = []

    def publish(update):
        if not update.action:
            return
        identifier = update.action.id
        if not tokens:
            assert session.approve(identifier)
            assert not session.approve(identifier)
            tokens.append(identifier)
        elif identifier != tokens[0]:
            assert not session.approve(tokens[0])
            session.stop()

    result = session.run(publish)
    assert result.status == "STOPPED" and result.turn == 2
    assert len(device.calls) == 1 and not session.resume()
    assert not session.approve(tokens[0])
    with pytest.raises(RuntimeError, match="不可重用"):
        session.run(publish)


def test_pause_revokes_old_step_and_rebuilds_stability(tmp_path, samples):
    device = ScriptedDevice(samples, [TURN] * 8 + [WIN] * 3)
    session = Session(device, samples[0], "step", 1, timing=FAST, root=tmp_path)
    approvals = []

    def publish(update):
        if not update.action or device.calls:
            return
        approvals.append(update.frame.seq)
        assert session.approve(update.action.id)
        if len(approvals) == 1:
            session.pause()
            assert not session.approve(update.action.id)
            assert session.resume()

    result = session.run(publish)
    assert result.status == "DONE" and approvals == [3, 6]
    assert len(device.calls) == 1


@pytest.mark.parametrize(
    "fault",
    ["popup", "orientation", "foreground", "revision", "stale", "disconnect", "timeout", "journal"],
)
def test_input_faults_stop_without_retries(tmp_path, samples, fault, monkeypatch):
    device = ScriptedDevice(samples, [TURN] * 10)
    device.timeout = fault == "timeout"

    def change(frame):
        if frame.seq != 4:
            return frame
        if fault == "disconnect":
            raise DeviceError("指定裝置離線")
        return {
            "popup": replace(frame, image=device.images["BLOCKED"]),
            "orientation": replace(frame, image=frame.image.transpose(1, 0, 2)),
            "foreground": replace(frame, package="org.different.app"),
            "revision": replace(frame, revision="stale-profile"),
            "stale": replace(frame, at=frame.at - 30),
        }.get(fault, frame)

    if fault == "journal":
        write = Journal.write

        def fail_pending(log, **fields):
            if fields.get("event") == "pending":
                raise OSError("磁碟空間不足")
            write(log, **fields)

        monkeypatch.setattr(Journal, "write", fail_pending)
    device.before_return = change
    session = Session(device, samples[0], "run", 1, timing=FAST, root=tmp_path)
    result = session.run(lambda update: None)
    assert result.status == "PAUSED" and result.wins == 0
    assert device.seq == (3 if fault == "journal" else 4)
    assert len(device.calls) == int(fault == "timeout")
    assert session.gate.cancelled and not session.resume()
    assert not any(row["event"] == "response" for row in records(session))
    if fault == "timeout":
        assert "未知" in result.reason and records(session)[-1]["pending"]


def test_demo_and_missing_route_cannot_arm(tmp_path, samples):
    device = ScriptedDevice(samples, [TURN] * 4)
    with pytest.raises(ValueError):
        Session(device, demo_profile(), "run", 1, root=tmp_path)
    samples[0].route.pop(WIN)
    session = Session(device, samples[0], "run", 2, timing=FAST, root=tmp_path)
    result = session.run(lambda update: None)
    assert result.status == "PAUSED" and WIN in result.reason
    assert not device.calls and not device.seq


@pytest.mark.parametrize("scenario", ["stop", "expired"])
def test_stop_during_last_recognition_discards_result(tmp_path, samples, scenario, monkeypatch):
    # 最後一張勝利在運算中才按停止或逾期。此時抵達的辨識結果不可改寫場次與停止原因。
    device = ScriptedDevice(samples, [TURN] * 4 + [WIN] * 3)

    def slow_detector(image, profile):
        if device.seq == 7:
            if scenario == "stop":
                session.stop()
            else:
                monkeypatch.setattr(live, "monotonic", lambda: time.monotonic() + 10)
        return recognize(image, profile)

    session = Session(device, samples[0], "run", 1, timing=FAST, root=tmp_path, detector=slow_detector)
    result = session.run(lambda update: None)
    assert result.status == ("STOPPED" if scenario == "stop" else "PAUSED") and result.wins == 0
    assert len(device.calls) == 1 and records(session)[-1]["wins"] == 0


def test_opt_in_snapshot_records_failed_recheck_not_old_preview(tmp_path, samples):
    # 同一套件中出現阻擋頁時，調查需要當下實際造成中止的畫面。
    device = ScriptedDevice(samples, [TURN] * 3 + ["BLOCKED"])
    session = Session(device, samples[0], "run", 1, timing=FAST, root=tmp_path, keep=1)
    result = session.run(lambda update: None)
    assert result.status == "PAUSED" and not device.calls
    (saved,) = (tmp_path / "errors").glob("*.png")
    assert np.array_equal(decode_png(saved.read_bytes()), device.images["BLOCKED"])


@pytest.mark.parametrize("scenario", ["stop_one", "stop_all", "disconnect"])
def test_fleet_concurrent_shutdown_and_isolation(tmp_path, samples, scenario):
    # 兩個工作一起停在「已寫待確認，還沒送出」的窗口，使用事件解除阻塞，無需猜等待毫秒數。
    fleet = Fleet()
    release = Event()
    devices, sessions, ready = [], [], []

    def hold(index, signal):
        def wait_for_release(frame):
            if frame.seq == 4:
                signal.set()
                if not release.wait(5):
                    raise RuntimeError("未解除替身阻塞")
                if index == 0 and scenario == "disconnect":
                    raise DeviceError("指定裝置離線")
            return frame

        return wait_for_release

    for index, serial in enumerate(("emulator-5554", "emulator-5556")):
        device = ScriptedDevice(samples, [TURN] * 4 + [WIN] * 3, serial)
        signal = Event()
        device.before_return = hold(index, signal)
        session = Session(device, samples[0], "run", 1, timing=FAST, root=tmp_path)
        fleet.add(session)
        devices.append(device)
        sessions.append(session)
        ready.append(signal)
    duplicate = Session(devices[0], samples[0], "observe", 1, timing=FAST, root=tmp_path)
    with pytest.raises(ValueError):
        fleet.add(duplicate)
    fleet.remove(duplicate)
    assert fleet.sessions[devices[0].serial] is sessions[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(s.run, lambda update: None) for s in sessions]
        try:
            assert all(signal.wait(4) for signal in ready)
            for s in sessions:
                assert records(s)[-1]["event"] == "pending"
            if scenario == "stop_one":
                sessions[0].stop()
            elif scenario == "stop_all":
                fleet.stop_all()
        finally:
            release.set()
        a, b = [future.result(timeout=4) for future in futures]
    assert a.status == ("PAUSED" if scenario == "disconnect" else "STOPPED")
    assert not devices[0].calls and a.wins == 0
    assert b.status == ("STOPPED" if scenario == "stop_all" else "DONE")
    assert b.wins == len(devices[1].calls) == int(scenario != "stop_all")
    assert sessions[0].path != sessions[1].path
    assert records(sessions[0])[0]["device"] != records(sessions[1])[0]["device"]
    assert sessions[0].machine.session_id != sessions[1].machine.session_id
    for s in sessions:
        assert s.gate.cancelled and not s.resume()
        fleet.remove(s)
    assert not fleet.sessions
