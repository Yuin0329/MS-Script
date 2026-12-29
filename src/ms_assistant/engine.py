"""共用辨識與決策管線。回放與實機使用相同的比對器、控制器和手勢。"""

from collections.abc import Callable
from dataclasses import asdict, dataclass

from .controller import VERB, Controller, Decision, Proposal
from .device import Frame
from .profiles import Profile
from .strategy import Gesture, plan
from .vision import Recognition, recognize


@dataclass(frozen=True)
class Action:
    id: str
    kind: str
    start: tuple[int, int]
    end: tuple[int, int] | None = None
    duration: int = 0
    angle: float | None = None

    @property
    def gesture(self):
        return Gesture(self.start, self.end, self.duration, self.angle) if self.end else None

    @property
    def description(self):
        if self.end:
            return f"手指拖曳  {self.angle:.1f}°　{self.duration} ms\n{self.start} → {self.end}"
        return f"{VERB[self.kind]}  {self.start}"


@dataclass(frozen=True)
class Update:
    frame: Frame
    recognition: Recognition
    decision: Decision
    action: Action | None
    remaining: float
    message: str


class Engine:
    """只產生預計動作。輸出端必須先寫入待確認紀錄才可取用。"""

    def __init__(
        self,
        profile: Profile,
        machine: Controller,
        journal,
        detector: Callable = recognize,
        planner: Callable = plan,
    ):
        self.profile, self.machine, self.journal = profile, machine, journal
        self.detector, self.planner = detector, planner
        self.revision = profile.revision
        self.action = None
        self.started = machine.clock()

    def materialize(self, p: Proposal) -> Action:
        # 同一回合沿用相同物件，介面與複查都不能重新抽角度。
        if self.action and self.action.id == p.id:
            return self.action
        if p.kind == "SWIPE":
            if self.profile.strategy is None:
                raise ValueError("請先在校準精靈設定拖曳策略")
            g = self.planner(self.profile.strategy, p.battle, p.turn)
            return Action(p.id, p.kind, g.start, g.end, g.duration, g.angle)
        if p.target is None:
            raise ValueError("缺少按鈕中心")
        return Action(p.id, p.kind, p.target)

    def inspect(self, frame):
        if frame.revision != self.revision or self.profile.revision != self.revision:
            raise ValueError("設定版本已變更")
        if frame.size != self.profile.size:
            raise ValueError("畫面尺寸或方向不符")
        if frame.package != self.profile.package:
            raise ValueError("已切出指定前景，請核對遊戲")
        return self.detector(frame.image, self.profile)

    def read(self, frame: Frame, accept=None) -> Update | None:
        r = self.inspect(frame)
        m = self.machine

        def decide():
            return m.feed(r.state, frame.seq, r.target, r.reason if r.state == "BLOCKED" else "")

        d = accept(decide) if accept else decide()
        if d is None:
            return None
        action = None
        if d.proposal:
            try:
                self.action = action = self.materialize(d.proposal)
            except ValueError as exc:
                d = m.halt(str(exc))
        now = m.clock()
        remain = max(0, d.deadline - now)
        # 記錄每次看到的狀態與決策。觀察模式的建議不會成為成功送出的動作。
        # 出擊準備屬下一場，不能因尚未正式建立 battle_id 而歸入上一場。
        battle = d.battle
        if r.state in {"QUEST_LIST", "FRIEND_LIST", "START_READY"}:
            battle = d.wins + 1
        self.journal.write(
            t=round(now - self.started, 4),
            event="frame",
            seq=frame.seq,
            revision=self.revision,
            state=r.state,
            scores=[(h.state, h.role, h.score, h.second_score) for h in r.hits],
            evidence=r.reason,
            reason=d.reason,
            status=d.status,
            wins=d.wins,
            battle=battle,
            turn=d.turn,
            expected=d.expected,
            confirmed=d.confirmed,
            remaining=round(remain, 3),
            suggestion=asdict(action) if action else None,
        )
        return Update(frame, r, d, action, remain, d.reason)

    def reserve(self, update: Update):
        self.machine.reserve(update.decision.proposal)
        self.journal.write(
            event="pending",
            action=asdict(update.action),
            action_id=update.action.id,
            battle=update.decision.proposal.battle,
            state=update.recognition.state,
            t=round(self.machine.clock() - self.started, 4),
            seed=getattr(self.profile.strategy, "seed", None),
        )

    def verify(self, frame, update):
        result = self.inspect(frame)
        p = update.decision.proposal
        return (
            self.machine.pending == p
            and result.state == p.state
            and result.target == p.target
            and self.machine.status == "ACTIVE"
            and not self.machine.expired()
        )
