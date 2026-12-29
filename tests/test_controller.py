"""獨立跑完規格表。以整數毫秒推進虛擬時間，不等待真實逾時。"""

import csv
from pathlib import Path

import pytest

from ms_assistant.controller import MOTION, QUEST, TURN, WIN, Controller, Timing

CASES = list(csv.DictReader(Path(__file__).with_name("cases.csv").read_text("ascii").splitlines()))
ROUTE = {
    QUEST: ("FRIEND_LIST",),
    "FRIEND_LIST": ("START_READY",),
    "START_READY": (TURN,),
    WIN: ("RESULT_1",),
    "RESULT_1": ("REPLAY_READY",),
    "REPLAY_READY": ("FRIEND_LIST",),
}


def states(row):
    for part in row["observations"].split():
        state, _, count = part.partition("*")
        yield from [state] * int(count or 1)


@pytest.mark.parametrize("row", CASES, ids=lambda row: row["id"])
def test_specification(row):
    now = 0
    start = QUEST if row["observations"].startswith(QUEST) else TURN
    machine = Controller(int(row["limit"]), ROUTE, start, clock=lambda: now / 1000)
    actions = []
    for seq, state in enumerate(states(row)):
        decision = machine.feed(state, seq)
        if action := decision.proposal:
            machine.reserve(action)
            actions.append(action.kind)
        now += 200
    assert (" ".join(actions) or "NONE", machine.wins, machine.status) == (
        row["expected_actions"],
        int(row["wins"]),
        row["end"],
    )
    if row["id"] in {"T01", "T11"}:
        assert "未獲確認" in machine.reason


@pytest.mark.parametrize("limit", [0, -1, 1.4, float("inf"), True])
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        Controller(limit, ROUTE)


def test_evidence_timeout_and_new_capture():
    # 畫面序號不能重播。未見穩定動畫以前，未知畫面不重設八秒期限。
    machine = Controller(1, ROUTE)
    machine.feed(TURN, 1)
    assert machine.feed(TURN, 1).status == "PAUSED"
    now = 0
    machine = Controller(1, ROUTE, clock=lambda: now)
    for seq in range(3):
        machine.feed(TURN, seq)
    machine.reserve(machine.offer)
    now = 7
    machine.feed("UNKNOWN", 3)
    now = 8
    assert "未獲確認" in machine.feed(TURN, 4).reason


def test_motion_and_total_deadline():
    now = 0
    machine = Controller(1, ROUTE, clock=lambda: now)
    for seq in range(3):
        machine.feed(MOTION, seq)
    now = 59
    assert machine.feed(MOTION, 3).status == "ACTIVE"
    now = 60
    assert machine.feed(MOTION, 4).status == "PAUSED"
    machine = Controller(1, ROUTE, clock=lambda: now, timing=Timing(total=2))
    now += 2
    assert "最長" in machine.feed(TURN, 1).reason


def test_only_known_successor():
    machine = Controller(2, ROUTE)
    for seq, state in enumerate([TURN] * 3 + ["REPLAY_READY"] * 3):
        d = machine.feed(state, seq)
        if d.proposal:
            machine.reserve(d.proposal)
    assert d.status == "PAUSED" and machine.wins == 0
