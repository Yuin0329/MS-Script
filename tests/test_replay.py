"""規格中的影像整合驗收。必須逐張算出模板分數，並確認離線端無 ADB 呼叫。"""

import json
import os

import cv2
import pytest
from test_controller import CASES, states

from ms_assistant import device
from ms_assistant.replay import Replay, generated, png_sequence
from ms_assistant.synthetic import demo_profile, render


@pytest.mark.parametrize(
    "row", [r for r in CASES if r["id"] in {"T02", "T04", "T10"}], ids=lambda row: row["id"]
)
def test_opencv_controller(row, tmp_path, monkeypatch):
    monkeypatch.setattr(device, "_command", lambda *a, **kw: pytest.fail("離線不得執行 ADB"))
    player = Replay(demo_profile(), int(row["limit"]), generated(states(row)), tmp_path)
    updates = list(player.play())
    assert all(x.recognition.hits for x in updates if x.recognition.state != "BLOCKED")
    assert [a.kind for a in player.actions] == row["expected_actions"].split()
    assert (player.controller.wins, player.controller.status) == (int(row["wins"]), row["end"])
    records = [json.loads(line) for line in player.path.read_text("utf-8").splitlines()]
    assert records[-1]["status"] == row["end"]
    assert len([r for r in records if r["event"] == "pending"]) == len(player.actions)


def test_png_time_and_unicode(tmp_path):
    for i in range(3):
        path = tmp_path / f"截圖 0{i}.png"
        path.write_bytes(cv2.imencode(".png", render("TURN_READY"))[1].tobytes())
        os.utime(path, (100 + i, 100 + i))
    assert [t for t, _ in png_sequence(tmp_path)] == [0, 1, 2]
