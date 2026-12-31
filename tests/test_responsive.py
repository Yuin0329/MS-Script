"""離屏檢查首頁與工作台。每個 QT_SCALE_FACTOR 需另開 pytest 程序，讓 Qt 重新讀取倍率。"""

import os
from dataclasses import replace
from itertools import combinations

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QSize
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionComboBox
from test_live import ScriptedDevice, samples  # noqa: F401

from ms_assistant import device
from ms_assistant.ui import Window, theme


@pytest.fixture(params=[(960, 640), (1070, 800), (1440, 900)], ids=lambda s: f"{s[0]}x{s[1]}")
def layout_window(request, monkeypatch, tmp_path, qapp, qtbot):
    """每個尺寸都從相同的淺色首頁進入，隔離紀錄並禁止 ADB。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(device, "_command", lambda *a, **kw: pytest.fail("版面測試不得操作 ADB"))
    theme(qapp)
    window = Window()
    size = QSize(*request.param)
    window.resize(size)
    window.show()
    panel = window.tabs.currentWidget()
    yield window, panel, size
    window.stop_all()
    qtbot.waitUntil(lambda: panel.thread is None, timeout=5000)
    window.close()
    window.deleteLater()


def _settle():
    # 先讓樣式、版面與捲軸依次完成重新配置，再量測 Qt 邏輯像素。
    for _ in range(3):
        QApplication.processEvents()


def _bounds(parent, widget):
    return widget.rect().translated(widget.mapTo(parent, QPoint()))


def _check_row(parent, *widgets):
    """以目前字型與樣式的尺寸需求檢查文字、圖示、邊線與內距。"""
    for item in widgets:
        assert item.isVisible()
        assert parent.rect().contains(_bounds(parent, item))
        hint = item.minimumSizeHint()
        assert item.width() >= hint.width(), (item, item.width(), hint.width())
        # 目錄的建議高度用於排版。小視窗允許縮短，實際文字仍需放得下。
        assert item.height() >= max(item.minimumHeight(), item.fontMetrics().height())
    for a, b in combinations(widgets, 2):
        assert not _bounds(parent, a).intersects(_bounds(parent, b))


def _workspace(layout_window, *controls):
    window, panel, size = layout_window
    _settle()
    assert window.size() == size
    _check_row(window, window.new_tab, window.open_history, window.switch, window.stop_all_button)
    _check_row(panel.controls, *controls)
    _check_row(panel, panel.badge, panel.counter)
    # 側欄只能垂直捲動；即使捲軸隱藏，內容超出右緣時 maximum 仍會大於零。
    assert panel.column.horizontalScrollBar().maximum() == 0
    preview = panel.plate.currentWidget()
    assert preview.isVisible() and panel.controls.isVisible()
    assert window.rect().contains(_bounds(window, preview))
    assert window.rect().contains(_bounds(window, panel.controls))
    assert not _bounds(window, preview).intersects(_bounds(window, panel.controls))
    return [_bounds(window, item) for item in (preview, panel.controls, *controls)]


def _focus_controls(layout_window, controls):
    """焦點外框加粗時，整排操作與預覽位置仍須保持原狀。"""
    original = _workspace(layout_window, *controls)
    for control in controls:
        control.setFocus()
        assert _workspace(layout_window, *controls) == original
        assert control.hasFocus()
    return original


def test_home_and_disclosures(layout_window, qtbot):
    """目錄選取、展開細節與事件、切換主題時，圖版和播放鍵均應固定。"""
    window, panel, size = layout_window
    _settle()
    cover = _bounds(window, panel.cover)
    for index in range(1, len(panel.home_items) + 1):
        panel.select_entry(index)
        _settle()
        assert window.size() == size and _bounds(window, panel.cover) == cover
        _check_row(panel.home, *panel.home_items, panel.home_tip)

    # 逐格前進到第一個彈射提案，避免背景播放速度影響角度與時長的量測。
    panel.home_items[0].click()
    panel.pause.click()
    for _ in range(4):
        if panel.trace:
            break
        previous = panel.size.toolTip()
        panel.step.click()
        qtbot.waitUntil(lambda seen=previous: panel.size.toolTip() != seen, timeout=5000)
    assert panel.paused and panel.trace
    panel.speed.setCurrentIndex(0)
    controls = panel.pause, panel.step, panel.speed
    original = _focus_controls(layout_window, controls)
    assert panel.canvas.isVisible() and not panel.evidence.isVisible()
    # 實際可畫文字的寬度須扣掉下拉箭頭。
    option = QStyleOptionComboBox()
    panel.speed.initStyleOption(option)
    field = panel.speed.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, panel.speed
    )
    assert field.width() >= panel.speed.fontMetrics().horizontalAdvance(panel.speed.currentText())
    for action in (panel.details, panel.log_button, window.switch, panel.details, panel.log_button):
        action.click()
        assert _workspace(layout_window, *controls) == original
        assert panel.evidence.isVisible() == panel.details.isChecked()
        assert panel.events.isVisible() == panel.log_button.isChecked()
        _check_row(panel.intro, panel.intent, panel.angle, panel.duration, panel.bearing)
        for section in (panel.details, panel.log_button):
            _check_row(section, section.caption, section.summary, section.indicator)


def test_idle_device_controls(layout_window, samples):  # noqa: F811
    """只載入替身設定，檢查長名稱及最大場次。保留所有實機按鈕的待命狀態。"""
    window, panel, _ = layout_window
    panel.device = ScriptedDevice(samples, [])
    panel.loaded(samples[0])
    controls = panel.capture, panel.limit, panel.observe, panel.step, panel.start
    original = _focus_controls(layout_window, controls)
    profile = replace(samples[0], name="測試用的長關卡名稱" * 8)
    panel.loaded(profile)
    panel.limit.setValue(panel.limit.maximum())
    for _ in range(2):
        assert _workspace(layout_window, *controls) == original
        _check_row(panel.actions, panel.calibrate, panel.load, panel.more)
        assert panel.quest.toolTip() == profile.name
        editor = panel.limit.lineEdit()
        assert editor.contentsRect().width() >= editor.fontMetrics().horizontalAdvance(editor.text())
        assert editor.contentsRect().height() >= editor.fontMetrics().height()
        window.switch.click()
    assert panel.thread is None and panel.session is None
    assert not panel.device.calls and panel.device.seq == 0
