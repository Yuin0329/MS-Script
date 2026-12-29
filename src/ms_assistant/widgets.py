"""共用控制項、背景任務、播放時序及可篩選的匿名工作紀錄。"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Condition, Lock

from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .controller import Timing
from .style import IntegerSpin

# 裝置工作各自執行，短期任務不與長時間觀察共用執行緒。
POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="reader")


def text(value="", style="", wrap=False):
    item = QLabel(value)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setObjectName(style)
    item.setWordWrap(wrap)
    return item


def button(name, callback, style=""):
    item = QPushButton(name)
    item.setObjectName(style)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    item.clicked.connect(callback)
    return item


class Entry(QPushButton):
    """首頁目錄列。使用原生按鈕保留鍵盤焦點、讀屏名稱與整列點擊。"""

    def __init__(self, index, title, callback):
        super().__init__(title)
        self.index = index
        self.setObjectName("entry")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(64)
        self.setMaximumHeight(94)
        self.clicked.connect(callback)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = self.palette().windowText().color()
        accent = self.palette().highlight().color()
        painter.setPen(accent)
        number_font = QFont("Georgia")
        number_font.setItalic(True)
        number_font.setPixelSize(17)
        painter.setFont(number_font)
        painter.drawText(
            self.rect().adjusted(8, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, f"{self.index:02}"
        )
        # 斜箭頭不依賴特殊字型；滑鼠懸停或鍵盤選取時，與標題同步變色。
        hot = self.underMouse() or self.hasFocus()
        painter.setPen(QPen(accent if hot else ink, 1.8))
        tip = QPoint(self.width() - (9 if hot else 13), self.height() // 2 - 7)
        painter.drawLine(tip, tip + QPoint(-14, 14))
        painter.drawLine(tip, tip + QPoint(-13, 0))
        painter.drawLine(tip, tip + QPoint(0, 13))
        painter.end()


class Disclosure(QPushButton):
    """整列都可展開，以摘要代替常駐說明。支援 Tab 和空白鍵。"""

    def __init__(self, title, callback):
        super().__init__()
        self.setAccessibleName(title)
        self.setObjectName("disclosure")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.summary = text("", "sub")
        self.indicator = text("＋", "mint")
        layout = row(text(title, "section"), None, self.summary, self.indicator)
        layout.setContentsMargins(0, 6, 2, 6)
        self.setLayout(layout)
        self.toggled.connect(self._mark)
        self.clicked.connect(callback)

    def _mark(self, checked):
        self.indicator.setText("－" if checked else "＋")


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


def card(margin=16):
    panel = QFrame()
    panel.setObjectName("card")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(10)
    return panel, layout


def number(low, high, value, unit=""):
    item = IntegerSpin()
    item.setButtonSymbols(QSpinBox.ButtonSymbols.PlusMinus)
    item.setRange(low, high)
    item.setValue(int(value))
    item.setSuffix(unit)
    return item


class Async(QObject):
    """背景回傳以排程世代過濾，關閉視窗時直接失效。"""

    arrived = Signal(object, object, object)

    def __init__(self, owner):
        super().__init__(owner)
        self.version = 0
        self.arrived.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    def submit(self, task, success, error):
        self.version += 1
        version = self.version

        def send(future):
            try:
                self.arrived.emit(version, future, (success, error))
            except RuntimeError:
                pass  # 視窗已銷毀。

        POOL.submit(task).add_done_callback(send)

    def _deliver(self, version, future, callbacks):
        if version != self.version:
            return
        try:
            callbacks[0](future.result())
        except Exception as exc:  # noqa: BLE001
            # 背景讀取的例外須送回介面，避免按鈕留在忙碌狀態。
            callbacks[1](str(exc))


class Playback:
    """暫停時不推進虛擬時鐘；單格鍵只放行一張。"""

    def __init__(self):
        self.cv = Condition()
        self.stopped = self.paused = self.step = False
        self.speed = 1.0

    def change(self, *, pause=False, stop=False, step=False):
        with self.cv:
            self.paused, self.stopped, self.step = pause or step, stop or self.stopped, step
            self.cv.notify_all()

    def wait(self, delay):
        with self.cv:
            while not self.stopped:
                if self.step:
                    self.step = False
                    return True
                if self.paused:
                    self.cv.wait()
                elif delay <= 0:
                    return True
                else:
                    at = time.monotonic()
                    self.cv.wait(min(0.1, delay / self.speed))
                    delay -= (time.monotonic() - at) * self.speed
            return False


class Mailbox(QObject):
    """UI 忙碌時只保留最近影像，避免舊畫面積壓。"""

    ready = Signal()
    finished = Signal(object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.lock = Lock()
        self.item = None

    def put(self, item):
        with self.lock:
            notify = self.item is None
            self.item = item
        if notify:
            self.ready.emit()

    def take(self):
        with self.lock:
            value, self.item = self.item, None
        return value


class Preferences(QDialog):
    """設定僅套用到之後啟動的工作。異常原圖預設完全不儲存。"""

    def __init__(self, parent, timing, keep):
        super().__init__(parent)
        self.setWindowTitle("辨識與紀錄")
        layout = QFormLayout(self)
        self.fields = [
            number(50, 5000, timing.interval * 1000, " ms"),
            number(2, 10, timing.stable, " 張"),
            number(1, 60, timing.response, " 秒"),
            number(1, 600, timing.motion, " 秒"),
            number(1, 60, timing.unknown, " 秒"),
            number(1, 240, timing.total / 60, " 分鐘"),
            number(0, 200, keep, " 張"),
        ]
        for title, field in zip(
            [
                "擷取間隔",
                "連續穩定畫面",
                "回應期限",
                "動畫期限",
                "未知畫面期限",
                "工作最長時間",
                "保留異常原圖",
            ],
            self.fields,
        ):
            layout.addRow(title, field)
        self.fields[-1].setSpecialValueText("關閉")
        self.fields[-1].setToolTip("保留張數由所有工作共用。")
        layout.addRow(button("取消", self.reject), button("套用", self.accept, "primary"))

    def values(self):
        interval, stable, response, motion, unknown, total, keep = [v.value() for v in self.fields]
        return Timing(interval / 1000, stable, response, motion, unknown, total * 60), keep


class History(QDialog):
    """使用工作檔名與場次過濾。匯出僅包含目前選取的匿名 JSONL。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("工作紀錄")
        self.resize(920, 560)
        layout = QVBoxLayout(self)
        self.files, self.battle = QComboBox(), QComboBox()
        self.files.setMinimumWidth(300)
        self.rows = []
        self.reader = Async(self)
        self.table = QTableWidget(0, 6)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setHorizontalHeaderLabels(["秒", "場次", "狀態", "事件", "動作", "判斷與回應"])
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.info = text("請選擇工作", "sub")
        layout.addLayout(row(self.files, self.battle, None, button("匯出篩選結果", self.export)))
        layout.addWidget(self.table)
        layout.addWidget(self.info)
        for file in sorted(Path("runs").glob("*.jsonl"), reverse=True):
            self.files.addItem(file.stem, file)
        self.files.currentIndexChanged.connect(self.read)
        self.battle.currentIndexChanged.connect(self.display)
        self.read()

    def read(self):
        path = self.files.currentData()
        self.rows = []
        self.table.setRowCount(0)
        if path:
            self.info.setText("正在讀取…")
            self.reader.submit(
                lambda: [json.loads(line) for line in path.read_text("utf-8").splitlines()],
                self.loaded,
                self.info.setText,
            )
        else:
            self.info.setText("尚無紀錄")

    def loaded(self, rows):
        self.rows = rows
        self.battle.blockSignals(True)
        self.battle.clear()
        self.battle.addItem("全部場次", None)
        for value in sorted({r.get("battle", 0) for r in rows}):
            self.battle.addItem(f"第 {value} 場" if value else "準備階段", value)
        self.battle.blockSignals(False)
        self.display()

    def selected(self):
        n = self.battle.currentData()
        return [r for r in self.rows if n is None or r.get("battle", 0) == n]

    def display(self):
        rows = self.selected()
        self.table.setRowCount(min(len(rows), 1000))
        types = {
            "frame": "辨識",
            "simulated": "模擬",
            "pending": "待確認",
            "response": "回應",
            "end": "結束",
            "start": "開始",
            "resume": "恢復",
            "snapshot": "異常截圖",
        }
        for index, r in enumerate(rows[-1000:]):
            action = r.get("action") or r.get("suggestion") or {}
            fields = [
                r.get("t"),
                r.get("battle", 0),
                r.get("state", ""),
                types.get(r["event"], r["event"]),
                action.get("kind", ""),
                r.get("reason") or r.get("result", ""),
            ]
            for col, value in enumerate(fields):
                cell = QTableWidgetItem(str(value))
                cell.setToolTip(json.dumps(r, ensure_ascii=False, indent=1))
                self.table.setItem(index, col, cell)
        self.info.setText(f"{len(rows)} 筆" + (" · 僅顯示最近 1,000 筆" if len(rows) > 1000 else ""))
        self.info.setToolTip("停留可看細節，匯出包含所有符合項目。")
        self.table.scrollToBottom()

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "匯出紀錄", "周回紀錄.jsonl", "JSONL (*.jsonl)")
        if not path:
            return
        try:
            if Path(path).resolve() in [p.resolve() for p in Path("runs").glob("*.jsonl")]:
                raise ValueError("請選擇工作原始紀錄以外的檔案")
            with Path(path).open("w", encoding="utf-8") as out:
                for row_data in self.selected():
                    print(json.dumps(row_data, ensure_ascii=False), file=out)
            self.info.setText(f"已匯出至 {path}")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "無法匯出", str(exc))
