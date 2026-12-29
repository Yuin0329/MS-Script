"""唯讀裝置選取。清單沒有預設目標，確認前要先看到即時畫面。"""

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QVBoxLayout,
)

from .canvas import Canvas
from .device import Adb, devices, discover
from .widgets import Async, button, row, text


class Connection(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("連接雷電  ·  唯讀核對")
        self.resize(780, 530)
        self.jobs = Async(self)
        self.device = self.frame = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        self.preview = Canvas()
        layout.addWidget(self.preview, 4)
        side = QVBoxLayout()
        side.setSpacing(12)
        layout.addLayout(side, 6)
        side.addWidget(text("連接雷電", "title"))
        self.paths = QComboBox()
        self.paths.setEditable(True)
        self.paths.setMinimumWidth(210)
        self.paths.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.paths.setMinimumContentsLength(22)
        side.addWidget(text("01　ADB 路徑", "section"))
        side.addLayout(row(self.paths, button("瀏覽", self.browse)))
        self.targets = QComboBox()
        self.targets.setMinimumContentsLength(20)
        self.targets.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        side.addWidget(text("02　裝置", "section"))
        side.addLayout(row(self.targets, button("重新整理", self.refresh)))
        self.info = text("正在尋找本機 ADB…", "sub", True)
        self.package = text("", "mint", True)
        side.addWidget(self.info)
        side.addWidget(self.package)
        side.addStretch()
        self.confirm = button("確認並連接", self.accept, "primary")
        self.confirm.setEnabled(False)
        side.addLayout(row(None, button("取消", self.reject), self.confirm))
        self.targets.activated.connect(self.fetch)
        self.paths.currentTextChanged.connect(self.clear)
        self.jobs.submit(discover, self.found, self.info.setText)
        self.finished.connect(self.invalidate)

    def invalidate(self):
        self.jobs.version += 1

    def clear(self):
        self.invalidate()
        self.targets.clear()
        self.targets.addItem("請選擇裝置", None)
        self.confirm.setEnabled(False)
        self.package.clear()
        self.preview.show_frame(None)
        self.info.setText("按「重新整理」列出裝置。")

    def found(self, paths):
        self.paths.addItems(paths)
        if paths:
            self.info.setText("確認路徑後按「重新整理」。")
        else:
            self.info.setText("未找到 ADB。請瀏覽雷電安裝資料夾或 Android Platform Tools。")

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "指定 ADB", "", "ADB (adb.exe)")
        if path:
            self.paths.setEditText(path)
            self.refresh()

    def refresh(self):
        self.clear()
        path = self.paths.currentText().strip()
        self.info.setText("正在列舉裝置…")
        self.jobs.submit(lambda: devices(path), self.listed, self.info.setText)

    def listed(self, rows):
        count = 0
        for item in rows:
            self.targets.addItem(
                f"{item.serial}  ·  {item.state}", item.serial if item.eligible else None
            )
            if not item.eligible:
                self.targets.model().item(self.targets.count() - 1).setEnabled(False)
            count += int(item.eligible)
        self.info.setText(
            f"{count} 台可用" if count else "找不到裝置。請開啟雷電及本機 ADB 後重新整理。"
        )

    def fetch(self):
        self.invalidate()
        serial, path = self.targets.currentData(), self.paths.currentText().strip()
        self.confirm.setEnabled(False)
        self.package.clear()
        self.preview.show_frame(None)
        if not serial:
            return
        self.info.setText("正在擷取最新畫面…")

        def read():
            device = Adb(path, serial)
            return device, device.capture()

        self.jobs.submit(read, self.show_result, self.info.setText)

    def show_result(self, result):
        self.device, self.frame = result
        self.preview.show_frame(self.frame.image)
        w, h = self.frame.size
        self.info.setText(f"{w} × {h} px　請核對遊戲畫面與套件。")
        self.package.setText(self.frame.package)
        self.confirm.setEnabled(True)
