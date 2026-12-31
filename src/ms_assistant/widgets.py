"""共用控制項、背景任務、播放時序及可篩選的匿名工作紀錄。"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path
from threading import Condition, Lock

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .controller import VERB, Timing, label
from .style import Choice, IntegerSpin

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


class Disclosure(QPushButton):
    """整列都可展開，以摘要代替常駐說明。支援 Tab 和空白鍵。"""

    def __init__(self, title, callback):
        super().__init__()
        self.setAccessibleName(title)
        self.setObjectName("disclosure")
        self.setMinimumHeight(40)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.summary = text("", "sub")
        self.indicator = text("＋", "mint")
        self.caption = text(title, "controlLabel")
        layout = row(self.caption, None, self.summary, self.indicator)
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


def dialog_layout(dialog, title, caption):
    """次級視窗共用刊頭、細線及邊距，操作區從同一基線開始。"""
    dialog.setWindowTitle(title)
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(28, 22, 28, 24)
    outer.setSpacing(16)
    outer.addLayout(row(text(title, "title"), None, caption))
    divider = QFrame()
    divider.setObjectName("blackRule")
    outer.addWidget(divider)
    return outer


class ReviewDialog(QDialog):
    """對話框預設選取消。只有明確選擇肯定動作才接受，Esc 沿用主視窗全停。"""

    def __init__(self, parent, title, detail, *, caption="", fields=(), action="", warning=""):
        super().__init__(parent)
        self.setMinimumWidth(566 if fields else 420)
        outer = dialog_layout(self, title, text(caption, "sub"))
        if fields:
            grid = QGridLayout()
            grid.setSpacing(12)
            grid.setColumnStretch(1, 1)
            for i, (key, value) in enumerate(fields):
                grid.addWidget(text(key, "sub"), i, 0, Qt.AlignmentFlag.AlignTop)
                label_field = text(value, "controlLabel")
                label_field.ensurePolished()
                # 超長名稱、無空格的套件名可以換行及捲動，重要內容不可直接截短。
                if label_field.fontMetrics().horizontalAdvance(value) > 400 or "\n" in value:
                    label_field = QPlainTextEdit()
                    label_field.setObjectName("reviewText")
                    label_field.setReadOnly(True)
                    label_field.setFixedHeight(62)
                    label_field.setPlainText(value)
                    label_field.setAccessibleName(key)
                    label_field.document().setDocumentMargin(0)
                else:
                    label_field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                grid.addWidget(label_field, i, 1)
            outer.addLayout(grid)
            line = QFrame()
            line.setObjectName("rule")
            outer.addWidget(line)
        outer.addWidget(text(detail, "copy", True))
        if warning:
            outer.addWidget(text(warning, "warning", True))
        self.cancel = button("取消" if action else "關閉", self.reject, "outline")
        self.cancel.setDefault(True)
        self.cancel.setMinimumWidth(96)
        footer = row(None, self.cancel)
        if action:
            self.proceed = button(action, self.accept, "primary" if fields else "danger")
            self.proceed.setAutoDefault(False)
            self.proceed.setMinimumWidth(124)
            footer.addWidget(self.proceed)
        outer.addLayout(footer)
        self.cancel.setFocus()

    def ask(self):
        try:
            return self.exec() == QDialog.DialogCode.Accepted
        finally:
            self.deleteLater()


class Preferences(QDialog):
    """設定僅套用到之後啟動的工作。異常原圖預設完全不儲存。"""

    def __init__(self, parent, timing, keep):
        super().__init__(parent)
        layout = dialog_layout(self, "辨識與紀錄", text("套用於下次啟動的工作", "sub"))
        self.resize(704, 424)
        self.fields = [
            number(50, 5000, timing.interval * 1000, " ms"),
            number(2, 10, timing.stable, " 張"),
            number(1, 60, timing.response, " 秒"),
            number(1, 600, timing.motion, " 秒"),
            number(1, 60, timing.unknown, " 秒"),
            number(1, 240, timing.total / 60, " 分鐘"),
            number(0, 200, keep, " 張"),
        ]
        # 分欄僅改變顯示順序，設定讀回仍依 Timing 的原始欄位順序。
        titles = ("擷取間隔", "連續穩定畫面", "動作回應", "戰鬥動畫", "未知畫面", "工作總長", "保留原圖")
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(4, 1)
        grid.addWidget(text("畫面辨識", "section"), 0, 0, 1, 2)
        grid.addWidget(text("異常紀錄", "section"), 3, 0, 1, 2)
        grid.addWidget(text("等待期限", "section"), 0, 3, 1, 2)
        divider = QFrame()
        divider.setObjectName("vertical")
        grid.addWidget(divider, 0, 2, 5, 1)
        # 共用橫向格線，不讓第二個小標把左欄輸入框推離相鄰欄位。
        positions = ((1, 0), (2, 0), (1, 3), (2, 3), (3, 3), (4, 3), (4, 0))
        for title, field, (r, c) in zip(titles, self.fields, positions):
            field.setAccessibleName(title)
            field.setMinimumWidth(126)
            caption = text(title, "controlLabel")
            caption.setBuddy(field)
            caption.setMinimumWidth(110)
            grid.addWidget(caption, r, c)
            grid.addWidget(field, r, c + 1)
        layout.addLayout(grid)
        # 鍵盤依欄移動，從上到下後再移到右欄。
        order = [self.fields[i] for i in (0, 1, 6, 2, 3, 4, 5)]
        for current, following in pairwise(order):
            self.setTabOrder(current, following)
        self.fields[-1].setSpecialValueText("關閉")
        self.fields[-1].setToolTip("保留張數由所有工作共用。")
        layout.addStretch()
        divider = QFrame()
        divider.setObjectName("rule")
        layout.addWidget(divider)
        save = button("套用", self.accept, "primary")
        save.setMinimumWidth(104)
        save.setDefault(True)
        layout.addLayout(row(None, button("取消", self.reject, "nav"), save))

    def values(self):
        interval, stable, response, motion, unknown, total, keep = [v.value() for v in self.fields]
        return Timing(interval / 1000, stable, response, motion, unknown, total * 60), keep


class _EventTable(QTableWidget):
    """在縮放及調整視窗時盡量保留完整文字列，使用者讀舊紀錄時不拉回底部。"""

    def resizeEvent(self, event):
        bar = self.verticalScrollBar()
        follow = bar.value() == bar.maximum()
        super().resizeEvent(event)
        height = self.viewport().height()
        rows = max(1, round(height / 37))
        size = max(34, min(40, height // rows))
        if size != self.verticalHeader().defaultSectionSize():
            self.verticalHeader().setDefaultSectionSize(size)
        if follow:
            self.scrollToBottom()


class History(QDialog):
    """使用工作檔名與場次過濾。匯出僅包含目前選取的匿名 JSONL。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.resize(936, 588)
        self.setMinimumWidth(736)
        self.info = text("", "sub")
        layout = dialog_layout(self, "工作紀錄", self.info)
        self.files, self.battle = Choice(), Choice()
        self.files.setAccessibleName("選擇工作")
        self.battle.setAccessibleName("篩選場次")
        self.files.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.files.setMinimumContentsLength(29)
        self.battle.setMinimumWidth(126)
        self.battle.addItem("全部場次", None)
        self.export_button = button("匯出篩選結果", self.export, "primary")
        self.rows = []
        self.reader = Async(self)
        self.table = _EventTable(0, 6)
        self.table.setAccessibleName("工作事件")
        # 表頭也是 QAbstractItemView；移除繼承自清單的第二層外框及內距，以免文字被裁切。
        self.table.setStyleSheet("""
            QTableWidget {padding:0; border:1px solid palette(mid);}
            QTableWidget:focus {padding:0; border:1px solid palette(highlight);}
            QHeaderView {padding:0; border:0;}
            QTableWidget::item {padding:0 6px;}
            QTableWidget::item:selected {background:palette(highlight); color:palette(highlighted-text);}
        """)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setVerticalScrollMode(QTableWidget.ScrollMode.ScrollPerItem)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setHorizontalHeaderLabels(["經過時間", "場次", "狀態", "事件", "動作", "判斷與回應"])
        header = self.table.horizontalHeader()
        self.table.horizontalHeaderItem(5).setTextAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(56)
        for col, width in enumerate((106, 62, 134, 94, 98)):
            self.table.setColumnWidth(col, width)
        self.table.verticalHeader().setDefaultSectionSize(37)
        self.table.verticalHeader().hide()
        self.empty = text("尚無工作紀錄", "sub")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addLayout(row(self.files, self.battle, None, self.export_button))
        layout.addWidget(self.table)
        layout.addWidget(self.empty, 1)
        for file in sorted(Path("runs").glob("*.jsonl"), reverse=True):
            self.files.addItem(self._file_caption(file), file)
        for control in (self.files, self.battle, self.export_button):
            control.setVisible(bool(self.files.count()))
        self.files.currentIndexChanged.connect(self.read)
        self.battle.currentIndexChanged.connect(self.display)
        self.read()

    @staticmethod
    def _file_caption(path):
        """清單顯示工作起始時間和模式，檔案路徑仍由項目資料直接保留。"""
        modes = {
            "demo": "離線示範",
            "replay": "檔案回放",
            "observe": "只觀察",
            "step": "單步操作",
            "run": "限場周回",
        }
        parts = path.stem.split("-")
        if len(parts) != 5 or parts[3] not in modes:
            return path.stem
        try:
            stamp = time.strptime("-".join(parts[:2]), "%Y%m%d-%H%M%S")
        except ValueError:
            return path.stem
        return f"{time.strftime('%Y/%m/%d   %H:%M:%S', stamp)}.{parts[2][:3]}    {modes[parts[3]]}"

    def read(self):
        path = self.files.currentData()
        self.rows = []
        self.table.setRowCount(0)
        self.table.hide()
        self.empty.show()
        self.info.clear()
        self.battle.setEnabled(False)
        self.export_button.setEnabled(False)
        self.files.setToolTip(path.name if path else "")
        if path:
            self.empty.setText("正在讀取…")
            self.reader.submit(
                lambda: [json.loads(line) for line in path.read_text("utf-8").splitlines()],
                self.loaded,
                self.empty.setText,
            )
        else:
            self.empty.setText("尚無工作紀錄，啟動工作後即可查看。")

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
        self.battle.setEnabled(bool(self.rows))
        self.export_button.setEnabled(bool(rows))
        self.empty.setVisible(not rows)
        self.empty.setText("沒有符合的事件")
        self.table.setVisible(bool(rows))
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
        # 只翻譯顯示用的文字，完整原始欄位仍由提示與匯出提供。
        numeric = QFont("Consolas")
        numeric.setPixelSize(15)
        for index, r in enumerate(rows[-1000:]):
            action = r.get("action") or r.get("suggestion") or {}
            kind = action.get("kind") or (r.get("action_id") or "").split("/")[-1]
            state = r.get("state")
            status = {"DONE": "已完成", "PAUSED": "已暫停", "STOPPED": "已停止"}.get(r.get("status"), "")
            elapsed = round((r.get("t") or 0) * 1000)
            minutes, remaining = divmod(elapsed, 60000)
            fields = [
                f"{minutes:02}:{remaining // 1000:02}.{remaining % 1000:03}",
                r.get("battle") or "—",
                label(state) if state else status,
                types.get(r["event"], r["event"]),
                VERB.get(kind, kind),
                r.get("reason") or r.get("result", ""),
            ]
            details = json.dumps(r, ensure_ascii=False, indent=1)
            for col, value in enumerate(fields):
                cell = QTableWidgetItem(str(value))
                if col < 2:
                    cell.setFont(numeric)
                if col < 5:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setToolTip(details)
                self.table.setItem(index, col, cell)
        self.info.setText(f"{len(rows)} 筆" + (" · 僅顯示最近 1,000 筆" if len(rows) > 1000 else ""))
        self.info.setToolTip("停留可看細節，匯出包含所有符合項目。")
        # 初次顯示或切換檔案後須等待 Qt 完成欄寬配置，再捲到最後一筆。
        QTimer.singleShot(0, self.table, self.table.scrollToBottom)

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
            self.info.setText(f"已匯出 {len(self.selected())} 筆")
            self.info.setToolTip(path)
        except (OSError, ValueError) as exc:
            ReviewDialog(self, "無法匯出", str(exc)).ask()
