"""離線資料來源及記錄輸出。這條管線不建立任何可發送命令的物件。"""

from dataclasses import replace
from pathlib import Path

from .controller import Controller, Timing
from .device import Frame, decode_png
from .engine import Engine
from .journal import Journal
from .synthetic import demo_profile, render


class VirtualClock:
    """回放只看原始擷取時間，暫停或調整播放速度不影響期限。"""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def demo_frames(limit):
    # 第一場示範等待動畫。每一頁保留幾張相同畫面，讓使用者檢查去重。
    for n in range(limit):
        if n:
            yield from ["RESULT_1", "REPLAY_READY", "FRIEND_LIST", "START_READY"]
        yield from ["TURN_READY", "IN_MOTION", "VICTORY"]


def generated(states, repeats=1):
    """每次擷取都有獨立流水號，即使像素內容相同也算新的一張。"""
    for index, state in enumerate(states):
        image = render(state)
        for step in range(repeats):
            yield (index * repeats + step) / 5, image


def png_sequence(folder):
    """檔案按名稱排序，保留檔案修改時間差。不接受時間倒退的序列。"""
    files = sorted(Path(folder).glob("*.png"))
    if not files:
        raise ValueError("資料夾內找不到 PNG")
    start = files[0].stat().st_mtime_ns
    for file in files:
        yield (file.stat().st_mtime_ns - start) / 1e9, decode_png(file.read_bytes())


class Replay:
    """每一步先記錄提案，再由虛擬裝置回傳相同狀態複查，不消耗下一張。"""

    def __init__(self, profile, limit, frames, root=Path("runs"), timing=None):
        self.clock = VirtualClock()
        self.controller = Controller(limit, profile.route, profile.start, self.clock, timing or Timing())
        self.profile, self.frames, self.root = profile, frames, root
        self.actions = []
        self.mode = "demo" if profile.demo else "replay"

    @classmethod
    def demo(cls, limit=2, root=Path("runs")):
        return cls(demo_profile(), limit, generated(demo_frames(limit), 5), root)

    def play(self, wait=lambda seconds: True):
        m, p = self.controller, self.profile
        with Journal(self.mode, self.mode, m.session_id, self.root) as log:
            self.path = log.path
            engine = Engine(p, m, log)
            try:
                for seq, (t, image) in enumerate(self.frames, 1):
                    if t < self.clock.now:
                        raise ValueError("截圖時間倒退，請依擷取順序命名及保留時間")
                    if not wait(t - self.clock.now):
                        m.halt("回放已停止", "STOPPED")
                        break
                    self.clock.now = t
                    frame = Frame(image, self.mode, seq, t, p.package, p.revision)
                    update = engine.read(frame)
                    if update.action:
                        engine.reserve(update)
                        if not engine.verify(frame, update):
                            raise ValueError("離線複查失敗")
                        self.actions.append(update.action)
                        log.write(
                            t=t,
                            event="simulated",
                            action_id=update.action.id,
                            battle=update.decision.proposal.battle,
                        )
                        update = replace(
                            update,
                            message="已記錄模擬動作，等待下一個已知畫面",
                            remaining=m.deadline - t,
                        )
                    yield update
                    if m.status != "ACTIVE":
                        break
                if m.status == "ACTIVE":
                    m.halt("回放結束，未達場次上限", "STOPPED")
            except Exception as exc:
                m.halt(str(exc))
                raise
            finally:
                log.write(
                    t=self.clock.now,
                    event="end",
                    status=m.status,
                    reason=m.reason,
                    wins=m.wins,
                    battle=m.battle,
                )
