"""繁體中文工作台。所有連線、擷取及辨識工作都在背景進行。"""

from __future__ import annotations

import sys
import time
from threading import Thread

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .canvas import Canvas
from .connection import Connection
from .controller import Timing, label
from .cover import Cover
from .editor import Editor
from .live import Fleet, Session
from .profiles import load_profile
from .replay import Replay, png_sequence
from .style import icon, theme
from .widgets import (
    Async,
    Disclosure,
    Entry,
    History,
    Mailbox,
    Playback,
    Preferences,
    button,
    number,
    row,
    text,
)

MODES = {
    "demo": "離線示範",
    "replay": "檔案回放",
    "observe": "只觀察",
    "step": "單步操作",
    "run": "限場周回",
}


def rule(name="rule"):
    line = QFrame()
    line.setObjectName(name)
    return line


class Dashboard(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.jobs = Async(self)
        self.timing, self.keep = Timing(), 0
        self.device = self.frame = self.profile = self.editor = None
        self.session = self.player = self.playback = self.thread = None
        self.mode = self.action_id = self.last_event = None
        self.paused = self.stopping = self.busy = False
        self.trace = None
        self._build()
        self.sync()

    def _home(self):
        """離線首頁只提供四個入口；說明留給工具提示，錯誤才顯示在目錄下。"""
        self.home = QWidget()
        layout = QHBoxLayout(self.home)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(0)
        index = QVBoxLayout()
        index.setContentsMargins(0, 0, 32, 0)
        index.setSpacing(0)
        layout.addLayout(index, 4)
        layout.addWidget(Cover(), 6)
        index.addStretch(2)
        self.home_items = []
        entries = [
            ("播放兩場範例", self.start_demo, "離線示範，不會送出觸控。"),
            ("連接雷電", self.connect_device, "選擇裝置並核對即時截圖。"),
            ("建立關卡設定", self.edit, "匯入 PNG、框選模板與拖曳範圍。"),
            ("載入設定", self.load_file, "開啟已儲存的關卡設定。"),
        ]
        for position, (title, callback, tip) in enumerate(entries, 1):
            entry = Entry(position, title, callback)
            entry.setToolTip(tip)
            entry.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            index.addWidget(entry, 1)
            self.home_items.append(entry)
        self.home_error = text("", "warning", True)
        index.addWidget(self.home_error)
        self.home_error.hide()
        index.addStretch(2)

    def _build(self):
        # 工作中只保留狀態、決策和當下可用的控制項。
        compact = self.screen().availableGeometry().height() < 730
        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 0, 36, 10 if compact else 18)
        outer.setSpacing(6 if compact else 10)
        outer.addWidget(rule("blackRule"))
        self._home()
        outer.addWidget(self.home, 1)
        self.workspace = QWidget()
        outer.addWidget(self.workspace, 1)
        layout = QVBoxLayout(self.workspace)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6 if compact else 10)
        self.badge = text("", "chip")
        self.serial = text("", "section")
        self.quest = text("", "section")
        self.quest.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.counter = text("", "section")
        strip = row(text("●", "mint"), self.badge, self.serial, self.quest, self.counter)
        strip.setStretch(3, 1)
        layout.addLayout(strip)
        layout.addWidget(rule())
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        body.setSpacing(24)
        view = QVBoxLayout()
        view.setSpacing(8)
        body.addLayout(view, 11)
        self.source = text("預覽", "section")
        self.size = text("", "sub")
        view.addLayout(row(self.source, None, self.size))
        self.canvas = Canvas()
        self.canvas.setToolTip("綠框為命中位置，橘框為次佳候選，箭頭表示手指方向。")
        self.plate = QStackedWidget()
        self.plate.addWidget(Cover())
        self.plate.addWidget(self.canvas)
        view.addWidget(self.plate, 1)
        body.addWidget(rule("vertical"))
        right = QVBoxLayout()
        right.setSpacing(7 if compact else 11)
        body.addLayout(right, 10)
        self.state = text("", "status", True)
        self.timer = text("", "sub")
        self.evidence = text("", "copy", True)
        self.intent = text("", "mint", True)
        self.reason = text("", "", True)
        self.successor = text("", "sub", True)
        right.addLayout(row(text("狀態", "section"), None, self.timer))
        right.addWidget(self.state)
        right.addWidget(self.intent)
        right.addWidget(self.reason)
        self.detail_rule = rule()
        right.addWidget(self.detail_rule)
        self.details = Disclosure("辨識細節", self.sync)
        self.scores = self.details.summary
        right.addWidget(self.details)
        right.addWidget(self.evidence)
        right.addWidget(self.successor)
        self.actions = QWidget()
        actions = QVBoxLayout(self.actions)
        actions.setContentsMargins(0, 6, 0, 6)
        self.demo = button("再播一次", self.start_demo, "primary")
        self.link = button("連接雷電", self.connect_device, "outline")
        self.calibrate = button("建立關卡設定", self.edit)
        self.load = button("載入設定", self.load_file)
        self.more = button("更多", lambda: None)
        menu = QMenu(self.more)
        self.replay_action = menu.addAction("回放 PNG", self.offline)
        menu.addAction("辨識與紀錄設定", self.preferences)
        menu.addAction("新增空白設定", lambda: self.edit(blank=True))
        self.unlink_action = menu.addAction("解除連接", self.disconnect)
        self.more.setMenu(menu)
        for item in (self.demo, self.link):
            item.setMinimumHeight(31)
        self.return_home = button("返回首頁", self.disconnect, "outline")
        actions.addLayout(row(self.demo, self.return_home, self.link))
        actions.addLayout(row(self.calibrate, self.load, self.more))
        right.addWidget(self.actions)
        self.event_rule = rule()
        right.addWidget(self.event_rule)
        self.log_button = Disclosure("事件", self.sync)
        right.addWidget(self.log_button)
        self.events = QPlainTextEdit()
        self.events.setObjectName("events")
        self.events.setReadOnly(True)
        self.events.setMinimumHeight(48)
        self.events.setMaximumBlockCount(200)
        right.addWidget(self.events, 1)
        right.addStretch(1)
        self.control_rule = rule("blackRule")
        layout.addWidget(self.control_rule)
        self.capture = button("擷取", self.capture_once)
        self.limit = number(1, 999, 1, " 場")
        self.replay_button = button("回放 PNG", self.offline, "primary")
        self.observe = button("只觀察", lambda: self.start_live("observe"))
        self.step = button("單步操作", self.single)
        self.start = button("開始周回", lambda: self.start_live("run"), "primary")
        self.pause = button("暫停", self.toggle_pause)
        self.stop = button("停止此工作", self.cancel, "danger")
        self.speed = QComboBox()
        for value in (0.5, 1, 2, 4):
            self.speed.addItem(f"{value}×", value)
        self.speed.setCurrentIndex(1)
        self.speed.currentIndexChanged.connect(self.speed_changed)
        self.limit.valueChanged.connect(self.sync)
        layout.addLayout(
            row(
                self.capture,
                self.limit,
                self.replay_button,
                self.observe,
                self.step,
                self.start,
                None,
                self.speed,
                self.pause,
                self.stop,
            )
        )

    def show_plate(self, cover=False):
        self.plate.setCurrentIndex(0 if cover else 1)

    def event_line(self, message):
        # 收合時只保留筆數，不重複顯示目前動作。
        self.events.appendPlainText(f"{time.strftime('%H:%M:%S')}    {message}")
        self.log_button.summary.setText(f"{self.events.blockCount()} 筆")
        self.events.verticalScrollBar().setValue(self.events.verticalScrollBar().maximum())

    def error(self, message):
        self.busy = False
        self.reason.setText(message)
        self.home_error.setText(message)
        self.home_error.show()
        self.event_line(message)
        self.sync()

    def sync(self):
        active = self.thread is not None
        idle = not (active or self.busy)
        connected = self.device is not None
        p = self.profile
        home = not (active or connected or p or self.mode)
        self.home.setVisible(home)
        if self.window.tabs.currentWidget() is self:
            self.window.mode_tag.setVisible(home)
        self.workspace.setVisible(not home)
        for entry in self.home_items:
            entry.setEnabled(idle)
        self.actions.setVisible(not active)
        demo_end = self.mode == "demo" and not connected and not p
        if active or not demo_end:
            self.counter.show()
        self.demo.setVisible(demo_end)
        self.return_home.setVisible(demo_end)
        for field in (self.link, self.calibrate, self.load, self.more):
            field.setVisible(not demo_end)
        self.unlink_action.setText("解除連接" if connected else "返回首頁")
        # 離線載入設定時，回放放在場數旁；接上裝置後，改從「更多」開啟。
        self.replay_action.setVisible(connected and p is not None)
        self.replay_button.setVisible(not connected and p is not None and not active)
        self.replay_button.setEnabled(idle)
        expanded = self.details.isChecked()
        self.detail_rule.setVisible(active)
        self.details.setVisible(active)
        self.evidence.setVisible(bool(self.evidence.text()) and (not active or expanded))
        self.successor.setVisible(active and expanded and bool(self.successor.text()))
        for field in (self.scores, self.intent, self.reason):
            field.setVisible(bool(field.text()))
        for field in (self.event_rule, self.log_button):
            field.setVisible(not home and self.mode is not None)
        self.events.setVisible(self.mode is not None and self.log_button.isChecked())
        self.control_rule.setVisible(connected or active or bool(p))
        self.capture.setVisible(connected and not active)
        self.limit.setVisible(bool(p) and not active)
        self.observe.setVisible(bool(p) and connected and not active)
        self.start.setVisible(bool(p) and connected and not active)
        self.step.setVisible(
            bool(self.playback or (active and self.mode == "step") or (p and connected and not active))
        )
        self.pause.setVisible(active)
        self.stop.setVisible(active and self.window.tabs.count() > 1)
        for item in (self.demo, self.link, self.calibrate, self.load, self.more, self.limit):
            item.setEnabled(idle)
        self.link.setText("切換裝置" if connected else "連接雷電")
        self.calibrate.setText("編輯關卡設定" if p else "建立關卡設定")
        self.capture.setEnabled(connected and idle)
        self.observe.setEnabled(connected and idle and p is not None and bool(p.package))
        # 草稿允許只讀比對；實機單步與連續動作須通過本次路線缺件檢查。
        issues = p.missing(self.limit.value()) if p and idle else []
        usable = connected and idle and bool(p) and not issues
        self.start.setEnabled(usable)
        self.start.setToolTip("、".join(issues))
        self.step.setToolTip(self.start.toolTip())
        self.pause.setEnabled(active and not self.stopping)
        self.pause.setText("繼續" if self.paused else "暫停")
        self.speed.setVisible(self.playback is not None)
        self.step.setText(
            "下一格" if self.playback else "執行這一步" if self.mode == "step" and active else "單步操作"
        )
        self.step.setEnabled(
            bool(
                usable
                or (
                    active
                    and not self.stopping
                    and (self.playback or (self.mode == "step" and self.action_id and not self.paused))
                )
            )
        )
        if not active:
            self.badge.setText("唯讀待命" if connected else "離線")
            self.serial.setText(self.device.serial if connected else "")
            self.quest.setText(p.name if p else "")
            self.quest.setToolTip(self.quest.text())
            if not self.mode:
                self.counter.setText(f"0 / {self.limit.value()} 場" if p else "")
            if issues:
                self.start.setToolTip("\n".join(issues))
                self.step.setToolTip(self.start.toolTip())

    def preferences(self):
        dialog = Preferences(self, self.timing, self.keep)
        if dialog.exec():
            self.timing, self.keep = dialog.values()

    def connect_device(self):
        self.jobs.version += 1
        dialog = Connection(self)
        if dialog.exec():
            self.mode = self.frame = None
            self.device = dialog.device
            self.show_capture(dialog.frame)
            self.event_line("已連接，僅允許唯讀擷取")
            self.sync()
        dialog.deleteLater()

    def disconnect(self):
        self.jobs.version += 1
        self.device = self.frame = self.profile = self.mode = None
        self.canvas.show_frame(None)
        self.show_plate(True)
        self.source.setText("預覽")
        self.size.clear()
        self.state.clear()
        self.intent.clear()
        self.evidence.clear()
        self.home_error.hide()
        self.clear_details()
        self.sync()

    def clear_details(self):
        for item in (self.timer, self.reason, self.scores, self.successor):
            item.clear()

    def show_capture(self, frame):
        self.show_plate()
        self.frame, self.mode = frame, None
        self.canvas.projection = None
        self.canvas.show_frame(frame.image)
        self.source.setText("截圖")
        self.size.setText(f"{frame.size[0]} × {frame.size[1]} px")
        self.clear_details()
        self.state.setText("已連接")
        self.evidence.setText(f"前景套件　{frame.package}")
        self.intent.clear()
        self.reason.clear()
        self.event_line("完成唯讀擷取")
        if self.editor:
            self.editor.add_frame(frame.image, frame.package)

    def capture_once(self):
        if not self.device or self.busy or self.thread:
            return
        self.busy = True
        self.sync()
        device = self.device

        def capture():
            device.check_connection()
            return device.capture()

        def ready(frame):
            self.busy = False
            self.show_capture(frame)
            self.sync()

        def failed(message):
            self.frame = None
            self.error(message)
            if self.editor:
                QMessageBox.warning(self.editor, "無法擷取", message)

        self.jobs.submit(capture, ready, failed)

    def edit(self, checked=False, *, blank=False):
        self.jobs.version += 1
        images, package = ([self.frame.image], self.frame.package) if self.frame else ([], "")
        dialog = Editor(self, None if blank else self.profile, images, package)
        self.editor = dialog
        dialog.set_connected(bool(self.device))
        dialog.captureRequested.connect(self.capture_once)
        dialog.saved.connect(self.loaded)
        dialog.exec()
        self.jobs.version += 1
        self.busy = False
        self.editor = None
        dialog.deleteLater()
        self.sync()

    def load_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "載入關卡設定", "profiles/local", "關卡設定 (*.json)"
        )
        if path:
            self.busy = True
            self.sync()
            self.jobs.submit(lambda: load_profile(path), self.loaded, self.error)

    def loaded(self, profile):
        self.busy = False
        if profile.demo:
            return self.error("示範設定僅供離線示範，請使用「播放兩場範例」。")
        self.profile, self.mode = profile, None
        # 切換設定後移除上一場疊圖。僅能保留目前裝置實際擷取的畫面。
        self.canvas.show_frame(self.frame.image if self.frame else None)
        self.show_plate(cover=self.frame is None)
        self.source.setText("最後擷取" if self.frame else "預覽")
        self.size.setText(f"{self.frame.size[0]} × {self.frame.size[1]} px" if self.frame else "")
        self.size.setToolTip("")
        self.clear_details()
        self.state.setText("已載入設定")
        self.evidence.setText(
            f"{profile.package or '未綁定前景'}　{profile.size[0]} × {profile.size[1]} px"
        )
        self.intent.setText(f"{len(profile.pending())} 頁待驗證" if profile.pending() else "")
        self.reason.clear()
        self.event_line(f"已載入 {profile.name}，{len(profile.pending())} 頁待驗證")
        self.sync()

    def start_demo(self):
        self.start_replay("demo", 2, lambda: Replay.demo(2))

    def offline(self):
        if not self.profile:
            self.error("請先載入與這組 PNG 相符的關卡設定。")
            return
        folder = QFileDialog.getExistingDirectory(self, "選擇依名稱排序的 PNG 資料夾")
        if folder:
            p, limit, timing = self.profile, self.limit.value(), self.timing
            self.start_replay(
                "replay", limit, lambda: Replay(p, limit, png_sequence(folder), timing=timing)
            )

    def start_replay(self, mode, limit, factory):
        if self.thread:
            return
        controls = self.playback = Playback()
        self.speed_changed()

        def run(publish):
            player = factory()
            for item in player.play(controls.wait):
                publish(item)
            return player.controller.decision()

        self.begin(mode, limit, run)

    def speed_changed(self):
        if self.playback:
            self.playback.speed = self.speed.currentData()

    def summary(self, mode, limit):
        p = self.profile
        s = p.strategy
        angle = "未設定" if not s else f"{s.angle:g}°"
        if s and s.mode == "range":
            angle += f" ～ {s.high:g}°　種子 {s.seed}"
        return (
            f"模式　{MODES[mode]}\n裝置　{self.device.serial}\n前景　{p.package}\n"
            f"關卡　{p.name}　{p.size[0]} × {p.size[1]} px\n起點　{label(p.start)}\n"
            f"手指角度　{angle}\n場數上限　{limit} 場　最長 {self.timing.total / 60:g} 分鐘\n"
            f"樣本待驗證　{len(p.pending())} 頁\n\n"
            "請確認雷電仍在指定頁面且無額外消耗。普通出擊會使用體力。\n"
            "模擬器與自動操作有帳號風險，請先核對遊戲規範。"
        )

    def confirm(self, mode, limit, resume=False):
        msg = QMessageBox(self)
        msg.setWindowTitle("恢復工作" if resume else "啟動前核對")
        msg.setTextFormat(Qt.TextFormat.PlainText)
        msg.setText(self.summary(mode, limit))
        msg.setInformativeText(
            "單步每次需另按確認。" if mode == "step" else "開始後將按已校準路線自動送出觸控。"
        )
        ok = msg.addButton(
            "已核對，繼續" if resume else "已核對，啟動", QMessageBox.ButtonRole.AcceptRole
        )
        cancel = msg.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(cancel)
        msg.exec()
        return msg.clickedButton() is ok

    def start_live(self, mode):
        if self.thread or not self.device or not self.profile or self.busy:
            return
        p, limit, device = self.profile, self.limit.value(), self.device
        if mode != "observe":
            if issues := p.missing(limit):
                return self.error("、".join(issues))
            if not self.confirm(mode, limit):
                return
        # 使用唯讀核對時的同一個 transport，重新連線必須重新選擇。
        device.revision = p.revision
        try:
            session = Session(device, p, mode, limit, timing=self.timing, keep=self.keep)
            self.window.fleet.add(session)
        except (ValueError, RuntimeError) as exc:
            return self.error(str(exc))
        self.session = session

        def run(publish):
            try:
                device.check_connection()
                return session.run(publish)
            finally:
                session.stop()
                self.window.fleet.remove(session)

        self.begin(mode, limit, run)

    def begin(self, mode, limit, task):
        self.jobs.version += 1
        self.trace = None
        self.show_plate()
        self.active_limit = limit
        self.paused = self.stopping = False
        self.action_id = self.last_event = None
        self.mode = mode
        self.badge.setText(MODES[mode])
        self.counter.setText(f"0 / {limit} 場")
        if self.playback:
            self.limit.hide()
        self.serial.setText("" if self.playback else self.device.serial)
        self.quest.setText("軌道練習場" if mode == "demo" else self.profile.name)
        self.source.setText({"demo": "合成畫面", "replay": "本機 PNG"}.get(mode, "即時畫面"))
        self.size.clear()
        self.canvas.show_frame(None)
        self.clear_details()
        self.state.setText("等待新畫面")
        self.intent.clear()
        self.evidence.clear()
        self.details.setChecked(False)
        self.log_button.setChecked(False)
        self.events.clear()
        self.event_line(f"開始{MODES[mode]}，上限 {limit} 場")
        mailbox = self.mail = Mailbox(self)
        mailbox.ready.connect(self.receive, Qt.ConnectionType.QueuedConnection)
        mailbox.finished.connect(self.ended, Qt.ConnectionType.QueuedConnection)

        def work():
            result, error = None, None
            try:
                result = task(mailbox.put)
            except Exception as exc:  # noqa: BLE001
                # 背景工作邊界一律向介面報錯，且不得自動重啟工作。
                error = str(exc)
            finally:
                mailbox.finished.emit(result, error)

        self.thread = Thread(target=work, name=f"session-{mode}", daemon=False)
        self.sync()
        self.thread.start()

    def receive(self):
        item = self.mail.take()
        if not item or self.stopping or (self.paused and self.session):
            return
        frame, r, d, action = item.frame, item.recognition, item.decision, item.action
        if self.session:
            self.frame = frame
        self.canvas.projection = (
            self.profile.strategy.projection
            if self.mode != "demo" and self.profile and self.profile.strategy
            else None
        )
        # 原頁等待確認時保留已送出的手指軌跡作參考，不會重建提案。
        if action:
            self.trace = action.gesture
        elif r.state != "TURN_READY" or d.reason != "等待已出手證據":
            self.trace = None
        self.canvas.show_frame(frame.image, r, self.trace)
        self.size.setText(f"{frame.size[0]} × {frame.size[1]} px")
        self.size.setToolTip(f"第 {frame.seq} 張")
        self.state.setText(label(r.state))
        self.evidence.setText(r.reason)
        self.counter.setText(f"{d.wins} / {self.active_limit} 場")
        self.timer.setText(f"剩 {item.remaining:.1f} 秒" if d.status == "ACTIVE" else "")
        hits = [h for h in r.hits if h.state == r.state]
        if not hits:
            hits = sorted(r.hits, key=lambda h: h.score, reverse=True)
        self.scores.setText("    ".join(f"{h.role}  {h.score:.3f}" for h in hits[:2]))
        self.scores.setToolTip(
            "\n".join(
                f"{h.state} {h.role}  {h.score:.3f}"
                + (f"  次佳 {h.second_score:.3f}" if h.second_score is not None else "")
                for h in r.hits
            )
        )
        self.intent.setText(action.description.splitlines()[0] if action else "")
        self.intent.setToolTip(action.description if action else "")
        # 主欄只顯示動作和必要提示。完整比對依據與座標可展開查看。
        message = item.message
        if action and self.mode == "step":
            message = "等待確認" if self.session.visible == action.id else "已送出"
        elif action:
            message = {"observe": "僅供預覽", "run": "已送出"}.get(self.mode, "")
        elif message.startswith("確認" + label(r.state) + "  "):
            message = "辨識中  " + message.rsplit("  ", 1)[-1]
        elif self.trace:
            message = "等待移動"
        self.reason.setText(message)
        self.reason.setToolTip(item.message)
        self.successor.setText(
            "下一頁　" + "、".join(map(label, d.expected)) if d.status == "ACTIVE" else ""
        )
        if action and action.gesture:
            self.evidence.setText(f"{r.reason}\n{action.start} → {action.end}")
        key = (r.state, action.id if action else None, d.status)
        if key != self.last_event:
            self.last_event = key
            if action:
                self.event_line(action.description.splitlines()[0])
            elif (
                not item.message.startswith("確認" + label(r.state) + "  ")
                and not self.trace
                and item.message != "等待已知的下一頁"
                and d.status == "ACTIVE"
            ):
                self.event_line(item.message)
        self.action_id = (
            action.id if action and self.mode == "step" and self.session.visible == action.id else None
        )
        self.sync()

    def ended(self, result, error):
        self.mail.deleteLater()
        self.limit.show()
        self.thread = self.session = self.playback = None
        self.action_id = None
        self.paused = self.stopping = False
        self.clear_details()
        if error:
            self.state.setText("工作中止")
            self.reason.setText(error)
        else:
            self.state.setText(
                {"PAUSED": "已暫停，請核對", "DONE": "勝利", "STOPPED": "已停止"}[result.status]
            )
            self.reason.setText(result.reason)
            self.counter.setText(f"{result.wins} / {self.active_limit} 場")
            # 示範完成訊息已包含場數，不在頁首重複顯示。
            if self.mode == "demo" and result.status == "DONE":
                self.counter.hide()
        self.intent.clear()
        self.evidence.clear()
        self.reason.setToolTip("")
        # 工作結束後仍保留預覽的來源，避免把回放畫面誤當成即時畫面。
        if self.mode in ("observe", "run", "step"):
            self.source.setText("最後擷取")
        self.event_line(self.reason.text())
        self.sync()
        if self.mode == "demo":
            self.quest.setText(self.profile.name if self.profile else "")
        self.window.check_close()

    def single(self):
        if self.playback:
            self.paused = True
            self.playback.change(step=True)
            self.badge.setText("逐格回放")
        elif self.mode == "step" and self.session:
            if self.session.approve(self.action_id):
                self.event_line("已確認一步，待新畫面複查")
            self.action_id = None
        else:
            self.start_live("step")
        self.sync()

    def toggle_pause(self):
        if self.playback:
            self.paused = not self.paused
            self.playback.change(pause=self.paused)
        elif self.session:
            if self.paused:
                if self.mode != "observe" and not self.confirm(self.mode, self.active_limit, True):
                    return
                if not self.session or not self.session.resume():
                    return
            else:
                self.session.pause()
            self.paused = not self.paused
        self.action_id = None
        self.event_line("已暫停" if self.paused else "已繼續")
        self.badge.setText("已暫停" if self.paused else MODES[self.mode])
        self.sync()

    def cancel(self):
        if self.session:
            self.session.stop()
        if self.playback:
            self.playback.change(stop=True)
        self.jobs.version += 1
        self.action_id, self.busy = None, False
        if self.thread:
            self.stopping = True
            self.badge.setText("停止中")
            self.intent.setText("輸入資格已撤銷")
            self.reason.setText("正在結束背景工作…")
        self.sync()


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("彈珠周回助手")
        self.setWindowIcon(icon())
        self.resize(1070, 800)
        self.dark = False
        self.closing = False
        self.fleet = Fleet()
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QFrame()
        header.setObjectName("band")
        logo = text()
        logo.setPixmap(icon().pixmap(46, 46))
        self.switch = button("深色模式", self.toggle_theme, "nav")
        self.mode_tag = text("  ●  離線", "chip")
        self.stop_all_button = button("停止  Esc", self.stop_all, "danger")
        band = row(
            logo,
            text("彈珠周回助手", "masthead"),
            self.mode_tag,
            None,
            button("＋ 新增工作", self.add, "nav"),
            button("工作紀錄", self.history, "nav"),
            self.switch,
            self.stop_all_button,
        )
        compact = self.screen().availableGeometry().height() < 730
        band.setContentsMargins(35, 5 if compact else 13, 36, 5 if compact else 12)
        header.setLayout(band)
        layout.addWidget(header)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setTabBarAutoHide(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.refresh_header)
        layout.addWidget(self.tabs, 1)
        self.serial_number = 0
        self.add()
        QApplication.instance().installEventFilter(self)

    def refresh_header(self):
        current = self.tabs.currentWidget()
        self.mode_tag.setVisible(bool(current and not current.home.isHidden()))
        multi = self.tabs.count() > 1
        self.stop_all_button.setText("全部停止" if multi else "停止  Esc")
        for i in range(self.tabs.count()):
            panel = self.tabs.widget(i)
            panel.stop.setVisible(multi and panel.thread is not None)

    def add(self):
        self.serial_number += 1
        tab = Dashboard(self)
        self.tabs.addTab(tab, f"工作 {self.serial_number:02}")
        self.tabs.setCurrentWidget(tab)

    def close_tab(self, index):
        tab = self.tabs.widget(index)
        tab.cancel()
        if tab.thread:
            tab.event_line("已停止工作，背景結束後可關閉分頁")
        elif self.tabs.count() > 1:
            self.tabs.removeTab(index)
            self.refresh_header()
            tab.deleteLater()

    def history(self):
        dialog = History(self)
        dialog.exec()
        dialog.deleteLater()

    def toggle_theme(self):
        self.dark = not self.dark
        theme(QApplication.instance(), self.dark)
        self.switch.setText("淺色模式" if self.dark else "深色模式")

    def stop_all(self):
        self.fleet.stop_all()
        for i in range(self.tabs.count()):
            self.tabs.widget(i).cancel()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.stop_all()
            # 子視窗仍可接收 Esc 以取消對話框。
            return QApplication.activeModalWidget() is None
        return False

    def check_close(self):
        if self.closing and not any(self.tabs.widget(i).thread for i in range(self.tabs.count())):
            self.close()

    def closeEvent(self, event):
        self.closing = True
        self.stop_all()
        if any(self.tabs.widget(i).thread for i in range(self.tabs.count())):
            self.setEnabled(False)
            event.ignore()
        else:
            QApplication.instance().removeEventFilter(self)
            event.accept()


def launch(smoke=False):
    """打包冒煙測試只播放合成示範，不接觸實際裝置。"""
    from PySide6.QtCore import QTimer

    app = QApplication.instance() or QApplication(sys.argv[:1])
    theme(app)
    window = Window()
    area = app.primaryScreen().availableGeometry()
    window.resize(min(1070, area.width() - 30), min(810, area.height() - 55))
    window.show()
    if smoke:
        panel = window.tabs.currentWidget()
        panel.speed.setCurrentIndex(3)
        panel.home_items[0].click()

        def inspect():
            if panel.thread:
                QTimer.singleShot(100, inspect)
                return
            code = 0 if panel.reason.text() == "完成 2 / 2 場，已達上限" else 1
            window.close()
            app.exit(code)

        QTimer.singleShot(100, inspect)
    return app.exec()
