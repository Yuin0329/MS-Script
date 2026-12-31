"""用真實 Qt 元件與離線管線擷取不同尺寸的畫面。所有紀錄放在隔離暫存區。"""

from __future__ import annotations

import argparse
import os
import tempfile
import time
from pathlib import Path
from threading import Event
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ms_assistant.connection import Connection
from ms_assistant.controller import Timing
from ms_assistant.device import Frame
from ms_assistant.editor import Editor
from ms_assistant.profiles import Page, make_template
from ms_assistant.replay import Replay
from ms_assistant.ui import Window, theme
from ms_assistant.widgets import History, Preferences


def sample(mask=False, headline="軌 道 試 驗 場"):
    """繪製獨立的合成練習圖。精靈照常透過 OpenCV 建模，不借用內建示範設定。"""
    image = QImage(420, 720, QImage.Format.Format_RGB32)
    image.fill(QColor("#F1EDDE"))
    pen = QPainter(image)
    pen.setRenderHint(QPainter.RenderHint.Antialiasing)
    navy, orange, cream, sea = "#1C3947", "#CD623B", "#F8F4DE", "#378679"

    def ball(x, y, radius, color):
        pen.setPen(Qt.PenStyle.NoPen)
        pen.setBrush(QColor(color))
        pen.drawEllipse(QPointF(x, y), radius, radius)

    def caption(x, y, w, h, value, size, color):
        font = QFont("Microsoft JhengHei UI")
        font.setBold(True)
        font.setPixelSize(size)
        pen.setFont(font)
        pen.setPen(QColor(color))
        pen.drawText(QRectF(x, y, w, h), Qt.AlignmentFlag.AlignCenter, value)

    for n in range(0, 720, 30):
        pen.setPen(QColor("#D7D8C7"))
        pen.drawLine(0, n, 420, n)
        pen.drawLine(n, 0, n, 720)
    pen.fillRect(24, 24, 372, 80, QColor(navy))
    caption(27, 24, 264, 80, headline, 30, cream)
    caption(291, 24, 100, 80, "02", 44, cream)
    ball(312, 221, 48, orange)
    for x, y, rx, ry in [(172, 300, 124, 135), (208, 368, 170, 225), (268, 470, 102, 90)]:
        pen.setBrush(Qt.BrushStyle.NoBrush)
        pen.setPen(QPen(QColor(navy), 1.5))
        pen.drawEllipse(QPointF(x, y), rx, ry)
    ball(136, 260, 89, sea)
    pen.save()
    pen.translate(136, 260)
    pen.rotate(32)
    pen.setPen(QPen(QColor(cream), 1.5))
    pen.setBrush(Qt.BrushStyle.NoBrush)
    for n in range(7, 90, 9):
        pen.drawEllipse(QPointF(), n, 89)
    pen.restore()
    for x, y, r, color in [
        (287, 385, 19, navy),
        (58, 477, 12, sea),
        (204, 508, 41, orange),
        (204, 508, 19, cream),
        (204, 508, 10, navy),
        (360, 144, 8, navy),
        (330, 551, 14, navy),
    ]:
        ball(x, y, r, color)
    pen.fillRect(54, 612, 312, 76, QColor(orange))
    caption(54, 612, 312, 76, "可 以 出 手", 32, cream)
    if mask:
        pen.fillRect(0, 0, 420, 124, QColor(navy))
        caption(0, 0, 420, 124, "載入中", 28, cream)
    pen.end()
    return np.frombuffer(image.constBits(), np.uint8).reshape(720, 420, 4)[:, :, :3].copy()


class Observer:
    """只能回傳本地測試樣本的裝置替身，刻意不提供觸控方法。"""

    serial = "sample-01"
    revision = ""
    sequence = 0

    def __init__(self):
        self.image = sample()

    def check_connection(self):
        pass

    def capture(self):
        self.sequence += 1
        return Frame(
            self.image, self.serial, self.sequence, time.monotonic(), "sample.orbit", self.revision
        )


def wait_for(predicate, seconds=12):
    """等待背景結果回主執行緒，避免以固定延遲猜測畫面是否就緒。"""
    until = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() > until:
            raise TimeoutError("截圖等待逾時")
        QApplication.processEvents()
        time.sleep(0.01)


