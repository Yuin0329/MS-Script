"""以離屏 Qt 操作真實滑鼠事件。樣本都是測試產生的雜訊，不需要 ADB。"""

import os

import cv2
import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QFileDialog

from ms_assistant.canvas import Canvas
from ms_assistant.editor import Editor
from ms_assistant.profiles import Page, Profile, load_profile, make_template
from ms_assistant.strategy import Strategy, plan
from ms_assistant.vision import recognize


@pytest.fixture
def sample():
    # 固定種子且有紋理，同張圖不同位置可用於建立兩個獨立特徵。
    return np.random.default_rng(2026).integers(0, 255, (320, 180, 3), dtype=np.uint8)


def test_scaled_viewport_excludes_margins_and_supports_reverse_drag(qtbot):
    canvas = Canvas()
    qtbot.addWidget(canvas)
    canvas.resize(600, 800)
    canvas.show_frame(np.zeros((1280, 720, 3), np.uint8))
    canvas.select_tool("rect")
    canvas.show()
    marked = []
    canvas.marked.connect(marked.append)
    assert canvas.image_point(QPointF(300, 400)) == (360, 640)
    # 在留白起始的拖曳必須整個拒絕，不可吸附到邊緣。
    qtbot.mousePress(canvas, Qt.LeftButton, pos=QPoint(74, 400))
    qtbot.mouseRelease(canvas, Qt.LeftButton, pos=QPoint(300, 400))
    assert not marked
    qtbot.mousePress(canvas, Qt.LeftButton, pos=QPoint(300, 400))
    qtbot.mouseRelease(canvas, Qt.LeftButton, pos=QPoint(200, 300))
    assert marked == [(200, 480, 361, 641)]
    canvas.select_tool("point")
    qtbot.mouseClick(canvas, Qt.LeftButton, pos=QPoint(300, 400))
    assert marked[-1] == (360, 640)


def test_import_draw_verify_and_save(qtbot, monkeypatch, tmp_path, sample):
    # 使用中文和空格路徑，直接檢查存回的 Android 像素與射線結果。
    png = tmp_path / "關卡 取樣.png"
    png.write_bytes(cv2.imencode(".png", sample)[1].tobytes())
    editor = Editor(package="test.game")
    qtbot.addWidget(editor)
    editor.show()
    editor.name.setText("第一關")
    editor.set_connected(False)
    assert not editor.capture.isEnabled() and not editor.burst.isEnabled()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(png), ""))
    qtbot.mouseClick(editor.empty_import, Qt.LeftButton)
    qtbot.waitUntil(lambda: editor.image is not None)
    editor.tabs.setCurrentIndex(1)
    editor._mark((10, 30, 40, 60))
    qtbot.waitUntil(lambda: not editor._busy)
    assert editor.tool.currentData() == "target"
    editor._mark((90, 90, 120, 120))
    qtbot.waitUntil(lambda: not editor._busy)
    qtbot.waitUntil(lambda: editor.canvas.recognition is not None)
    assert editor.canvas.recognition.state == "TURN_READY"
    editor.tabs.setCurrentIndex(2)
    editor._mark((5, 10, 175, 310))
    editor._mark((20, 120))
    assert editor.canvas.gesture.end == (140, 120)
    editor.tabs.setCurrentIndex(3)
    editor._sample(True)
    qtbot.waitUntil(lambda: not editor._busy)
    assert not editor.profile.pages["TURN_READY"].positive
    changed = sample.copy()
    changed[0, 0] ^= 255
    editor.add_frame(changed, "test.game")
    editor._sample(True)
    qtbot.waitUntil(lambda: not editor._busy)
    assert len(editor.profile.pages["TURN_READY"].positive) == 1
    negative = sample.copy()
    negative[90:120, 90:120] = 0
    editor.add_frame(negative, "test.game")
    editor._sample(False)
    qtbot.waitUntil(lambda: not editor._busy)
    assert len(editor.profile.pages["TURN_READY"].negative) == 1
    path = tmp_path / "設定 第一關.json"
    with qtbot.waitSignal(editor.saved):
        editor._save(path)
    p = load_profile(path)
    assert p.name == "第一關" and p.size == (180, 320)
    assert p.pages["TURN_READY"].anchor.box == (10, 30, 40, 60)
    assert plan(p.strategy, 1, 1).end == (140, 120)
    assert recognize(sample, p).state == "TURN_READY"
    assert recognize(negative, p).state != "TURN_READY"


