"""次級視窗使用離線替身，涵蓋路徑異動、場次過濾及設定往返。"""

import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ms_assistant import connection, device, widgets
from ms_assistant.controller import Timing
from ms_assistant.device import DeviceInfo, Frame
from ms_assistant.style import theme
from ms_assistant.synthetic import render


@pytest.fixture(autouse=True)
def isolated(qapp, monkeypatch, tmp_path):
    """只可讀寫測試目錄，所有 ADB 命令都不允許執行。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(device, "_command", lambda *a, **kw: pytest.fail("不可操作真實裝置"))
    theme(qapp)


def test_connection_requires_fresh_selection(qtbot, monkeypatch):
    # 先空清單，再切換為有一台可用與一台未授權，兩者都不可自動連接。
    rows = []
    monkeypatch.setattr(connection, "discover", lambda: ["adb.exe"])
    monkeypatch.setattr(connection, "devices", lambda _: rows)
    target = "emulator-5554"
    frame = Frame(render("TURN_READY"), target, 1, 0, "test.foreground")
    selector = Mock()
    selector.return_value.capture.return_value = frame
    monkeypatch.setattr(connection, "Adb", selector)
    dialog = connection.Connection()
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.windowTitle().startswith("連接模擬器")
    assert dialog.targets.accessibleName() == "本機模擬器"
    qtbot.waitUntil(lambda: dialog.paths.count() == 1)
    dialog.refresh_button.click()
    qtbot.waitUntil(lambda: dialog.info.text() == "尚未找到模擬器")
    assert not dialog.confirm.isEnabled() and not dialog.targets.isEnabled()
    assert dialog.refresh_button.isEnabled()
    # 裝置存在但未授權時應說明狀態，不得顯示成完全未找到裝置。
    rows.append(DeviceInfo("emulator-5556", "unauthorized"))
    dialog.refresh_button.click()
    qtbot.waitUntil(lambda: dialog.info.text() == "沒有可連接的本機模擬器")
    assert "授權" in dialog.hint.text() and not dialog.confirm.isEnabled()
    assert not dialog.targets.model().item(1).isEnabled()
    rows.append(DeviceInfo(target, "device"))
    dialog.refresh_button.click()
    qtbot.waitUntil(lambda: dialog.targets.count() == 3)
    assert dialog.targets.currentData() is None
    assert not dialog.targets.model().item(1).isEnabled()
    assert not dialog.confirm.isEnabled()
    selector.assert_not_called()
    dialog.targets.setCurrentIndex(2)
    dialog.targets.activated.emit(2)
    qtbot.waitUntil(dialog.confirm.isEnabled)
    selector.assert_called_once_with("adb.exe", target)
    assert dialog.frame is frame and dialog.package.text() == frame.package
    # 編輯 ADB 路徑會立即作廢之前核對的圖像與按鈕。
    dialog.paths.setEditText("other/adb.exe")
    assert not dialog.confirm.isEnabled()
    assert dialog.device is None and dialog.frame is None
    assert dialog.targets.currentData() is None and not dialog.package.isVisible()


def test_history_filter_preserves_export(qtbot, monkeypatch):
    # 日期與動作翻譯只用於呈現。驗證匯出仍保留精確時間、原始狀態與目前場次。
    folder = Path("runs")
    folder.mkdir()
    rows = [
        {"event": "frame", "t": 0, "battle": 1, "state": "VICTORY"},
        {"event": "simulated", "t": 65.1234, "battle": 2, "action_id": "demo/2/1/TURN_READY/SWIPE"},
    ]
    log = folder / "20261230-123456-000012-demo-00000012.jsonl"
    log.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    dialog = widgets.History(None)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: dialog.table.rowCount() == 2)
    assert "12:34:56" in dialog.files.currentText()
    assert dialog.table.item(0, 2).text() == "勝利"
    dialog.battle.setCurrentIndex(dialog.battle.findData(2))
    assert dialog.table.rowCount() == 1
    assert dialog.table.item(0, 0).text() == "01:05.123"
    assert dialog.table.item(0, 4).text() == "手指拖曳"
    monkeypatch.setattr(widgets.QFileDialog, "getSaveFileName", lambda *args: ("output.jsonl", ""))
    dialog.export_button.click()
    assert json.loads(Path("output.jsonl").read_text("utf-8")) == rows[-1]


def test_preferences_keep_units_and_order(qtbot):
    # 介面按用途分組，仍須保持秒、毫秒、分鐘及張數的換算。
    timing = Timing(0.125, 4, 7, 75, 12, 2700)
    dialog = widgets.Preferences(None, timing, 0)
    qtbot.addWidget(dialog)
    assert dialog.values() == (timing, 0)
    dialog.fields[-1].setValue(20)
    dialog.fields[0].setValue(250)
    assert dialog.values() == (Timing(0.25, 4, 7, 75, 12, 2700), 20)