def take_pages(app, target, width, height, full=True):
    window = Window()
    window.resize(width, height)
    window.show()
    panel = window.tabs.currentWidget()
    target.mkdir(exist_ok=True, parents=True)

    def capture(widget, name):
        # 同一張原圖在同一時點切換兩份色票，檢查圖層與原圖彼此隔離。
        for dark in (False, True):
            if window.dark != dark:
                window.toggle_theme()
            for _ in range(3):
                app.processEvents()
            pixmap = widget.grab()
            suffix = "-dark" if dark else ""
            # 儲存本身不可寫在 assert 內，否則 Python 最佳化模式會跳過輸出。
            path = target / (name + suffix + ".png")
            if not pixmap.save(str(path)):
                raise OSError(f"無法寫入截圖 {path}")
            if not dark:
                print(
                    f"{name} {widget.width()}x{widget.height()} @ {pixmap.devicePixelRatio():.2f}",
                    flush=True,
                )
        window.toggle_theme()

    window.centralWidget().setFocus()
    capture(window, "home")
    if full:
        panel.home_items[2].setFocus(Qt.FocusReason.TabFocusReason)
        QTest.qWait(180)
        capture(window, "focus")
    # 只暫停測試影像來源，讓第二場的手勢與事件能以相同內容比較。
    player = Replay.demo(2)
    play = player.play
    hold, resume = Event(), Event()

    def feed(wait):
        for item in play(wait):
            yield item
            if item.action and item.action.gesture and item.decision.wins == 1:
                hold.set()
                if not resume.wait(20):
                    raise TimeoutError("未釋放預覽影像")

    player.play = feed
    panel.speed.setCurrentIndex(3)
    panel.start_replay("demo", 2, lambda: player)
    try:
        wait_for(lambda: hold.is_set() and panel.trace is not None)
        capture(window, "demo")
        panel.details.click()
        panel.log_button.click()
        capture(window, "expanded")
        panel.log_button.click()
        panel.details.click()
        if full:
            window.add()
            window.tabs.setCurrentWidget(panel)
            capture(window, "multi")
            window.close_tab(1)
            panel.pause.click()
            capture(window, "paused")
            panel.pause.click()
    finally:
        resume.set()
        wait_for(lambda: panel.thread is None)
    assert panel.reason.text() == "完成 2 / 2 場，已達上限"
    capture(window, "done")
    if full:
        history = History(window)
        history.resize(min(width, 1000), min(height, 690))
        history.show()
        wait_for(lambda: history.table.rowCount() > 0)
        capture(history, "history")
        history.close()
        config = Preferences(window, Timing(), 0)
        config.show()
        capture(config, "preferences")
        config.close()
        with (
            patch("ms_assistant.connection.discover", return_value=["adb.exe"]),
            patch("ms_assistant.connection.devices", return_value=[]),
        ):
            link = Connection(window)
            link.show()
            wait_for(lambda: link.paths.count() > 0)
            link.refresh()
            # 等待空清單的非同步回應，舊版與新版使用不同的名稱。
            wait_for(lambda: link.info.text().startswith("尚未找到"))
            capture(link, "connection")
            link.close()
    empty = Editor()
    empty.set_connected(False)
    empty.resize(width, height)
    empty.show()
    QTest.qWait(120)
    capture(empty, "editor")
    empty.close()
    editor = Editor(images=[sample()], package="sample.orbit")
    editor.set_connected(False)
    editor.resize(width, height)
    editor.show()
    editor.name.setText("軌道試驗場")
    editor.tabs.setCurrentIndex(1)
    for box in [(28, 28, 284, 100), (60, 617, 360, 682)]:
        editor._mark(box)
        wait_for(lambda: not editor._busy)
    wait_for(
        lambda: editor.canvas.recognition is not None and editor.canvas.recognition.state == "TURN_READY"
    )
    capture(editor, "selection")
    editor.tabs.setCurrentIndex(2)
    editor._mark((24, 120, 396, 597))
    editor._mark((204, 508))
    editor.angle.setValue(-72)
    wait_for(lambda: editor.canvas.recognition is not None)
    capture(editor, "gesture")
    editor.tabs.setCurrentIndex(3)
    wait_for(lambda: editor.canvas.recognition is not None)
    capture(editor, "validation")
    if full:
        if hasattr(editor, "save_dialog"):
            summary = editor.save_dialog(editor.profile.missing(1), editor.profile.missing(2))
            summary.show()
            capture(summary, "save")
            summary.close()
        editor.tabs.setCurrentIndex(0)
        editor.route_toggle.setChecked(True)
        editor.name.setText("軌道試驗場　長關卡名稱與固定隊伍　第二階段　第一關")
        wait_for(lambda: editor.canvas.recognition is not None)
        capture(editor, "route")
        if hasattr(panel, "confirmation"):
            # 核對對話框只展示並取消，不賦予操作資格。
            panel.return_home.click()
            panel.device = observer = Observer()
            panel.show_capture(observer.capture())
            # 用獨立合成頁補足單場模板；只開啟核對對話框並取消，從不啟動輸入。
            for page, headline in (("IN_MOTION", "移 動 中"), ("VICTORY", "通 關 成 功")):
                editor.profile.pages[page] = Page(
                    make_template(sample(headline=headline), (28, 28, 284, 100))
                )
            assert not editor.profile.missing(1), editor.profile.missing(1)
            panel.loaded(editor.profile)
            capture(window, "ready")
            assert panel.step.isEnabled()
            dialog = panel.confirmation("step", 1)
            dialog.show()
            capture(dialog, "confirm")
            dialog.reject()
            panel.observe.click()
            try:
                wait_for(lambda: panel.trace is not None)
                capture(window, "observe")
                observer.image = sample(mask=True)
                wait_for(lambda: panel.canvas.recognition.state == "UNKNOWN")
                capture(window, "unknown")
            finally:
                panel.cancel()
                wait_for(lambda: panel.thread is None)
    editor.close()
    window.close()
    app.processEvents()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--size", default="1070x800")
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    target = args.output.resolve()
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    theme(app)
    original = Path.cwd()
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("ms_assistant.device._command", side_effect=AssertionError("離線畫面不得使用 ADB")),
    ):
        try:
            os.chdir(folder)
            take_pages(app, target, *map(int, args.size.split("x")), full=not args.quick)
        finally:
            os.chdir(original)


if __name__ == "__main__":
    main()
