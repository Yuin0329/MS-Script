"""關卡設定精靈。只處理記憶體影像與本機檔案，不持有裝置或觸控輸出器。"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .canvas import Canvas
from .device import decode_png
from .profiles import Page, Profile, is_demo, make_template, save_profile
from .strategy import Strategy, plan
from .style import DecimalSpin, IntegerSpin
from .vision import recognize, validate_sample

# 提示只描述取樣時機。實際目標、方向與頁面順序一律由操作者確認。
STATES = {
    "QUEST_LIST": ("關卡清單", "框清單標題和指定關卡。用相鄰關卡做反例。"),
    "FRIEND_LIST": ("選擇好友", "框頁首和可選角色列。依優先順序增加好友，另取不可選畫面當反例。"),
    "START_READY": ("出擊確認", "框可核對關卡及固定隊伍的區域，再框一般體力出擊按鈕。"),
    "TURN_READY": ("可出手", "先框穩定的戰鬥介面，再框獨立的可操作提示。換角色後再驗證。"),
    "IN_MOTION": ("已出手", "框移動或敵方回合的明確特徵。不可只靠回合提示消失。"),
    "VICTORY": ("勝利", "框能區分勝敗的標誌。跑多場時，還需框下一頁按鈕和點擊區。"),
    "REPLAY_READY": ("再次挑戰", "核對同關再戰入口。避開購買、補體或消耗額外道具。"),
    "BLOCKED": ("阻擋視窗", "只在遇到補體、敗北、復活或公告時取樣。每種視窗各存一頁。"),
}


def _page_name(state):
    """介面用短中文名稱，內部代號保留在提示與儲存摘要。"""
    if state in STATES:
        return STATES[state][0]
    if state.startswith(("RESULT_", "BLOCKED_")):
        return ("結算 " if state.startswith("RESULT_") else "阻擋 ") + state.split("_")[-1]
    return {"UNKNOWN": "無法判定"}.get(state, state)


def _button(text, on_click, primary=False):
    button = QPushButton(text)
    button.setAutoDefault(False)
    if primary:
        button.setObjectName("primary")
    button.clicked.connect(on_click)
    return button


def _row(*widgets):
    line = QHBoxLayout()
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(8)
    for widget in widgets:
        line.addWidget(widget)
    return line


class _Paragraph(QLabel):
    """QFormLayout 在 Windows 改變捲軸寬度時，重新量測中文字的實際行數。"""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._measure()

    def setText(self, text):
        super().setText(text)
        self._measure()

    def _measure(self):
        if self.width() > 100:
            self.setMinimumHeight(max(0, self.heightForWidth(self.width())))


def _label(text="", role=""):
    label = _Paragraph(text)
    label.setObjectName(role)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _heading(text, role="section"):
    """欄頭及圖說沿用主題字體，讓明暗模式有相同的版面層次。"""
    label = QLabel(text)
    label.setObjectName(role)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _rule(role="rule"):
    line = QFrame()
    line.setObjectName(role)
    if role == "vertical":
        line.setFixedWidth(1)
        line.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
    else:
        line.setFixedHeight(2 if role == "blackRule" else 1)
        line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return line


def _number(low, high, value, suffix="", precision=None):
    spin = IntegerSpin() if precision is None else DecimalSpin()
    spin.setButtonSymbols(QSpinBox.ButtonSymbols.PlusMinus)
    if precision is not None:
        spin.setDecimals(precision)
        spin.setSingleStep(10**-precision)
    spin.setRange(low, high)
    spin.setValue(value)
    spin.setSuffix(suffix)
    spin.setKeyboardTracking(False)
    return spin


def _combo(items):
    box = QComboBox()
    for key, title in items.items():
        box.addItem(title, key)
    return box


def _choose(box, value):
    box.setCurrentIndex(box.findData(value))


class Editor(QDialog):
    """沿用既有設定時另複製一份草稿，取消或存檔失敗均不得修改執行中設定。"""

    saved = Signal(object)
    captureRequested = Signal()
    _finished = Signal(object, object, object)

    def __init__(self, parent=None, profile=None, images=(), package=""):
        super().__init__(parent)
        if profile is not None and profile.demo:
            raise ValueError("示範設定僅供離線回放，請建立新的關卡設定。")
        self.profile = deepcopy(profile) if profile else Profile("", package, (0, 0))
        self._initial_route = dict(self.profile.route)
        self.image = None
        self._frames = []
        self._count = 0
        self._revision = 0
        self._closed = False
        self._busy = False
        self._preview_job = None
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="calibration")
        self._finished.connect(self._receive, Qt.ConnectionType.QueuedConnection)
        self._debounce = QTimer(self, singleShot=True, interval=90)
        self._debounce.timeout.connect(self._preview)
        self._burst_end = 0
        self._burst_timer = QTimer(self, singleShot=True)
        self._burst_timer.timeout.connect(self._capture_next)
        self._stop_timer = QTimer(self, singleShot=True, interval=5000)
        self._stop_timer.timeout.connect(self._end_burst)
        self._safe = self.profile.strategy.safe if self.profile.strategy else None
        self._start = self.profile.strategy.start if self.profile.strategy else None
        self._forbidden = list(self.profile.strategy.forbidden) if self.profile.strategy else []
        self._build()
        self.finished.connect(self._shutdown)
        for image in images:
            try:
                if package and self.profile.package and package != self.profile.package:
                    raise ValueError("前景與已載入設定不符，請核對套件。")
                self._append(image, "暫存截圖")
            except ValueError as exc:
                # 重載設定時的前一張截圖可能來自不同裝置。保留編輯能力，但不沿用該圖。
                self.notice.setText(f"略過暫存圖  ·  {exc}")
        if self._frames:
            self._show_index(len(self._frames) - 1)
        self._sync_settings()
        self._change_page()

    def _build(self):
        self.setWindowTitle("關卡校準精靈  ·  唯讀編輯")
        area = self.screen().availableGeometry()
        self.resize(min(1100, area.width() - 24), min(825, area.height() - 48))
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 20, 12)
        root.setSpacing(9)
        self.burst = _button("暫存 5 秒", self._toggle_burst)
        self.capture = _button("擷取", lambda: self.captureRequested.emit())
        self.export = _button("另存原圖", self._export)
        self.export.setEnabled(False)
        self.history = QComboBox()
        self.history.setPlaceholderText("尚無樣本")
        self.history.setMinimumContentsLength(7)
        self.history.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.history.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.history.currentIndexChanged.connect(self._show_index)
        # 頁眉只放取樣工具；截圖選單跟著左欄，設定與驗證固定在右欄。
        top = _row(_heading("關卡校準", "title"))
        top.setSpacing(10)
        top.addStretch(1)
        top.addWidget(self.capture)
        top.addWidget(self.burst)
        top.addWidget(_button("匯入 PNG", self._import))
        top.addWidget(self.export)
        root.addLayout(top)
        root.addWidget(_rule("blackRule"))
        body = QHBoxLayout()
        body.setSpacing(15)
        root.addLayout(body, 1)
        left = QVBoxLayout()
        left.setSpacing(8)
        body.addLayout(left, 6)
        self.figure = _heading("FIG.", "kicker")
        self.source = _heading("", "sub")
        self.canvas = Canvas()
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.canvas.marked.connect(self._mark)
        self.canvas.cursorMoved.connect(self._cursor)
        self.coord = _heading("", "sub")
        self.coord.setMinimumWidth(90)
        self.coord.setAlignment(Qt.AlignmentFlag.AlignRight)
        left.addLayout(_row(self.figure, self.history, self.source))
        left.addWidget(self.canvas, 1)
        self.legend = _label(role="sub")
        self.legend.setToolTip(
            "藍虛線 搜尋區　綠框 命中　橘虛線 次佳　紅框 未通過\n黃圈 點擊　紫虛線 允許區　紅虛線 禁區"
        )
        left.addLayout(_row(self.legend, self.coord))
        body.addWidget(_rule("vertical"))
        right = QVBoxLayout()
        right.setSpacing(8)
        body.addLayout(right, 5)
        self.tabs = QTabWidget()
        self.tabs.setMinimumWidth(350)
        right.addWidget(self.tabs, 1)
        self._settings_tab()
        self._template_tab()
        self._gesture_tab()
        self._validate_tab()
        self.tabs.currentChanged.connect(self._refresh)
        self.feedback_rule = _rule()
        right.addWidget(self.feedback_rule)
        self.feedback_title = _heading("試辨識", "mint")
        self.feedback = _label()
        self.feedback.setMinimumHeight(36)
        right.addLayout(_row(self.feedback_title, self.feedback))
        root.addWidget(_rule())
        self.folio = _heading("01  /  04", "folio")
        self.notice = _label(role="sub")
        self.notice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.save_button = _button("儲存設定", self._save_as, True)
        footer = _row(self.folio, self.notice, _button("關閉", self.reject), self.save_button)
        footer.setSpacing(12)
        footer.setStretch(1, 1)
        root.addLayout(footer)

    def _tab(self, title):
        # 低高度筆電及高 DPI 下，右側可以獨立捲動，預覽與儲存永遠可見。
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        panel = QWidget()
        form = QFormLayout(panel)
        form.setContentsMargins(1, 12, 10, 9)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        scroll.setWidget(panel)
        self.tabs.addTab(scroll, title)
        return form

    def _settings_tab(self):
        form = self._tab("01  關卡")
        p = self.profile
        self.name = QLineEdit(p.name)
        self.name.setPlaceholderText("關卡或隊伍名稱")
        self.package = QLineEdit(p.package)
        self.package.setPlaceholderText("遊戲前景套件")
        self.entry = _combo({"TURN_READY": "戰鬥中", "QUEST_LIST": "關卡清單"})
        self.entry.setToolTip("第一次可從戰鬥中開始。若從清單開始，請先開啟指定關卡清單。")
        _choose(self.entry, p.start)
        form.addRow("關卡名稱", self.name)
        form.addRow("套件名稱", self.package)
        form.addRow("起始位置", self.entry)
        self.quest = _combo({"": "尚未確認", "FRIEND_LIST": "選擇好友", "START_READY": "出擊確認"})
        # 原本沒有經過的頁面不建立對應轉移，避免誤走示範路線。
        self.friend = QCheckBox("選擇好友後進入出擊確認")
        self.launch = _combo(
            {"": "尚未確認", "TURN_READY": "可出手", "IN_MOTION": "已出手", "both": "可出手或已出手"}
        )
        self.results = _number(-1, 999, -1, " 頁")
        self.results.setSpecialValueText("尚未確認")
        self.replay = _combo(
            {
                "": "尚未確認",
                "FRIEND_LIST": "選擇好友",
                "START_READY": "出擊確認",
                "TURN_READY": "可出手",
                "IN_MOTION": "已出手",
            }
        )
        for state, box in (
            ("QUEST_LIST", self.quest),
            ("START_READY", self.launch),
            ("REPLAY_READY", self.replay),
        ):
            route = p.route.get(state, ())
            if len(route) == 1:
                _choose(box, route[0])
            elif route:
                box.addItem("沿用已確認的分支", "custom")
                _choose(box, "custom")
        self.friend.setChecked(bool(p.route.get("FRIEND_LIST")))
        if p.route.get("VICTORY"):
            self.results.setValue(sum(state.startswith("RESULT_") for state in p.route))
        # 單場從戰鬥開始不需填路線。收合只切換可見性，保留所有已確認的後繼頁面。
        self.route_toggle = QPushButton()
        self.route_toggle.setAutoDefault(False)
        self.route_toggle.setCheckable(True)
        self.route_toggle.setObjectName("nav")
        self.route_toggle.setToolTip("從清單開始或要重打時，請填入實際經過的頁面。")
        self.route_panel = QWidget()
        routes = QFormLayout(self.route_panel)
        routes.setContentsMargins(0, 0, 0, 0)
        routes.setHorizontalSpacing(12)
        routes.setVerticalSpacing(8)
        routes.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        routes.addRow("點關卡後", self.quest)
        routes.addRow(self.friend)
        routes.addRow("出擊後", self.launch)
        routes.addRow("中間結算", self.results)
        self.results.setToolTip("只計算勝利和再挑戰之間的結算頁數。直接到再挑戰請填 0。")
        routes.addRow("再挑戰後", self.replay)
        form.addRow(_row(self.route_toggle, _rule()))
        form.addRow(self.route_panel)
        self.route_toggle.toggled.connect(self._toggle_route)
        self.route_toggle.setChecked(p.start == "QUEST_LIST")
        self._toggle_route(self.route_toggle.isChecked())
        self.available = _label(role="mint")
        self.available.setToolTip("到「驗證」查看完整缺件及待驗證項目。")
        form.addRow(self.available)
        for box in (self.entry, self.quest, self.launch, self.replay):
            box.currentIndexChanged.connect(self._sync_settings)
        self.friend.toggled.connect(self._sync_settings)
        self.results.valueChanged.connect(self._sync_settings)
        self.name.textChanged.connect(self._sync_settings)
        self.package.textChanged.connect(self._sync_settings)
        form.addRow(_button("建立模板", lambda: self.tabs.setCurrentIndex(1), True))

    def _toggle_route(self, expanded):
        self.route_toggle.setText(("−  " if expanded else "＋  ") + "清單與再戰路線")
        self.route_panel.setVisible(expanded)

    def _template_tab(self):
        form = self._tab("02  辨識")
        self.state = _combo({key: value[0] for key, value in STATES.items()})
        for name in sorted(self.profile.pages):
            if name not in STATES:
                self._extra_page(name)
        _choose(self.state, self.profile.start)
        form.addRow("取樣時機", self.state)
        self.hint = _label(role="sub")
        form.addRow(self.hint)
        self.tool = QComboBox()
        self.tool.addItem("①  框頁面特徵", "anchor")
        self.tool.addItem("②  框按鈕或提示", "target")
        self.tool.addItem("③  框允許點擊區", "allowed")
        self.tool.addItem("調整頁面搜尋區", "anchor_search")
        self.tool.addItem("調整按鈕搜尋區", "target_search")
        self.tool.addItem("＋ 新增固定核對特徵", "guard")
        form.addRow("框選工具", self.tool)
        self.friend_index = QComboBox()
        self.friend_label = QLabel("好友順位")
        self.remove_target = _button("移除目標", self._remove_target)
        self.remove_guard = _button("移除最後核對", self._remove_guard)
        form.addRow(self.friend_label, self.friend_index)
        form.addRow(_row(self.remove_target, self.remove_guard))
        self.details = _label(role="sub")
        form.addRow(self.details)
        self.tool.setToolTip("在左圖按住滑鼠拖曳。搜尋區預設向外加 8 px。修改模板會重設本頁驗證紀錄。")
        self.threshold = _number(0.01, 1.0, 0.9, "", 2)
        self.gap = _number(0.01, 1.0, 0.05, "", 2)
        self.threshold.setToolTip("最低相似度。修改門檻會重設本頁驗證紀錄。")
        self.gap.setToolTip("最佳與次佳位置需要的最小分差。修改門檻會重設本頁驗證紀錄。")
        form.addRow(_row(QLabel("相似門檻"), self.threshold, QLabel("最小分差"), self.gap))
        self.scores = _label()
        form.addRow(self.scores)
        form.addRow(
            _row(_button("新增阻擋頁", self._add_blocked), _button("移除此頁", self._remove_page))
        )
        form.addRow(_button("設定拖曳", lambda: self.tabs.setCurrentIndex(2), True))
        self.state.currentIndexChanged.connect(self._change_page)
        self.tool.currentIndexChanged.connect(self._change_tool)
        self.friend_index.currentIndexChanged.connect(self._change_tool)
        self.threshold.valueChanged.connect(self._change_threshold)
        self.gap.valueChanged.connect(self._change_threshold)

    def _gesture_tab(self):
        form = self._tab("03  拖曳")
        g = self.profile.strategy
        self.draw = _combo({"safe": "①  框拖曳安全區", "start": "②  點手指起點", "avoid": "③  加入禁區"})
        form.addRow("標記", self.draw)
        self.geometry_hint = _label(role="sub")
        form.addRow(self.geometry_hint)
        form.addRow(
            _row(_button("移除最近禁區", self._undo_area), _button("清空拖曳設定", self._clear_drag))
        )
        self.mode = _combo({"fixed": "固定角度", "range": "範圍取樣"})
        _choose(self.mode, g.mode if g else "fixed")
        self.angle = _number(-360, 360, g.angle if g else 0, "°", 2)
        self.high = _number(-360, 360, g.high if g else 90, "°", 2)
        self.seed = _number(-2147483647, 2147483647, g.seed if g else 0)
        self.length = _number(2, 16384, g.length if g else 120, " px")
        self.duration = _number(1, 3000, g.duration if g else 350, " ms")
        self.project = QCheckBox("顯示彈射預估")
        self.project.setChecked(g is not None and g.projection is not None)
        self.offset = _number(-360, 360, g.projection if self.project.isChecked() else 180, "°", 2)
        form.addRow("策略", self.mode)
        form.addRow("角度／下限", self.angle)
        form.addRow("範圍上限", self.high)
        form.addRow("亂數種子", self.seed)
        form.addRow("長度", self.length)
        form.addRow("時間", self.duration)
        form.addRow(self.project, self.offset)
        self.line_info = _label()
        form.addRow(self.line_info)
        self.angle.setToolTip("手指向右為 0°，向下為 90°。預覽取第 1 場第 1 回合。")
        self.project.setToolTip("彈射預估偏移角僅供預覽，請依實測調整。")
        form.addRow(_button("驗證樣本", lambda: self.tabs.setCurrentIndex(3), True))
        self.draw.currentIndexChanged.connect(self._refresh)
        self.mode.currentIndexChanged.connect(self._refresh)
        self.project.toggled.connect(self._refresh)
        for spin in (self.angle, self.high, self.seed, self.length, self.duration, self.offset):
            spin.valueChanged.connect(self._refresh)

    def _validate_tab(self):
        form = self._tab("04  驗證")
        self.validating = _label(role="section")
        form.addRow(_row(self.validating, _button("更換頁面", lambda: self.tabs.setCurrentIndex(1))))
        self.positive = _button("標為正例", lambda: self._sample(True), True)
        self.negative = _button("標為反例", lambda: self._sample(False))
        self.positive.setToolTip("不同時點、符合本頁特徵的截圖。模板來源和重複圖片不列入。")
        self.negative.setToolTip("相似但不應辨識為本頁的截圖。每頁建議正、反例各兩張。")
        form.addRow(_row(self.positive, self.negative))
        self.sample_info = _label(role="mint")
        self.summary = _label()
        form.addRow(self.sample_info)
        self.review_label = _heading("缺件與待驗證")
        form.addRow(self.review_label)
        form.addRow(self.summary)

    def _extra_page(self, name):
        self.state.addItem(_page_name(name), name)

    def _add_blocked(self):
        for i in range(1, 1000):
            name = f"BLOCKED_{i}"
            if self.state.findData(name) < 0:
                self._extra_page(name)
                _choose(self.state, name)
                return

    def _sync_settings(self):
        p = self.profile
        p.name = self.name.text().strip()
        p.package = self.package.text().strip()
        p.start = self.entry.currentData()
        # 無勾選、未確定的路線保留空白，讓缺件檢查指出尚缺的步驟。
        route = {k: v for k, v in self._initial_route.items() if k in {"TURN_READY", "IN_MOTION"}}
        for state, box in (
            ("QUEST_LIST", self.quest),
            ("START_READY", self.launch),
            ("REPLAY_READY", self.replay),
        ):
            value = box.currentData()
            if value == "custom":
                route[state] = self._initial_route[state]
            elif value:
                route[state] = ("TURN_READY", "IN_MOTION") if value == "both" else (value,)
        if self.friend.isChecked():
            route["FRIEND_LIST"] = ("START_READY",)
        count = self.results.value()
        if self.sender() is self.results:
            self._initial_route = {
                k: v
                for k, v in self._initial_route.items()
                if k != "VICTORY" and not k.startswith("RESULT_")
            }
        existing = {
            k: v for k, v in self._initial_route.items() if k == "VICTORY" or k.startswith("RESULT_")
        }
        if existing:
            route.update(existing)
        elif count >= 0:
            node = "VICTORY"
            for i in range(1, count + 1):
                next_page = f"RESULT_{i}"
                if self.state.findData(next_page) < 0:
                    self._extra_page(next_page)
                route[node] = (next_page,)
                node = next_page
            route[node] = ("REPLAY_READY",)
        p.route = route
        if self.sender() is self.entry:
            self.route_toggle.setChecked(p.start == "QUEST_LIST")
            _choose(self.state, p.start)
        self._refresh()

    def _change_page(self):
        state = self.state.currentData()
        if state.startswith("RESULT_"):
            hint = "框這一頁獨有的特徵，另框繼續按鈕。勿使用與其他結算頁相同的頁面模板。"
        elif state == "START_READY":
            hint = "框頁面與一般出擊按鈕，再用「新增固定核對特徵」分別框選關卡、固定隊伍與正常體力消耗。"
        else:
            hint = STATES["BLOCKED" if state.startswith("BLOCKED") else state][1]
        self.state.setToolTip(f"{state}\n{hint}")
        self.hint.setText(hint.split("。")[0])
        self.tool.setCurrentIndex(0)
        passive = state.startswith("BLOCKED") or state == "IN_MOTION"
        self.tool.model().item(1).setEnabled(not passive)
        self.tool.model().item(2).setEnabled(not passive and state != "TURN_READY")
        self.tool.model().item(4).setEnabled(not passive)
        self.tool.model().item(5).setEnabled(not passive)
        self.tool.setItemText(1, "②  框可出手提示" if state == "TURN_READY" else "②  框目標按鈕")
        for widget in (self.friend_label, self.friend_index):
            widget.setVisible(state == "FRIEND_LIST")
        self._friend_options(0)
        self._change_tool()

    def _friend_options(self, index):
        self.friend_index.blockSignals(True)
        self.friend_index.clear()
        page = self.profile.pages.get(self.state.currentData())
        count = len(page.targets) if page else 0
        for i in range(count):
            self.friend_index.addItem(f"第 {i + 1} 順位")
        self.friend_index.addItem("＋ 新增目標")
        self.friend_index.setCurrentIndex(min(index, count))
        self.friend_index.blockSignals(False)

    def _template(self):
        page = self.profile.pages.get(self.state.currentData())
        if not page:
            return None
        key = self.tool.currentData()
        if key.startswith("anchor"):
            return page.anchor
        idx = self.friend_index.currentIndex()
        return page.targets[idx] if key.startswith("target") and 0 <= idx < len(page.targets) else None

    def _change_tool(self):
        template = self._template()
        for widget, value in (
            (self.threshold, template.threshold if template else 0.90),
            (self.gap, template.gap if template else 0.05),
        ):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)
            widget.setEnabled(self.tool.currentData() != "allowed")
        self._refresh()

    def _change_threshold(self):
        template = self._template()
        if template:
            self._replace_template(
                replace(template, threshold=self.threshold.value(), gap=self.gap.value())
            )

    def _replace_template(self, template, advance=False):
        state = self.state.currentData()
        page = self.profile.pages.get(state)
        key = self.tool.currentData()
        idx = self.friend_index.currentIndex()
        guards = list(page.guards) if page else []
        if key == "guard":
            updated = Page(page.anchor, list(page.targets), page.allowed, guards=[*guards, template])
        elif key.startswith("anchor"):
            updated = Page(
                template,
                list(page.targets) if page else [],
                page.allowed if page else None,
                guards=guards,
            )
        else:
            if not page:
                raise ValueError("請先框選頁面特徵。")
            targets = list(page.targets)
            targets[idx : idx + 1] = [template]
            updated = Page(page.anchor, targets, page.allowed, guards=guards)
        updated.check(state, self.profile.size, False)
        self.profile.pages[state] = updated
        self._friend_options(idx)
        if advance and key == "anchor" and self.tool.model().item(1).isEnabled():
            self.tool.setCurrentIndex(1)
        elif advance and key == "target" and self.tool.model().item(2).isEnabled():
            self.tool.setCurrentIndex(2)
        self._refresh()

    def _remove_target(self):
        state = self.state.currentData()
        page = self.profile.pages.get(state)
        i = self.friend_index.currentIndex()
        if page and 0 <= i < len(page.targets):
            targets = page.targets[:i] + page.targets[i + 1 :]
            self.profile.pages[state] = Page(
                page.anchor, targets, page.allowed if targets else None, guards=list(page.guards)
            )
            self._friend_options(0)
            self._change_tool()

    def _remove_guard(self):
        state = self.state.currentData()
        page = self.profile.pages.get(state)
        if page and page.guards:
            self.profile.pages[state] = Page(
                page.anchor, list(page.targets), page.allowed, guards=page.guards[:-1]
            )
            self._refresh()

    def _remove_page(self):
        state = self.state.currentData()
        if (
            state in self.profile.pages
            and QMessageBox.question(self, "移除模板", f"確定移除 {state} 的所有模板與樣本驗證紀錄？")
            == QMessageBox.StandardButton.Yes
        ):
            del self.profile.pages[state]
            self._change_page()

    def _cursor(self, pos):
        self.coord.setText(f"{pos[0]}, {pos[1]}" if pos else "")

    def _mark(self, box):
        if self.image is None or self._busy:
            return
        if self.tabs.currentIndex() == 2:
            key = self.draw.currentData()
            if key == "safe":
                self._safe = box
                self.draw.setCurrentIndex(1)
            elif key == "start":
                self._start = box
            else:
                self._forbidden.append(box)
            self._refresh()
            return
        if self.tabs.currentIndex() != 1:
            return
        state = self.state.currentData()
        page = self.profile.pages.get(state)
        tool = self.tool.currentData()
        try:
            if tool != "anchor" and not page:
                raise ValueError("請先框選頁面特徵。")
            if tool == "allowed":
                updated = Page(page.anchor, list(page.targets), box, guards=list(page.guards))
                updated.check(state, self.profile.size, False)
                self.profile.pages[state] = updated
                self.notice.setText("已更新點擊區。")
                self._refresh()
            elif tool.endswith("_search"):
                template = self._template()
                if not template:
                    raise ValueError("請先框選對應的模板。")
                self._replace_template(replace(template, search=box))
                self.notice.setText("已更新搜尋區域。")
            else:
                image = self.image
                threshold, gap = self.threshold.value(), self.gap.value()
                search = box if tool == "guard" else None
                self._run(
                    lambda: make_template(image, box, search=search, threshold=threshold, gap=gap),
                    self._template_ready,
                )
        except ValueError as exc:
            self.notice.setText(str(exc))

    def _template_ready(self, template):
        self._replace_template(template, advance=True)
        self.notice.setText("已建立模板。")

    def _undo_area(self):
        if self._forbidden:
            self._forbidden.pop()
            self._refresh()

    def _clear_drag(self):
        self._safe = self._start = None
        self._forbidden.clear()
        self.draw.setCurrentIndex(0)
        self._refresh()

    def _gesture(self):
        ranged = self.mode.currentData() == "range"
        for control in (self.high, self.seed):
            # 固定角度不需要範圍或種子，切換時仍保留原始設定值。
            form = control.parentWidget().layout()
            if form.isRowVisible(control) != ranged:
                form.setRowVisible(control, ranged)
        self.offset.setEnabled(self.project.isChecked())
        self.geometry_hint.setVisible(bool(self._safe or self._start or self._forbidden))
        self.geometry_hint.setText(f"安全區  {self._safe or '—'}　禁區 {len(self._forbidden)} 個")
        self.geometry_hint.setToolTip(f"手指起點  {self._start or '未指定'}")
        self.profile.strategy = None
        if self._start is None or self._safe is None:
            self.line_info.clear()
            return None
        # 校準時直接呼叫周回所使用的規劃器。範圍模式的預覽也使用相同種子。
        self.profile.strategy = Strategy(
            self._start,
            self._safe,
            self.length.value(),
            self.duration.value(),
            self.angle.value(),
            self.mode.currentData(),
            self.high.value(),
            self.seed.value(),
            tuple(self._forbidden),
            self.offset.value() if self.project.isChecked() else None,
        )
        try:
            gesture = plan(self.profile.strategy, 1, 1)
        except ValueError as exc:
            self.line_info.setText(f"拖曳無效  ·  {exc}")
            return None
        self.line_info.setText(f"手指拖曳  {gesture.start} → {gesture.end}  ·  {gesture.angle:.2f}°")
        return gesture

    def _refresh(self):
        self._revision += 1
        tab = self.tabs.currentIndex()
        self.folio.setText(f"{tab + 1:02d}  /  {self.tabs.count():02d}")
        state = self.state.currentData()
        page = self.profile.pages.get(state)
        # 空白圖版只有畫布中的一行引導；有樣本後才顯示圖說、座標與試辨識。
        has_image = self.image is not None
        for widget in (self.figure, self.source, self.history, self.coord, self.legend):
            widget.setVisible(has_image)
        for widget in (self.feedback_title, self.feedback_rule, self.feedback):
            widget.setVisible(has_image and bool(self.profile.pages))
        self.legend.setText(
            "紫框 安全區　紅框 禁區" if tab == 2 else "藍框 搜尋區　綠框 命中　橘框 次佳"
        )
        self.legend.setVisible(has_image and (bool(page) or tab == 2))
        self.available.setVisible(bool(self.profile.size[0]))
        self.hint.setVisible(has_image)
        self.details.setVisible(bool(page))
        self.positive.setEnabled(has_image and bool(page))
        self.negative.setEnabled(has_image and bool(page))
        self.sample_info.setVisible(bool(page))
        self.review_label.setVisible(bool(self.profile.size[0]))
        self.summary.setVisible(bool(self.profile.size[0]))
        self.save_button.setEnabled(bool(self.profile.size[0]))
        canvas = self.canvas
        canvas.select_tool(
            {1: "rect", 2: "point" if self.draw.currentData() == "start" else "rect"}.get(tab, "")
        )
        canvas.focus_state = "TURN_READY" if tab == 2 else state
        canvas.recognition = None
        canvas.marks = []
        canvas.pin = canvas.gesture = canvas.projection = None
        gesture = self._gesture()
        if tab == 2 or tab == 3 and state == "TURN_READY":
            if self._safe:
                canvas.marks.append((self._safe, "#ddb9ff"))
            canvas.marks.extend((box, "#ff637f") for box in self._forbidden)
            canvas.pin = self._start
            canvas.gesture = gesture
            canvas.projection = self.offset.value() if self.project.isChecked() else None
        elif page and page.allowed:
            canvas.marks.append((page.allowed, "#ddb9ff"))
        self.remove_target.setVisible(bool(page and page.targets))
        self.remove_target.setEnabled(
            bool(page and self.friend_index.currentIndex() < len(page.targets))
        )
        self.remove_guard.setVisible(bool(page and page.guards))
        self.validating.setText(self.state.currentText())
        if page:
            template = self._template()
            lines = [f"頁面特徵  {page.anchor.box}"]
            if template:
                if template is not page.anchor:
                    lines.append(f"目標  {template.box}")
                lines.append(f"搜尋區  {template.search}")
            if page.allowed:
                lines.append(f"可點擊區  {page.allowed}")
            if page.guards:
                lines.append(f"固定核對 {len(page.guards)} 個")
            self.details.setText("\n".join(lines))
            self.sample_info.setText(
                f"正例 {len(page.positive)}　反例 {len(page.negative)}　失敗 {len(page.failures)}"
            )
        else:
            self.details.clear()
            self.sample_info.clear()
        self.scores.setText("")
        self.feedback.setText("辨識中…" if has_image and self.profile.pages else "")
        canvas.update()
        self._debounce.start()

    def _preview(self):
        if self._busy or self._closed:
            return
        image = self.image
        version = self._revision
        # 每次替換整個 Page，不在原物件改模板。背景只讀快照，避免資料競爭。
        p = replace(self.profile, pages=dict(self.profile.pages))
        if self._preview_job is not None:
            self._preview_job.cancel()

        def inspect():
            one, many = p.missing(1), p.missing(2)
            result = None
            if image is not None and p.pages:
                # 尚未命名的草稿仍可辨識。拖曳與頁面匹配彼此獨立。
                draft = replace(p, name=p.name or "校準草稿", strategy=None)
                result = recognize(image, draft)
            return one, many, result

        self._preview_job = self._run(inspect, self._preview_ready, version)

    def _preview_ready(self, values):
        one, many, result = values
        p = self.profile
        self.available.setText(self._availability(one, many))
        # 詳細設定於儲存前集中顯示，驗證頁只列出尚須處理的項目。
        missing = list(dict.fromkeys([*one, *many, *p.pending()]))
        original = "\n".join(missing) if missing else "驗證完成"
        self.summary.setToolTip(original)
        self.summary.setText(re.sub(r"[A-Z][A-Z_0-9]+", lambda m: _page_name(m.group()), original))
        if result is None:
            self.feedback.clear()
            return
        self.canvas.recognition = result
        self.canvas.update()
        matches = []
        for hit in result.hits:
            if hit.state == self.canvas.focus_state:
                second = f"{hit.second_score:.3f}" if hit.second_score is not None else "—"
                best = f"{hit.score:.3f}" if hit.score is not None else "—"
                matches.append(f"{hit.role}　最佳 {best}　次佳 {second}")
        self.scores.setText("\n".join(matches))
        action = f"　預計點擊 {result.target}" if result.target else ""
        self.feedback.setToolTip(result.state)
        self.feedback.setText(f"{_page_name(result.state)}{action}\n{result.reason}")

    @staticmethod
    def _availability(one, many):
        single = f"缺 {len(one)} 項" if one else "可單步及單場"
        multi = f"缺 {len(many)} 項" if many else "可限場周回"
        return f"單場  {single}　／　多場  {multi}"

    @staticmethod
    def _summary(p, one, many):
        width, height = p.size
        orientation = "直向" if height > width else "橫向" if width > height else "正方形"
        strategy = "未設定"
        g = p.strategy
        if g:
            strategy = (
                f"固定 {g.angle}°" if g.mode == "fixed" else f"{g.angle}°～{g.high}°，種子 {g.seed}"
            )
            strategy += f"　{g.length} px / {g.duration} ms"
        routes = [f"{key} → {'、'.join(value)}" for key, value in p.route.items()]
        extra = sorted(set(many) - set(one))
        lines = [
            f"{p.name or '尚未命名'}　{width} × {height}　{orientation}",
            f"套件  {p.package or '未綁定'}",
            f"策略  {strategy}",
            f"從 {p.start} 開始",
            *routes,
            (
                f"\n共 {len(p.pages)} 頁，驗證正例 {sum(len(v.positive) for v in p.pages.values())} 張，"
                f"反例 {sum(len(v.negative) for v in p.pages.values())} 張"
            ),
            "單場可用" if not one else "單場缺件",
            *one,
            "多場可用" if not many else "多場另需" if extra else "多場同樣缺上列項目",
            *extra,
            *p.pending(),
        ]
        return "\n".join(lines)

    def _sample(self, positive):
        image = self.image
        state = self.state.currentData()
        if image is None or state not in self.profile.pages:
            self.notice.setText("請先框選模板，再選取另一張相同尺寸的截圖。")
            return
        p = replace(
            self.profile,
            name=self.profile.name or "校準草稿",
            strategy=None,
            pages=dict(self.profile.pages),
        )

        def check():
            # 樣本結果記錄在獨立副本，僅由主執行緒更新目前草稿。
            p.pages[state] = deepcopy(p.pages[state])
            return validate_sample(image, p, state, positive)

        def show(outcome):
            passed, detail = outcome
            self.profile.pages[state] = p.pages[state]
            self.notice.setText("驗證通過。" if passed else detail)
            self._refresh()

        self._run(check, show)

    def _run(self, task, callback, version=None):
        """檔案、建模和 OpenCV 在工作執行緒執行。預覽過期時直接忽略結果。"""
        if self._closed or self._busy:
            return None
        if version is None:
            self._busy = True
            self._end_burst()
            self.setEnabled(False)
            self.notice.setText("處理中…")
        future = self._pool.submit(task)

        def deliver(done):
            if not self._closed and not done.cancelled():
                try:
                    self._finished.emit(done, callback, version)
                except RuntimeError:
                    # 對話框已銷毀，工作執行緒無需等待 UI。
                    return

        future.add_done_callback(deliver)
        return future

    def _receive(self, future, callback, version):
        if self._closed or version is not None and version != self._revision:
            return
        if version is None:
            self._busy = False
            self.setEnabled(True)
            self._debounce.start()
        try:
            callback(future.result())
        except (OSError, RuntimeError, ValueError, cv2.error) as exc:
            message = self.notice if version is None or self.feedback.isHidden() else self.feedback
            message.setText(f"處理失敗  ·  {exc}")

    def _shutdown(self, *_):
        self._closed = True
        self._end_burst()
        self._debounce.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._frames.clear()
        self.image = None
        self.canvas.show_frame(None)

    def set_connected(self, connected: bool):
        """由外層在綁定裝置後啟用讀取。舊截圖的編輯不需要 ADB。"""
        if not connected:
            self._end_burst()
        for button, tip in (
            (self.capture, "擷取雷電當前畫面"),
            (self.burst, "連續擷取約 5 秒，樣本只保留在記憶體。"),
        ):
            button.setEnabled(connected)
            button.setToolTip(tip if connected else "請先從主畫面連接雷電。")

    def _toggle_burst(self):
        if self._burst_end:
            self._end_burst()
            return
        self._burst_end = monotonic() + 5
        self._stop_timer.start()
        self.burst.setText("結束暫存")
        self.notice.setText("連續擷取中…")
        self._capture_next()

    def _capture_next(self):
        # 每次只發出一個讀取請求，收到 add_frame 後才排下一張。
        if not self._closed and self._burst_end > monotonic():
            self.captureRequested.emit()
        else:
            self._end_burst()

    def _end_burst(self):
        self._burst_timer.stop()
        self._stop_timer.stop()
        if self._burst_end:
            self.notice.setText("暫存已結束。")
        self._burst_end = 0
        self.burst.setText("暫存 5 秒")

    def _append(self, image, source):
        if is_demo(image):
            raise ValueError("示範圖片僅可離線播放，請選擇實際截圖。")
        size = image.shape[1], image.shape[0]
        if self.profile.size == (0, 0):
            self.profile.size = size
        if size != self.profile.size:
            raise ValueError(f"尺寸不符，需要 {self.profile.size}，此圖為 {size}。請另建設定。")
        self.history.blockSignals(True)
        self._count += 1
        self._frames.append(image)
        self.history.addItem(f"{self._count:02d}  /  {source}", self._count)
        # 高解析度的截圖可能很大。同時限制張數與總位元組，以先到者為準。
        while len(self._frames) > 30 or (
            len(self._frames) > 1 and sum(frame.nbytes for frame in self._frames) > 96 * 1024**2
        ):
            self._frames.pop(0)
            self.history.removeItem(0)
        self.history.setCurrentIndex(len(self._frames) - 1)
        self.history.blockSignals(False)

    def _show_index(self, index):
        if not 0 <= index < len(self._frames):
            return
        self.image = self._frames[index]
        width, height = self.profile.size
        self.source.setText(f"副本  {width} × {height} px")
        self.export.setEnabled(True)
        self.canvas.show_frame(self.image)
        self._refresh()

    def add_frame(self, image: np.ndarray, package: str):
        if self._closed or self._busy:
            return
        try:
            if not package or self.profile.package and package != self.profile.package:
                raise ValueError("擷取的前景與設定不一致。請回主畫面核對裝置和套件。")
            self._append(image, "雷電截圖")
            if not self.profile.package:
                self.package.setText(package)
            self._show_index(len(self._frames) - 1)
            if self._burst_end:
                self._burst_timer.start(200)
            else:
                self.notice.clear()
        except ValueError as exc:
            self._end_burst()
            self.notice.setText(str(exc))

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "匯入原始截圖", "", "PNG 圖片 (*.png)")
        if not path:
            return
        filename = Path(path)

        def read():
            if filename.stat().st_size > 96 * 1024**2:
                raise ValueError("PNG 檔案超過 96 MiB。")
            return decode_png(filename.read_bytes())

        def loaded(image):
            self._append(image, f"匯入 · {filename.name}")
            self._show_index(len(self._frames) - 1)
            self.notice.clear()

        self._run(read, loaded)

    def _export(self):
        image = self.image
        if image is None:
            self.notice.setText("請先選擇要另存的原圖。")
            return
        path, _ = QFileDialog.getSaveFileName(self, "另存原始截圖", "sample.png", "PNG 圖片 (*.png)")
        if not path:
            return

        def save():
            ok, data = cv2.imencode(".png", image)
            if not ok:
                raise ValueError("原圖編碼失敗。")
            Path(path).write_bytes(data.tobytes())

        self._run(save, lambda _: self.notice.setText(f"已另存原圖  ·  {path}"))

    def _save_as(self):
        if self.profile.size == (0, 0) or not self.profile.name:
            self.notice.setText("請先輸入關卡名稱並選擇一張原始截圖。")
            return
        if self.profile.strategy is None and (self._safe or self._start or self._forbidden):
            self.notice.setText("請補齊安全區與起點，或清空拖曳設定再儲存草稿。")
            return
        self._end_burst()
        p = self.profile

        def inspect():
            p.check()
            if any(page.failures for page in p.pages.values()):
                raise ValueError("有樣本驗證失敗，請重設對應模板後再儲存。")
            return p.missing(1), p.missing(2)

        def choose_path(values):
            one, many = values
            # 可能有多個結算或阻擋頁。摘要獨立捲動，讓取消與儲存保持在可視範圍。
            box = QDialog(self)
            box.setWindowTitle("儲存關卡設定")
            box.resize(min(560, self.width()), min(590, self.height()))
            content = QVBoxLayout(box)
            content.addWidget(_label("儲存尚未完成的草稿？" if one else "確認本次校準設定"))
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            body = _label(self._summary(p, one, many))
            body.setAlignment(Qt.AlignmentFlag.AlignTop)
            body.setMargin(12)
            scroll.setWidget(body)
            content.addWidget(scroll, 1)
            content.addLayout(
                _row(_button("繼續編輯", box.reject), _button("選擇儲存位置", box.accept, True))
            )
            if box.exec() != QDialog.DialogCode.Accepted:
                self.notice.setText("已取消儲存。")
                return
            folder = Path("profiles/local")
            folder.mkdir(parents=True, exist_ok=True)
            filename = "".join(c if c.isalnum() else "_" for c in p.name)[:48]
            path, _ = QFileDialog.getSaveFileName(
                self, "儲存關卡設定", str(folder / f"{filename}.json"), "關卡設定 (*.json)"
            )
            if path:
                self._save(Path(path))
            else:
                self.notice.setText("已取消儲存。")

        self._run(inspect, choose_path)

    def _save(self, path: Path):
        def done(_):
            self.saved_path = path
            self.saved.emit(self.profile)
            self.accept()

        self._run(lambda: save_profile(self.profile, path), done)
