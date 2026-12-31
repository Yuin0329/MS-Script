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
from .style import Choice
from .widgets import Async, button, dialog_layout, row, text

# 首頁、工作台和連線視窗都使用相同入口名稱，不以裝置廠牌判定連線資格。
CONNECT_TITLE = "連接模擬器"


class Connection(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.resize(856, 552)
        self.jobs = Async(self)
        self.device = self.frame = None
        outer = dialog_layout(self, CONNECT_TITLE, text("唯讀核對", "sub"))
        self.setWindowTitle(f"{CONNECT_TITLE}  ·  唯讀核對")
        layout = QHBoxLayout()
        layout.setSpacing(24)
        outer.addLayout(layout, 1)
        self.preview = Canvas()
        self.preview.set_empty_message("選擇裝置以預覽")
        layout.addWidget(self.preview, 42)
        side = QVBoxLayout()
        side.setSpacing(10)
        layout.addLayout(side, 58)
        self.paths = Choice()
        self.paths.setAccessibleName("ADB 路徑")
        self.paths.setEditable(True)
        self.paths.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.paths.lineEdit().setPlaceholderText("請指定 adb.exe")
        self.paths.setMinimumWidth(210)
        self.paths.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        side.addLayout(row(text("01", "folio"), text("ADB 路徑", "section"), None))
        self.browse_button = button("瀏覽", self.browse)
        self._field(side, self.paths, self.browse_button)
        side.addSpacing(6)
        self.targets = Choice()
        self.targets.setAccessibleName("本機模擬器")
        self.targets.setMinimumWidth(210)
        self.targets.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        side.addLayout(row(text("02", "folio"), text("本機模擬器", "section"), None))
        self.refresh_button = button("重新整理", self.refresh)
        self._field(side, self.targets, self.refresh_button)
        side.addSpacing(4)
        self.info = text("", "controlLabel", True)
        self.hint = text("", "sub", True)
        self.package = text("", "mint", True)
        side.addWidget(self.info)
        side.addWidget(self.hint)
        side.addWidget(self.package)
        side.addStretch(1)
        self.confirm = button("確認並連接", self.accept, "primary")
        self.confirm.setMinimumWidth(130)
        cancel = button("取消", self.reject, "nav")
        cancel.setAutoDefault(False)
        self.confirm.setAutoDefault(False)
        side.addLayout(row(None, cancel, self.confirm))
        self.clear()
        self.info.setText("正在尋找本機 ADB…")
        self.targets.activated.connect(self.fetch)
        self.paths.currentTextChanged.connect(self.clear)
        self.paths.lineEdit().returnPressed.connect(self.refresh_button.click)
        self.jobs.submit(discover, self.found, self.failed)
        self.finished.connect(self.invalidate)

    @staticmethod
    def _field(layout, selector, action):
        """兩列的輸入區與按鈕共用基線，長路徑在欄位內水平捲動。"""
        action.setMinimumWidth(108)
        action.setAutoDefault(False)
        line = row(selector, action)
        line.setStretch(0, 1)
        layout.addLayout(line)

    def _highlight(self, active):
        """只強調下一個可用操作，不改動焦點或預設裝置。"""
        for control in (self.browse_button, self.refresh_button, self.confirm):
            role = "primary" if control is active else ""
            if control.objectName() != role:
                control.setObjectName(role)
                control.style().unpolish(control)
                control.style().polish(control)
                control.update()

    def _reset_preview(self):
        """更換路徑或裝置後不可沿用舊預覽或舊連線的確認資格。"""
        self.device = self.frame = None
        self.confirm.setEnabled(False)
        self.package.clear()
        self.package.hide()
        self.hint.hide()
        self.preview.show_frame(None)
        self._highlight(self.refresh_button if self.paths.currentText().strip() else self.browse_button)

    def failed(self, message):
        self._reset_preview()
        self.refresh_button.setEnabled(bool(self.paths.currentText().strip()))
        self.info.setText(message)

    def invalidate(self):
        self.jobs.version += 1

    def clear(self):
        self.invalidate()
        self.targets.clear()
        self.targets.addItem("請選擇裝置", None)
        self.targets.setEnabled(False)
        self._reset_preview()
        path = self.paths.currentText().strip()
        self.paths.setToolTip(path)
        self.refresh_button.setEnabled(bool(path))
        self.info.setText("按「重新整理」列出裝置。" if path else "請先指定 adb.exe。")

    def found(self, paths):
        self.paths.addItems(paths)
        if paths:
            self.info.setText("確認路徑後按「重新整理」。")
        else:
            self.info.setText("未找到 ADB")
            self.hint.setText("請選擇 Android SDK Platform-Tools 或模擬器內的 adb.exe。")
            self.hint.show()

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "指定 ADB", "", "ADB (adb.exe)")
        if path:
            self.paths.setEditText(path)
            self.refresh()

    def refresh(self):
        self.clear()
        path = self.paths.currentText().strip()
        if not path:
            return
        self._highlight(None)
        self.refresh_button.setEnabled(False)
        self.info.setText("正在列舉裝置…")
        self.jobs.submit(lambda: devices(path), self.listed, self.failed)

    def listed(self, rows):
        count = 0
        self.refresh_button.setEnabled(True)
        for item in rows:
            # 顯示名稱只供核對，是否可選仍只採用裝置層原本的 eligible。
            status = {
                "device": "可選取" if item.eligible else "不支援",
                "offline": "已離線",
                "unauthorized": "未授權",
            }
            self.targets.addItem(
                f"{item.serial}  ·  {status.get(item.state, item.state)}",
                item.serial if item.eligible else None,
            )
            if not item.eligible:
                self.targets.model().item(self.targets.count() - 1).setEnabled(False)
            count += int(item.eligible)
        self.targets.setEnabled(bool(rows))
        self._highlight(None if count else self.refresh_button)
        # 清單空白和清單中只有不合資格的裝置，對應不同的排查步驟。
        if count:
            self.info.setText(f"{count} 台可用，請選擇要核對的裝置。")
        elif rows:
            self.info.setText("沒有可連接的本機模擬器")
            self.hint.setText("請檢查裝置狀態與 ADB 授權，再按「重新整理」。")
        else:
            self.info.setText("尚未找到模擬器")
            self.hint.setText("請啟動模擬器並確認本機 ADB 已連線，再按「重新整理」。")
        self.hint.setVisible(not count)

    def fetch(self):
        self.invalidate()
        serial, path = self.targets.currentData(), self.paths.currentText().strip()
        self._reset_preview()
        if not serial:
            self.info.setText("請選擇要核對的裝置。")
            return
        self._highlight(None)
        self.info.setText("正在擷取最新畫面…")

        def read():
            device = Adb(path, serial)
            return device, device.capture()

        self.jobs.submit(read, self.show_result, self.failed)

    def show_result(self, result):
        self.device, self.frame = result
        self.preview.show_frame(self.frame.image)
        w, h = self.frame.size
        self.info.setText(f"{w} × {h} px　請核對遊戲畫面與套件。")
        self.package.setText(self.frame.package)
        self.package.show()
        self.confirm.setEnabled(True)
        self._highlight(self.confirm)