def test_empty_canvas_drop_and_read_only_capture(qtbot, tmp_path, sample):
    """拖進圖版的 PNG 使用與檔案對話框相同的檢查，拒絕遠端來源與壞圖。"""
    editor = Editor()
    qtbot.addWidget(editor)
    editor.resize(960, 640)
    editor.show()
    signals = []
    editor.captureRequested.connect(lambda: signals.append(True))
    assert editor.empty_import.isVisible() and not editor.empty_capture.isVisible()
    editor.set_connected(True)
    qtbot.mouseClick(editor.empty_capture, Qt.LeftButton)
    assert signals == [True]
    editor.set_connected(False)
    assert not editor.empty_capture.isVisible()

    def drop(url):
        mime = QMimeData()
        mime.setUrls([url])
        pos = editor.canvas.rect().center()
        args = (
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        # 新版 Qt 已採用浮點事件座標，舊版仍只接受 QPoint。
        try:
            enter = QDragEnterEvent(QPointF(pos), *args)
        except TypeError:
            enter = QDragEnterEvent(pos, *args)
        QApplication.sendEvent(editor.canvas, enter)
        if not enter.isAccepted():
            return False
        event = QDropEvent(QPointF(pos), *args)
        QApplication.sendEvent(editor.canvas, event)
        return event.isAccepted()

    path = tmp_path / "樣本 之一.PNG"
    assert not drop(QUrl("https://example.invalid/test.png"))
    assert not drop(QUrl.fromLocalFile(str(path.with_suffix(".jpg"))))
    path.write_bytes(b"invalid png")
    assert drop(QUrl.fromLocalFile(str(path)))
    qtbot.waitUntil(lambda: not editor._busy)
    assert editor.image is None and "失敗" in editor.notice.text()
    path.write_bytes(cv2.imencode(".png", sample)[1].tobytes())
    assert drop(QUrl.fromLocalFile(str(path)))
    qtbot.waitUntil(lambda: editor.image is not None)
    assert not editor.empty.isVisible() and editor.import_button.isVisible()
    assert np.array_equal(editor.image, sample)
    assert editor.name_hint.isVisible() and editor.package_hint.isVisible()
    assert editor.advance.isEnabled() and path.exists()
    editor.reject()


def test_step_navigation_and_resize(qtbot, sample):
    """完成標記必須依草稿內容決定；換尺寸不應改變頁籤寬度配比或底部操作。"""
    editor = Editor(images=[sample], package="example.profile")
    qtbot.addWidget(editor)
    editor.name.setText("很長的關卡名稱" * 12)
    editor.show()
    for width, height in [(1070, 800), (960, 640), (1440, 900), (960, 640)]:
        editor.resize(width, height)
        qtbot.waitUntil(lambda: editor.steps.width() == editor.tabs.width())
        assert editor.steps.tabRect(3).right() == editor.tabs.width() - 1
        assert editor.advance.geometry().right() < editor.width()
    qtbot.waitUntil(lambda: editor.steps.done[0])
    assert not any(editor.steps.done[1:])
    editor.advance.click()
    assert editor.tabs.currentIndex() == 1
    editor.advance.click()
    assert editor.tabs.currentIndex() == 2
    assert not editor.offset.isVisible()
    editor.project.setChecked(True)
    assert editor.offset.isVisible()
    editor.advance.click()
    assert editor.tabs.currentIndex() == 3
    jump = editor.issue_rows[0][1]
    qtbot.waitUntil(jump.isVisible)
    jump.click()
    assert editor.tabs.currentIndex() in (1, 2)
    assert editor.profile.pages == {}
    editor.reject()


def test_editor_discards_incompatible_frames_and_limits_buffer(qtbot, sample):
    editor = Editor(images=[sample], package="test.game")
    qtbot.addWidget(editor)
    editor.add_frame(sample, "other.package")
    editor.add_frame(sample[:-1], "test.game")
    assert editor.history.count() == 1
    for _ in range(35):
        editor.add_frame(sample, "test.game")
    assert editor.history.count() == 30
    requests = []
    editor.captureRequested.connect(lambda: requests.append(True))
    editor._toggle_burst()
    assert len(requests) == 1
    editor.add_frame(sample, "test.game")
    editor.reject()
    qtbot.wait(250)
    assert len(requests) == 1
    assert not editor._frames


def test_edit_route_and_cancel_keeps_original(qtbot, sample):
    p = Profile("第一關", "test.game", (180, 320))
    p.pages["TURN_READY"] = Page(make_template(sample, (12, 12, 32, 32)))
    p.strategy = Strategy((20, 120), (5, 10, 175, 310), 120, 350, 0)
    editor = Editor(profile=p, images=(sample,))
    qtbot.addWidget(editor)
    editor.show()
    assert not editor.route_panel.isVisible()
    editor.entry.setCurrentIndex(1)
    assert editor.route_panel.isVisible()
    editor.quest.setCurrentIndex(1)
    editor.friend.setChecked(True)
    editor.launch.setCurrentIndex(3)
    editor.results.setValue(2)
    editor.replay.setCurrentIndex(1)
    # 收合進階欄位只隱藏表單，不得清除已確認路徑。
    qtbot.mouseClick(editor.route_toggle, Qt.LeftButton)
    assert not editor.route_panel.isVisible()
    assert editor.profile.route == {
        "QUEST_LIST": ("FRIEND_LIST",),
        "FRIEND_LIST": ("START_READY",),
        "START_READY": ("TURN_READY", "IN_MOTION"),
        "VICTORY": ("RESULT_1",),
        "RESULT_1": ("RESULT_2",),
        "RESULT_2": ("REPLAY_READY",),
        "REPLAY_READY": ("FRIEND_LIST",),
    }
    editor.angle.setValue(35)
    editor.reject()
    assert p.route == {} and p.strategy.angle == 0
    p.demo = True
    with pytest.raises(ValueError, match="示範"):
        Editor(profile=p)


def test_progressive_editor_fields(qtbot, sample):
    # 沒有影像不顯示圖說與辨識結果。策略收合不改變已輸入的種子。
    editor = Editor(package="test.game")
    qtbot.addWidget(editor)
    editor.show()
    assert not editor.history.isVisible() and not editor.feedback.isVisible()
    editor.add_frame(sample, "test.game")
    assert editor.history.isVisible()
    editor.tabs.setCurrentIndex(2)
    assert not editor.seed.isVisible()
    editor.mode.setCurrentIndex(1)
    assert editor.seed.isVisible()
    editor.seed.setValue(76)
    editor.mode.setCurrentIndex(0)
    editor.mode.setCurrentIndex(1)
    assert editor.seed.value() == 76
    editor.reject()


def test_guarded_button_requires_same_team_and_keeps_failed_sample(qtbot, sample, tmp_path):
    # 出擊、隊伍各自取樣。只改隊伍圖案也必須取消原來的點擊提案。
    editor = Editor(images=(sample,), package="test.game")
    qtbot.addWidget(editor)
    editor.name.setText("固定隊伍")
    editor.show()
    editor.tabs.setCurrentIndex(1)
    editor.state.setCurrentIndex(editor.state.findData("START_READY"))
    for box in ((5, 5, 20, 35), (75, 245, 105, 260), (60, 225, 120, 280)):
        editor._mark(box)
        qtbot.waitUntil(lambda: not editor._busy)
    editor.tool.setCurrentIndex(editor.tool.findData("guard"))
    editor._mark((30, 50, 100, 70))
    qtbot.waitUntil(lambda: not editor._busy)
    page = editor.profile.pages["START_READY"]
    assert page.guards[0].search == page.guards[0].box
    assert recognize(sample, editor.profile).target == (90, 252)
    altered = sample.copy()
    altered[50:70, 30:100] = 30
    assert recognize(altered, editor.profile).target is None
    editor.add_frame(altered, "test.game")
    editor._sample(True)
    qtbot.waitUntil(lambda: not editor._busy)
    assert editor.profile.pages["START_READY"].failures
    previous = tmp_path / "不可覆蓋.json"
    previous.write_text("先前版本", encoding="utf-8")
    editor._save(previous)
    qtbot.waitUntil(lambda: not editor._busy)
    assert previous.read_text(encoding="utf-8") == "先前版本"
    editor.reject()
