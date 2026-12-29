"""全程以離屏平台、測試圖和替身裝置驗證 Qt 操作，完全不開啟 ADB。"""

import os
from threading import Event

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from test_live import FAST, TURN, ScriptedDevice, samples  # noqa: F401

from ms_assistant import device
from ms_assistant.ui import Window, theme
from ms_assistant.widgets import History


@pytest.fixture
def workspace(qtbot, qapp, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(device, "_command", lambda *a, **k: pytest.fail("介面不得操作 ADB"))
    theme(qapp)
    window = Window()
    window.show()
    qtbot.addWidget(window)
    yield window
    window.stop_all()
    qtbot.waitUntil(lambda: not window.fleet.sessions, timeout=5000)
    window.close()


def test_offline_gui_and_anonymous_history(qtbot, workspace):
    p = workspace.tabs.currentWidget()
    assert not p.start.isEnabled() and not p.step.isEnabled()
    assert p.limit.value() == 1 and p.session is None
    p.speed.setCurrentIndex(3)
    assert p.home.isVisible() and not p.workspace.isVisible()
    p.home_items[0].click()
    assert p.workspace.isVisible() and not p.actions.isVisible()
    p.pause.click()
    assert p.paused
    p.step.click()
    qtbot.waitUntil(lambda: p.canvas.recognition is not None, timeout=10000)
    assert not p.events.isVisible() and not p.evidence.isVisible()
    p.details.click()
    p.log_button.click()
    assert p.evidence.isVisible() and p.events.isVisible()
    p.pause.click()
    qtbot.waitUntil(lambda: p.thread is None, timeout=20000)
    assert p.reason.text() == "完成 2 / 2 場，已達上限"
    assert p.canvas.recognition.state == "VICTORY"
    assert not p.start.isEnabled()
    workspace.toggle_theme()
    history = History(workspace)
    qtbot.addWidget(history)
    qtbot.waitUntil(lambda: history.table.rowCount() > 0)
    history.battle.setCurrentIndex(history.battle.findData(2))
    assert all(r.get("battle") == 2 for r in history.selected())
    # 選角與出擊是第二場的準備動作。第二次勝利不得再點「下一頁」。
    kinds = [r["action_id"].split("/")[-1] for r in history.selected() if r["event"] == "simulated"]
    assert kinds == ["FRIEND", "START", "SWIPE"]
    p.return_home.click()
    assert p.home.isVisible() and not p.workspace.isVisible()


def test_offline_profile_can_return_to_home(workspace, samples):  # noqa: F811
    # 只開啟檔案時不應出現實機輸入按鈕，仍須保留回首頁的選項。
    panel = workspace.tabs.currentWidget()
    panel.loaded(samples[0])
    assert panel.workspace.isVisible() and not panel.start.isVisible()
    assert panel.replay_button.isVisible() and panel.unlink_action.text() == "返回首頁"
    assert not panel.replay_action.isVisible()
    panel.unlink_action.trigger()
    assert panel.home.isVisible() and panel.profile is None


def test_multi_tab_controls(qtbot, workspace):
    # 新增工作後，離線首頁與各工作使用各自的狀態，停止範圍必須明確。
    playing = workspace.tabs.currentWidget()
    playing.home_items[0].click()
    playing.pause.click()
    workspace.add()
    assert workspace.mode_tag.isVisible() and workspace.stop_all_button.text() == "全部停止"
    workspace.tabs.setCurrentWidget(playing)
    assert not workspace.mode_tag.isVisible() and playing.stop.isVisible()
    playing.stop.click()
    qtbot.waitUntil(lambda: playing.thread is None)
    assert playing.return_home.isVisible()
    workspace.close_tab(1)
    assert not playing.stop.isVisible() and workspace.stop_all_button.text() == "停止  Esc"


@pytest.mark.parametrize("method", ["button", "escape", "close"])
def test_stop_during_slow_recheck(qtbot, workspace, samples, method, monkeypatch):  # noqa: F811
    # 用事件讓工作停在輸入前複查。GUI 必須在背景仍被阻塞時就撤銷資格。
    p = workspace.tabs.currentWidget()
    dev = ScriptedDevice(samples, [TURN] * 6)
    dev.check_connection = lambda: None
    p.device, p.timing = dev, FAST
    p.loaded(samples[0])
    monkeypatch.setattr(p, "confirm", lambda *args: True)
    started, release = Event(), Event()

    def delay(frame):
        if dev.seq == 4:
            started.set()
            assert release.wait(5)
        return frame

    dev.before_return = delay
    p.start.click()
    session = p.session
    try:
        qtbot.waitUntil(started.is_set, timeout=4000)
        if method == "button":
            workspace.stop_all_button.click()
        elif method == "escape":
            qtbot.keyClick(workspace, Qt.Key.Key_Escape)
        else:
            workspace.close()
        assert session.gate.cancelled
    finally:
        release.set()
    qtbot.waitUntil(lambda: p.thread is None)
    assert not dev.calls
    assert p.session is None and session.machine.status == "STOPPED"
