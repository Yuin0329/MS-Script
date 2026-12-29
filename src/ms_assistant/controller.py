"""周回狀態機只處理新觀測，不認識 ADB 或視窗。時間來自可替換的單調時鐘。"""

from dataclasses import dataclass
from math import isfinite
from time import monotonic
from uuid import uuid4

TURN, MOTION, WIN = "TURN_READY", "IN_MOTION", "VICTORY"
QUEST, FRIEND, START, AGAIN = "QUEST_LIST", "FRIEND_LIST", "START_READY", "REPLAY_READY"
KINDS = {QUEST: "QUEST", FRIEND: "FRIEND", START: "START", TURN: "SWIPE", WIN: "NEXT", AGAIN: "REPLAY"}
LABEL = {
    TURN: "可以出手",
    MOTION: "移動或敵方行動",
    WIN: "勝利",
    QUEST: "關卡清單",
    FRIEND: "選擇好友",
    START: "確認出擊",
    AGAIN: "再次挑戰",
    "UNKNOWN": "畫面未辨識",
    "BLOCKED": "禁止操作",
    "": "等待畫面",
}
VERB = {
    "QUEST": "選擇關卡",
    "FRIEND": "選擇好友",
    "START": "出擊",
    "SWIPE": "手指拖曳",
    "NEXT": "繼續結算",
    "REPLAY": "同關再戰",
}


def label(state: str) -> str:
    return LABEL.get(state, state.replace("RESULT_", "結算頁 "))


@dataclass(frozen=True)
class Timing:
    interval: float = 0.2
    stable: int = 3
    response: float = 8
    motion: float = 60
    unknown: float = 5
    total: float = 1800

    def __post_init__(self):
        if type(self.stable) is not int or self.stable < 2:
            raise ValueError("需至少兩張連續畫面")
        if not all(isfinite(x) and x > 0 for x in vars(self).values()):
            raise ValueError("時間必須為正數且有限")


@dataclass(frozen=True)
class Proposal:
    id: str
    kind: str
    state: str
    battle: int
    turn: int
    target: tuple[int, int] | None


@dataclass(frozen=True)
class Decision:
    status: str
    state: str
    reason: str
    proposal: Proposal | None
    expected: tuple[str, ...]
    deadline: float
    wins: int
    battle: int
    turn: int
    confirmed: str = ""


