"""以合成影像實際繪製 Qt 預覽，核對主題、註記與原圖的隔離。"""

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor

from ms_assistant.canvas import Canvas, _keep_clear, _label_rect
from ms_assistant.strategy import Gesture
from ms_assistant.style import theme
from ms_assistant.vision import Hit, Recognition


@pytest.fixture
def plate(qapp, qtbot):
    """每個案例另建畫布，還原整個應用程式原有主題。"""
    dark = bool(qapp.property("darkPaper"))
    canvas = Canvas()
    canvas.resize(360, 280)
    qtbot.addWidget(canvas)
    canvas.show()
    yield canvas
    theme(qapp, dark)


@pytest.mark.parametrize("background", [6, 249])
def test_raw_samples_and_target_centers_remain_intact(plate, qapp, background):
    # 刻意讓標記、框線及射線交疊。中心像素即使切換主題也應完整露出。
    sample = np.full((280, 360, 3), background, dtype=np.uint8)
    sample[74:86, 94:106] = [20, 60, 170]
    original = sample.copy()
    hit = Hit("S", "頁面", (10, 50, 320, 120), (64, 60, 136, 100), 1, (205, 60, 277, 100), 0.2, True)
    recognition = Recognition("S", "中心測試", (hit,), (100, 80))
    gesture = Gesture((100, 180), (100, 25), 300, -90)
    plate.show_frame(sample, recognition, gesture)
    plate.projection = 180
    plate.marks = [((100, 80, 240, 230), "allowed"), ((180, 150, 210, 200), "forbidden")]
    plate.pin = gesture.start
    raw = plate._image.copy()
    for dark in (False, True):
        theme(qapp, dark)
        qapp.processEvents()
        view = plate.grab().toImage()
        ratio = view.devicePixelRatio()
        for point in (gesture.start, recognition.target):
            x, y = point
            assert view.pixelColor(round(x * ratio), round(y * ratio)) == raw.pixelColor(x, y)
            assert plate.image_point(QPointF(x, y)) == point
        assert plate._image == raw
        assert raw.pixelColor(100, 80) == QColor(170, 60, 20)
        assert np.array_equal(sample, original)


def test_caption_uses_margin_and_avoids_arrow_tips():
    # 寬圖版優先利用兩側留白。兩個端點若靠得很近，註記不能互相重疊。
    viewport = QRectF(0, 0, 500, 540)
    image = QRectF(100, 0, 300, 540)
    tip = QPointF(320, 44)
    clear = _keep_clear(tip, 13)
    first = _label_rect(viewport, image, tip, 70, 24, [clear])
    assert first is not None and viewport.contains(first) and not image.intersects(first)
    second = _label_rect(viewport, image, tip, 70, 24, [clear, first])
    assert second is not None and viewport.contains(second)
    assert not first.intersects(second) and not clear.intersects(second)


def test_empty_plate_prompt_can_yield_to_import_control(plate):
    # 編輯器會疊上真正可操作的按鈕，空圖版本身不應再重複顯示說明文字。
    plate.set_empty_message("選擇裝置以預覽")
    old = plate.grab().toImage()
    plate.set_empty_message("")
    blank = plate.grab().toImage()
    assert old != blank
    assert blank.pixelColor(blank.width() // 2, blank.height() // 2) == blank.pixelColor(1, 1)
    assert plate.image_point(QPointF(180, 140)) is None
