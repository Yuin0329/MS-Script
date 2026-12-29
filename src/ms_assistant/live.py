"""每台裝置一個工作階段。UI 僅能停止、暫停或確認目前看得見的那一步。"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from threading import Event, Lock
from time import monotonic

from .controller import Controller, Timing
from .device import MAX_AGE
from .engine import Engine
from .executor import Executor, Gate
from .journal import Journal
from .profiles import Profile
from .vision import recognize


class Session:
    """由單一背景執行緒呼叫 run；取消與單步確認可從 GUI 執行緒直接呼叫。"""

    def __init__(
        self,
        device,
        profile: Profile,
        mode,
        limit,
        *,
        timing=None,
        keep=0,
        root=Path("runs"),
        detector=recognize,
    ):
        if mode not in {"observe", "step", "run"} or profile.demo or not device.serial:
            raise ValueError("請指定實機設定與裝置")
        self.profile = deepcopy(profile)
        self.device, self.serial, self.mode = device, device.serial, mode
        self.machine = Controller(
            limit, profile.route, profile.start, timing=timing or Timing(), observe=mode == "observe"
        )
        self.root, self.keep, self.detector = root, keep, detector
        self.gate = Gate()
        self.stopped, self.awake = Event(), Event()
        self.awake.set()
        self.lock = Lock()
        self.visible = self.approved = None
        self.latest = None
        self.started = False

    def approve(self, identifier):
        # 無提案時不能預約下一步。連點兩次也只消耗這一筆授權。
        with self.lock:
            if (
                self.mode != "step"
                or not identifier
                or identifier != self.visible
                or self.approved
                or self.gate.cancelled
                or self.stopped.is_set()
            ):
                return False
            self.approved = identifier
            return True

    def stop(self):
        self.stopped.set()
        with self.lock:
            self.gate.cancel()
            self.approved = self.visible = None
            self.awake.set()

    def pause(self):
        with self.lock:
            self.awake.clear()
            self.gate.cancel()
            self.approved = self.visible = None

    def resume(self):
        # 只允許人工確認後重開資格。保留原本的回合、場次與待確認鎖。
        with self.lock:
            if self.stopped.is_set() or self.awake.is_set():
                return False
            self.gate = Gate()
            self.awake.set()
            return True

    def _check(self, frame):
        if self.device.serial != self.serial or frame.serial != self.serial:
            raise RuntimeError("裝置識別已變更")
        if not 0 <= monotonic() - frame.at <= MAX_AGE:
            raise RuntimeError("畫面過期，請檢查擷取效能")

    def _process(self, engine, frame, gate, output):
        self._check(frame)

        def accept(decide):
            # 辨識期間可立即停止。只在提交狀態時持鎖，丟棄舊工作回傳的影像。
            with self.lock:
                if gate.cancelled or self.stopped.is_set():
                    return None
                self._check(frame)
                return decide()

        update = engine.read(frame, accept)
        if update is None:
            return None
        self._check(frame)
        action, m = update.action, self.machine
        with self.lock:
            if gate.cancelled:
                return None
            self.visible = action.id if action else None
            authorized = self.mode == "run" or (self.mode == "step" and self.approved == self.visible)
            self.approved = None
            if action and authorized:
                self.visible = None
        if action and authorized:
            engine.reserve(update)

            def verify(new):
                self.latest = new
                return engine.verify(new, update)

            output.send(action, frame, verify, deadline=m.deadline)
            engine.journal.write(
                event="response",
                action_id=action.id,
                battle=update.decision.proposal.battle,
                result="ADB 已回應，仍待畫面確認",
            )
            update = replace(
                update, remaining=max(0, m.deadline - monotonic()), message="已送出，等待畫面確認"
            )
        elif action and self.mode == "step":
            update = replace(update, message="請核對目標，再按「執行這一步」")
        elif action:
            update = replace(update, message="僅顯示建議，等待你手動操作")
        return update

    def run(self, publish):
        m, profile = self.machine, self.profile
        with self.lock:
            if self.started:
                raise RuntimeError("工作階段不可重用")
            self.started = True
        try:
            with Journal(self.mode, self.serial, m.session_id, self.root, self.keep) as log:
                self.path = log.path
                engine = Engine(profile, m, log, detector=self.detector)
                active = frame = output = None
                try:
                    profile.check()
                    if self.mode != "observe" and (issues := profile.missing(m.limit)):
                        raise ValueError("、".join(issues))
                    while m.status == "ACTIVE" and not self.stopped.is_set():
                        if not self.awake.wait(0.2):
                            if why := m.expired():
                                m.halt(why)
                            continue
                        gate = self.gate
                        if gate.cancelled:
                            continue
                        if gate is not active:
                            # 暫停前的幀不可湊進恢復後的連續穩定判斷。
                            m.count, m.candidate = 0, None
                            log.write(
                                event="start" if active is None else "resume",
                                battle=m.battle,
                                revision=profile.revision,
                                limit=m.limit,
                            )
                            active = gate
                            output = None if self.mode == "observe" else Executor(self.device, gate)
                        if why := m.expired():
                            m.halt(why)
                            break
                        started = monotonic()
                        self.latest = None
                        frame = self.device.capture()
                        self.latest = frame
                        if gate.cancelled:
                            continue
                        updated = self._process(engine, frame, gate, output)
                        if updated and not gate.cancelled:
                            publish(updated)
                        gate.wait(max(0, m.timing.interval - (monotonic() - started)))
                    if self.stopped.is_set():
                        m.halt("已手動停止", "STOPPED")
                except Exception as exc:  # noqa: BLE001
                    # 讀取、送出或日誌錯誤皆停止，下一次啟動需重新核對，永不補送。
                    if self.stopped.is_set():
                        m.halt("已手動停止", "STOPPED")
                    else:
                        m.halt(str(exc))
                finally:
                    self.stop()
                    frame = self.latest
                    if (
                        m.status == "PAUSED"
                        and frame is not None
                        and frame.package == profile.package
                        and frame.serial == self.serial
                        and frame.size == profile.size
                    ):
                        log.snapshot(frame.image)
                    log.write(
                        event="end",
                        status=m.status,
                        reason=m.reason,
                        wins=m.wins,
                        battle=m.battle,
                        pending=m.pending.id if m.pending else None,
                    )
        finally:
            self.stop()
        return m.decision()


class Fleet:
    """同一序號同時只容許一個工作。等舊執行緒完成清理後才能重新登記。"""

    def __init__(self):
        self.sessions = {}
        self.lock = Lock()

    def add(self, session):
        with self.lock:
            if session.serial in self.sessions:
                raise ValueError("已有工作使用此裝置，請先停止")
            self.sessions[session.serial] = session

    def remove(self, session):
        with self.lock:
            if self.sessions.get(session.serial) is session:
                del self.sessions[session.serial]

    def stop_all(self):
        with self.lock:
            for session in self.sessions.values():
                session.stop()
