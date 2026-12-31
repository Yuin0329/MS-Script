"""自製幾何示範圖。完全由程式繪製，不含遊戲素材、真機套件或實機座標。"""

from __future__ import annotations

import math

import cv2
import numpy as np

from .profiles import DEMO_MARK, Page, Profile, make_template
from .strategy import Strategy

SIZE = 420, 720
_ANCHOR = (23, 40, 397, 109)
_TARGET = (97, 599, 323, 653)

# 印刷色表使用 OpenCV 的藍、綠、紅順序。朱紅對應介面的 #ef502e。
_PAPER = (225, 240, 245)
_INK = (32, 29, 28)
_RED = (46, 80, 239)
_BLUE = (148, 59, 45)
_GRID = (191, 203, 205)
_SCENE = {
    "QUEST_LIST": ("MISSIONS", "SELECT", _BLUE),
    "FRIEND_LIST": ("PARTNER", "CHOOSE", _BLUE),
    "START_READY": ("FORMATION", "LAUNCH", _RED),
    "TURN_READY": ("YOUR TURN", "READY", _RED),
    "IN_MOTION": ("IN MOTION", "WAIT", _BLUE),
    "VICTORY": ("VICTORY", "NEXT", _RED),
    "RESULT_1": ("REPORT 01", "CONTINUE", _INK),
    "RESULT_2": ("REPORT 02", "RETURN", _BLUE),
    "REPLAY_READY": ("REPLAY", "AGAIN", _RED),
    "BLOCKED": ("PAUSED", "LOCKED", _INK),
    "UNKNOWN": ("NO SIGNAL", "-----", _INK),
}


def _headline(frame, title, box, color):
    """將粗體逐字緊排到版心。字形全由 OpenCV 產生，離線執行與打包版不依賴系統字型。"""
    x, y, right, bottom = box
    letters = []
    for char in title:
        # 在較大遮罩上裁掉字形留白，再依同一基線縮放，保留細小文字的邊緣。
        glyph = np.zeros((128, 140), dtype=np.uint8)
        if char == " ":
            letters.append(glyph[:99, :32])
            continue
        cv2.putText(glyph, char, (14, 106), cv2.FONT_HERSHEY_DUPLEX, 4, 255, 13, cv2.LINE_AA)
        col, _, width, _ = cv2.boundingRect(glyph)
        letters.append(glyph[15:114, col : col + width + 5])
    # 結算頁的放大數字改用三次插值，避免斜線在原始大小預覽下出現鋸齒。
    method = cv2.INTER_CUBIC if bottom - y > 99 else cv2.INTER_AREA
    mask = cv2.resize(np.hstack(letters), (right - x, bottom - y), interpolation=method)
    ratio = mask.astype(np.float32)[:, :, None] / 255
    patch = frame[y:bottom, x:right]
    patch[:] = patch * (1 - ratio) + np.array(color) * ratio


