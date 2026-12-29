"""座標、角度與禁區。用原始解析度驗證，不依賴桌面 DPI 或 ADB。"""

from dataclasses import replace

import pytest

from ms_assistant.strategy import Strategy, plan, to_image

SIZE = 720, 1280
BASE = Strategy((360, 640), (0, 0, 720, 1280), 120, 300, 90)


def test_preview_mapping():
    # 題定算例、留白邊界與任意縮放後的等價位置。
    assert to_image((300, 400), SIZE, (600, 800)) == (360, 640)
    assert to_image((75, 0), SIZE, (600, 800)) == (0, 0)
    assert to_image((74.99, 100), SIZE, (600, 800)) is None
    assert to_image((525, 100), SIZE, (600, 800)) is None
    assert to_image((450, 600), SIZE, (900, 1200)) == (360, 640)
    assert to_image((300, 50), (1280, 720), (600, 800)) is None


@pytest.mark.parametrize(
    "angle,end",
    [
        (0, (480, 640)),
        (90, (360, 760)),
        (180, (240, 640)),
        (-90, (360, 520)),
    ],
)
def test_finger_direction(angle, end):
    # 彈射預覽偏移角不應改變實際手指方向。
    gesture = plan(replace(BASE, angle=angle, projection=180), 1, 1)
    assert gesture.end == end


def test_seed_and_repeated_preview():
    # 預覽重抽及同時執行的其他裝置不能改變本回合角度。
    strategy = replace(BASE, mode="range", angle=-90, high=-45, seed=1234)
    first = plan(strategy, 1, 1)
    second = plan(strategy, 1, 2)
    assert -90 <= first.angle <= -45
    assert first != second
    assert first == plan(strategy, 1, 1)


def test_draft_without_strategy():
    # 觀察模式可以載入尚未設定手勢的草稿，不能據此猜測輸入位置。
    with pytest.raises(ValueError, match="尚未校準"):
        plan(None, 1, 1)


@pytest.mark.parametrize(
    "change",
    [
        {"safe": (360, 640, 720, 760)},
        {"start": (-1, 10)},
        {"forbidden": ((355, 700, 368, 703),)},
        {"angle": float("nan")},
        {"duration": 0},
        {"length": 1},
        {"mode": "range", "high": 30},
        {"angle": 45, "forbidden": ((396, 676, 397, 677),)},
    ],
)
def test_reject_invalid_or_crossing_segments(change):
    # 只檢查起終點會漏掉路徑中間的窄禁區。
    with pytest.raises(ValueError):
        plan(replace(BASE, **change), 1, 1)