class Controller:
    def __init__(self, limit, route, start=TURN, clock=monotonic, timing=Timing(), observe=False):
        if type(limit) is not int or limit <= 0:
            raise ValueError("場數必須為正整數")
        if start not in (TURN, QUEST):
            raise ValueError("請指定戰鬥或關卡清單起點")
        self.clock, self.timing, self.observe = clock, timing, observe
        self.limit, self.route, self.start = limit, dict(route), start
        self.session_id = uuid4().hex
        self.end = clock() + timing.total
        self.status, self.reason, self.page = "ACTIVE", "等待畫面", ""
        self.wins = self.battle = self.turn = 0
        self.last_seq, self.count, self.candidate = -1, 0, None
        self.unknown_at = self.due = None
        self.offer = self.pending = None
        self.confirmed = ""
        self.expected = (QUEST,) if start == QUEST else (TURN, MOTION)
        self.visited = set()

    @property
    def deadline(self):
        deadlines = [self.end]
        if self.due is not None:
            deadlines.append(self.due)
        if self.unknown_at is not None:
            deadlines.append(self.unknown_at + self.timing.unknown)
        return min(deadlines)

    def decision(self, reason=None, proposal=None):
        if reason:
            self.reason = reason
        return Decision(
            self.status,
            self.page,
            self.reason,
            proposal,
            self.expected,
            self.deadline,
            self.wins,
            self.battle,
            self.turn,
            self.confirmed,
        )

    def halt(self, reason="已手動停止", status="PAUSED"):
        # 終態不可倒退。重新啟動需要全新的工作階段與授權。
        if self.status == "ACTIVE":
            self.offer = None
            self.status, self.reason = status, reason
        return self.decision()

    def expired(self):
        if self.clock() >= self.end:
            return "工作已達最長執行時間"
        if self.due is not None and self.clock() >= self.due:
            return "動作未獲確認，停止重送" if self.pending else "等待戰鬥動畫逾時"
        if self.unknown_at is not None and self.clock() >= self.unknown_at + self.timing.unknown:
            return "畫面持續未知，請核對模板與前景"
        return ""

    def reserve(self, proposal):
        """輸出前先上鎖。ADB 回應成功也不能在原頁解除鎖定。"""
        if (
            self.status != "ACTIVE"
            or not proposal
            or self.observe
            or self.pending
            or self.offer != proposal
            or self.count < self.timing.stable
            or self.expired()
        ):
            raise RuntimeError("提案已失效或未授權")
        self.pending, self.offer = proposal, None
        self.due = self.clock() + self.timing.response

    def feed(self, state, seq, target=None, problem=""):
        self.confirmed = ""
        if self.status != "ACTIVE":
            return self.decision()
        if state in ("STOP", "TIMEOUT", "BLOCKED") or problem:
            return self.halt(
                problem
                or {
                    "STOP": "已手動停止",
                    "TIMEOUT": "觸控結果未知，請人工核對",
                    "BLOCKED": "偵測到禁止操作的畫面",
                }[state],
                "STOPPED" if state == "STOP" else "PAUSED",
            )
        if why := self.expired():
            return self.halt(why)
        if seq <= self.last_seq:
            return self.halt("畫面序號過期")
        self.last_seq = seq
        key = (state, target)
        self.count = self.count + 1 if key == self.candidate else 1
        self.candidate = key
        if state == "UNKNOWN":
            if self.unknown_at is None:
                self.unknown_at = self.clock()
            return self.decision("尚未辨識，暫停提案")
        self.unknown_at = None
        if self.count < self.timing.stable:
            return self.decision(f"確認{label(state)}  {self.count} / {self.timing.stable}")
        if state == self.page:
            if self.pending:
                return self.decision("等待已出手證據" if state == TURN else "等待已知的下一頁")
            if self.offer and self.offer.target != target:
                return self.halt("原目標已位移，請重新核對")
            return self.decision("等待動畫結束" if state == MOTION else "等待確認", self.offer)

        if state not in self.expected:
            return self.halt(f"未預期的{label(state)}，請核對起點與路線")
        if self.offer and not self.observe:
            return self.halt("尚未送出，畫面已改變")
        if self.pending:
            self.confirmed = self.pending.id
        self.pending = self.offer = self.due = None
        previous, self.page = self.page, state
        if state in (TURN, MOTION):
            # 只有從起點、出擊或再戰真正進入戰鬥才產生場次。
            if previous not in (MOTION, TURN):
                if self.battle != self.wins or self.battle >= self.limit:
                    return self.halt("場次未結束或超出上限")
                self.battle += 1
                self.turn = 0
            if state == MOTION:
                self.expected = (TURN, WIN)
                self.due = self.clock() + self.timing.motion
                return self.decision("等待動畫結束")
            self.turn += 1
            self.expected = (MOTION, WIN)
        else:
            if state == WIN:
                if self.battle != self.wins + 1 or previous not in (MOTION, TURN):
                    return self.halt("缺少本場戰鬥紀錄")
                self.wins += 1
                if self.wins >= self.limit:
                    return self.halt(f"完成 {self.wins} / {self.limit} 場，已達上限", "DONE")
            self.expected = tuple(self.route.get(state, ()))
            if not self.expected:
                return self.halt(f"未設定{label(state)}的下一頁")
        kind = KINDS.get(state, "NEXT" if state.startswith("RESULT_") else None)
        if not kind:
            return self.halt("不支援的動作")
        # 出擊前頁面歸屬下一場。結算與重打歸屬剛結束的場次。
        number = self.wins + 1 if state in (QUEST, FRIEND, START) else self.battle
        turn = self.turn if state == TURN else 0
        token = f"{self.session_id}/{number}/{turn}/{state}/{kind}"
        if token in self.visited:
            return self.halt("同一頁重複出現")
        self.visited.add(token)
        self.offer = Proposal(token, kind, state, number, turn, target)
        return self.decision("已穩定辨識，僅供預覽" if self.observe else "已穩定辨識", self.offer)