def render(state: str) -> np.ndarray:
    """一頁一張版畫。頁首、插圖、按鈕分區，避免把插圖或補充文字當作操作憑據。"""
    if state not in _SCENE:
        state = "UNKNOWN"
    title, label, color = _SCENE[state]
    number = tuple(_SCENE).index(state) + 1
    width, height = SIZE
    frame = np.full((height, width, 3), _PAPER, np.uint8)

    def circle(at, radius, shade, weight=-1):
        cv2.circle(frame, at, radius, shade, weight, cv2.LINE_AA)

    def line(a, b, shade, weight=1):
        cv2.line(frame, a, b, shade, weight, cv2.LINE_AA)

    def block(a, b, shade):
        cv2.rectangle(frame, a, b, shade, -1)

    def polygon(points, shade):
        cv2.fillPoly(frame, [np.array(points, np.int32)], shade, cv2.LINE_AA)

    def text(value, at, shade=_INK, right=False):
        font = cv2.FONT_HERSHEY_DUPLEX
        if right:
            at = (at[0] - cv2.getTextSize(value, font, 0.43, 1)[0][0], at[1])
        cv2.putText(frame, value, at, font, 0.43, shade, 1, cv2.LINE_AA)

    def dots(at, radius, shade=_INK):
        # 網點印刷的錯版陰影由規則幾何產生。固定間距讓同頁的每張畫面完全一致。
        x, y = at
        step = 6
        for row in range(-radius, radius + 1, step):
            extent = math.isqrt(radius * radius - row * row)
            for col in range((-extent // step) * step + (row // step % 2) * 3, extent + 1, step):
                if col >= -extent:
                    circle((x + col, y + row), 1, shade)

    def orb(at, radius, shade):
        x, y = at
        offset = max(radius // 6, 5)
        dots((x + offset, y + offset), radius)
        circle(at, radius, shade)
        circle((x - radius // 3, y - radius // 3), max(3, radius // 7), _PAPER)

    # 頁首以編號、粗體標題與細黑線分隔，插圖區可自由變化而不影響辨識。
    block((24, 18), (37, 30), _RED)
    text("ORBIT    /    OFFLINE SERIES", (48, 29))
    text(f"FIG.  {number:02d}", (396, 29), right=True)
    _headline(frame, title, (25, 46, 396, 104), _INK)
    line((24, 120), (396, 120), _INK, 2)

    # 九欄十列的製圖網格，保留上、下邊界供預覽標示。
    for x in range(30, 391, 40):
        line((x, 136), (x, 536), _GRID)
    for y in range(136, 537, 40):
        line((30, y), (390, y), _GRID)
    for x in (30, 390):
        for y in (136, 536):
            line((x - 5, y), (x + 5, y), _INK)
            line((x, y - 5), (x, y + 5), _INK)

    center = 210, 336
    if state in ("TURN_READY", "IN_MOTION"):
        # 小球中心即預覽起點，軌跡只作圖解，實際的手指拖曳線由畫布另外疊加。
        cv2.ellipse(frame, center, (204, 103), -54, 0, 360, _INK, 1, cv2.LINE_AA)
        cv2.ellipse(frame, center, (173, 78), 32, 0, 360, _INK, 1, cv2.LINE_AA)
        dots((138, 259), 85)
        circle((121, 242), 85, _BLUE)
        for i in range(5):
            cv2.ellipse(frame, (121, 242), (84, 11 + 14 * i), -41, 5, 181, _PAPER, 1, cv2.LINE_AA)
        orb((313, 331), 43, _INK)
        orb((82, 400), 21, _BLUE)
        circle((301, 162), 10, _RED)
        if state == "TURN_READY":
            circle((210, 450), 60, _RED, 1)
            orb((210, 450), 42, _RED)
        else:
            for i in range(8):
                circle((210 + i * 8, 450 - i * 26), 10 + i * 3, _RED, 2)
            orb((274, 242), 42, _RED)
    elif state == "VICTORY":
        # 勝利頁以大型放射圖形收尾，和其他頁面的圓形結構有明確差異。
        dots((215, 351), 164, _BLUE)
        rays = []
        for i in range(32):
            a, r = math.pi * i / 16, 174 if i % 2 else 131
            rays.append((round(210 + r * math.cos(a)), round(336 + r * math.sin(a))))
        polygon(rays, _RED)
        circle(center, 103, _INK)
        polygon([(145, 334), (162, 317), (198, 353), (260, 291), (277, 308), (198, 387)], _PAPER)
        circle((65, 164), 15, _BLUE)
        circle((355, 506), 9, _BLUE)
    elif state == "FRIEND_LIST":
        dots((176, 287), 105)
        circle((156, 268), 105, _BLUE)
        orb((265, 395), 102, _RED)
        circle((156, 268), 105, _INK, 1)
        line((123, 268), (189, 268), _PAPER, 14)
        line((156, 235), (156, 301), _PAPER, 14)
    elif state == "QUEST_LIST":
        for i in range(3):
            x = 51 + i * 104
            block((x, 411 - i * 93), (x + 100, 504), _BLUE if i % 2 else _INK)
        orb((154, 237), 59, _RED)
    elif state == "START_READY":
        dots((212, 336), 163)
        for offset, shade in [(0, _BLUE), (125, _RED)]:
            polygon(
                [
                    (54 + offset, 206),
                    (142 + offset, 206),
                    (241 + offset, 336),
                    (142 + offset, 466),
                    (54 + offset, 466),
                    (153 + offset, 336),
                ],
                shade,
            )
    elif state.startswith("RESULT_"):
        dots((196, 300), 129, _BLUE)
        circle((271, 390), 113, _RED)
        _headline(frame, title[-2:], (61, 264, 331, 491), _INK)
    elif state == "REPLAY_READY":
        dots((233, 357), 122)
        cv2.ellipse(frame, center, (129, 129), 0, -43, 228, _BLUE, 43, cv2.LINE_AA)
        polygon([(57, 229), (159, 183), (148, 301)], _BLUE)
        orb(center, 54, _RED)
    else:
        dots(center, 160)
        circle(center, 120, _RED if state == "BLOCKED" else _BLUE)
        block((187, 254), (233, 349), _PAPER)
        circle((210, 391), 23, _PAPER)

    # 操作字樣與頁首各自比對。保留清楚的次要行，以便使用者區分示範和實機。
    line((24, 554), (396, 554), _INK)
    text("MONSTER STRIKE", (24, 576))
    text("420  x  720", (396, 576), right=True)
    block((24, 590), (396, 662), color)
    button_width = min(204, 22 * len(label))
    _headline(frame, label, (210 - button_width // 2, 613, 210 + button_width // 2, 639), _PAPER)
    if state not in ("IN_MOTION", "BLOCKED", "UNKNOWN"):
        line((346, 626), (374, 626), _PAPER, 3)
        line((363, 615), (374, 626), _PAPER, 3)
        line((363, 637), (374, 626), _PAPER, 3)
    for i in range(10):
        block((24 + 13 * i, 684), (32 + 13 * i, 694), _RED if i == number - 1 else _INK)
    text("SYNTHETIC    /    NO DEVICE", (396, 695), right=True)
    frame[0, : len(DEMO_MARK)] = DEMO_MARK
    return frame


def demo_profile() -> Profile:
    """與實機共用同一組範本與策略 API，示範資料永久保留 demo 來源。"""
    profile = Profile(
        name="軌道練習場",
        package="demo.offline",
        size=SIZE,
        demo=True,
        strategy=Strategy((210, 450), (34, 134, 386, 558), 132, 350, -72),
        route={
            "QUEST_LIST": ("FRIEND_LIST",),
            "FRIEND_LIST": ("START_READY",),
            "START_READY": ("TURN_READY", "IN_MOTION"),
            "VICTORY": ("RESULT_1",),
            "RESULT_1": ("REPLAY_READY",),
            "REPLAY_READY": ("FRIEND_LIST",),
        },
        revision="demo-v2",
    )
    for state in _SCENE:
        if state == "UNKNOWN":
            continue
        image = render(state)
        page = Page(make_template(image, _ANCHOR, demo=True))
        if state not in ("IN_MOTION", "BLOCKED"):
            page.targets.append(make_template(image, _TARGET, demo=True))
            if state != "TURN_READY":
                page.allowed = (60, 596, 360, 660)
        profile.pages[state] = page
    return profile
