"""等比預覽、辨識結果與校準標記。所有介面事件僅傳遞原圖座標。"""

from __future__ import annotations

from math import cos, hypot, radians, sin
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .strategy import Gesture, Point, Rect, to_image
from .style import OVERLAY, colors

if TYPE_CHECKING:
    import numpy as np

    from .vision import Recognition


class Canvas(QWidget):
    """首頁與校準精靈共用。預設唯讀，精靈才啟用框選及取點。"""

    marked = Signal(object)
    cursorMoved = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(190, 210)
        self.setMouseTracking(True)
        self._image = QImage()
        self._empty_message = "請擷取或匯入 PNG"
        self.recognition: Recognition | None = None
        self.gesture: Gesture | None = None
        self.projection: float | None = None
        self.focus_state: str | None = None
        self.marks: list[tuple[Rect, str]] = []
        self.pin: Point | None = None
        self._mode = ""
        self._origin: Point | None = None
        self._cursor: Point | None = None
        self.setAccessibleName("原圖預覽與辨識標記")

    def set_empty_message(self, message: str):
        """清空提示時只保留紙面四角，留出可放置匯入按鈕的中央區。"""
        self._empty_message = message
        self.update()

    def show_frame(self, image: np.ndarray | None, recognition=None, gesture=None):
        """複製影像，避免工作執行緒釋放或重用記憶體後畫面錯亂。"""
        if image is None:
            self._image = QImage()
        else:
            h, w = image.shape[:2]
            self._image = QImage(image.data, w, h, image.strides[0], QImage.Format.Format_BGR888).copy()
        self._origin = self._cursor = None
        self.recognition, self.gesture = recognition, gesture
        self.update()

    def select_tool(self, mode: str):
        """空字串停用編輯，point 指定起點，rect 框選區域。"""
        self._mode = mode
        self._origin = self._cursor = None
        self.setCursor(Qt.CursorShape.CrossCursor if mode else Qt.CursorShape.ArrowCursor)
        self.update()

    def image_point(self, pos: QPointF) -> Point | None:
        # QPainter 與滑鼠事件都使用 Qt 邏輯像素，不另乘螢幕縮放倍率。
        if self._image.isNull():
            return None
        return to_image(
            (pos.x(), pos.y()),
            (self._image.width(), self._image.height()),
            (self.width(), self.height()),
        )

    def mousePressEvent(self, event):
        if self._mode and event.button() == Qt.MouseButton.LeftButton:
            self._origin = self._cursor = self.image_point(event.position())
            self.update()

    def mouseMoveEvent(self, event):
        self._cursor = self.image_point(event.position())
        self.cursorMoved.emit(self._cursor)
        if self._mode:
            self.update()

    def leaveEvent(self, event):
        self._cursor = None
        self.cursorMoved.emit(None)
        self.update()

    def _box(self) -> Rect:
        # 兩個滑鼠位置都是像素，轉成右、下邊界不含的矩形。
        x0, y0 = self._origin
        x1, y1 = self._cursor
        return min(x0, x1), min(y0, y1), max(x0, x1) + 1, max(y0, y1) + 1

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._cursor = self.image_point(event.position())
        if self._origin is not None and self._cursor is not None:
            self.marked.emit(self._cursor if self._mode == "point" else self._box())
        self._origin = None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            self._paint(painter)
        finally:
            painter.end()

    def _paint(self, p: QPainter):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # 紙色與文字跟隨目前主題。圖版保持直角，留白不納入影像座標。
        palette = self.palette()
        p.fillRect(self.rect(), palette.color(QPalette.ColorRole.AlternateBase))
        if self._image.isNull():
            self._empty_plate(p, palette)
            return

        w, h = self._image.width(), self._image.height()
        s = min(self.width() / w, self.height() / h)
        ox, oy = (self.width() - w * s) / 2, (self.height() - h * s) / 2
        target = QRectF(ox, oy, w * s, h * s)
        p.drawImage(target, self._image)
        p.setClipRect(target)
        p.setBrush(Qt.BrushStyle.NoBrush)

        def point(xy):
            return QPointF(ox + s * xy[0], oy + s * xy[1])

        def frame(rect: Rect) -> QRectF:
            return QRectF(point(rect[:2]), point(rect[2:]))

        def outline(box: Rect | None, role: str, dashed=False):
            if box is None:
                return
            # 深色襯線搭配亮色細線；Qt 自訂虛線以筆寬為單位，兩層需對準。
            width = 1.55 if dashed else 2
            for pen in _pens(role, width, dashed):
                p.setPen(pen)
                p.drawRect(frame(box))

        result = self.recognition
        focus = self.focus_state or (result.state if result else None)
        target_point = result.target if result and result.state == focus else None
        # 短距離手勢、多個特徵互相重疊時，也讓使用者看得見原始中心像素。
        keep = [point(at) for at in (target_point, self.pin) if at is not None]
        if self.gesture:
            keep.append(point(self.gesture.start))
        if keep:
            mask = QPainterPath()
            mask.addRect(target)
            for center in keep:
                hole = QPainterPath()
                hole.addEllipse(center, 4, 4)
                mask = mask.subtracted(hole)
            p.setClipPath(mask)

        for box, role in self.marks:
            outline(box, role, True)
        if result is not None:
            # 只顯示當前頁，避免其他頁面候選覆蓋已有樣本。
            for hit in result.hits:
                if hit.state != focus:
                    continue
                outline(hit.search, "search", True)
                outline(hit.second_box, "second", True)
                outline(hit.box, "hit" if hit.passed else "failed")

        def reticle(at, role):
            # 空心套準圈刻出位置，取消舊版遮住按鈕文字的實心圓點。
            center = point(at)
            for pen in _pens(role, 2):
                p.setPen(pen)
                if role == "target":
                    # 四段弧線避開了橫向文字，中央十字不著墨。
                    circle = _keep_clear(center, 11)
                    for angle in range(15, 360, 90):
                        p.drawArc(circle, angle * 16, 60 * 16)
                else:
                    p.drawEllipse(center, 7.5, 7.5)

        if target_point is not None:
            reticle(target_point, "target")
        if self.pin is not None and (self.gesture is None or self.pin != self.gesture.start):
            reticle(self.pin, "allowed")

        labels = []
        if self.gesture is not None:
            g = self.gesture
            origin = point(g.start)
            if self.projection is not None:
                theta = radians(g.angle + self.projection)
                x, y = g.start
                length = min(w, h) * 0.2
                estimate = point((x + length * cos(theta), y + length * sin(theta)))
                _arrow(p, origin, estimate, "allowed", True)
                labels.append((estimate, "彈射預估", "allowed"))
            end = point(g.end)
            _arrow(p, origin, end, "hit", False)
            reticle(g.start, "hit")
            # 先排真正的拖曳方向，彈射預估可讓位到下一個空白區。
            labels.insert(0, (end, "手指拖曳", "hit"))

        if self._origin is not None and self._cursor is not None and self._mode == "rect":
            outline(self._box(), "front")

        # 註記可放在圖版留白，但不移動原圖，滑鼠和截圖依舊只用原有換算式。
        p.setClipping(False)
        reserved = [_keep_clear(center, 13) for center in keep]
        reserved.extend(_keep_clear(tip, 11) for tip, _, _ in labels)
        if labels:
            # 避開箭桿及可核對的目標中心，接近邊界時仍保留可判讀的方向。
            if result:
                reserved.extend(
                    _keep_clear(frame(hit.box).center(), 12) for hit in result.hits if hit.state == focus
                )
            for tip, _, _ in labels:
                reserved.extend(
                    _keep_clear(origin + (tip - origin) * f, 6) for f in (0.25, 0.5, 0.75, 0.92)
                )
            font = p.font()
            font.setPixelSize(13)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            for tip, title, role in labels:
                width = p.fontMetrics().horizontalAdvance(title) + 14
                height = p.fontMetrics().height() + 8
                note = _label_rect(QRectF(self.rect()), target, tip, width, height, reserved)
                if note is None:
                    continue
                if note.intersects(target):
                    p.fillRect(note, QColor(OVERLAY["back"]))
                    p.setPen(QPen(QColor(OVERLAY[role]), 1))
                    p.drawRect(note)
                    p.setPen(QColor(OVERLAY["front"]))
                else:
                    # 邊欄圖說沿用紙面墨色，實線為手指方向、虛線為估計。
                    ink = QColor(colors().primary if role == "hit" else colors().muted)
                    pen = QPen(ink, 1.25)
                    if role == "allowed":
                        pen.setDashPattern([4.8, 3.2])
                    p.setPen(pen)
                    p.drawLine(note.bottomLeft() + QPointF(7, 0), note.bottomRight() - QPointF(7, 0))
                p.drawText(note, Qt.AlignmentFlag.AlignCenter, title)
                reserved.append(note.adjusted(-4, -4, 4, 4))

        if self._mode and self._cursor is not None and min(w, h) > 8:
            # 放大鏡只取原圖像素，選一個不擋住滑鼠、起點和標籤的角落。
            x, y = self._cursor
            side = min(132.0, self.width() * 0.36, self.height() * 0.36)
            source = min(44, w, h)
            left = min(max(0, x - source // 2), w - source)
            top = min(max(0, y - source // 2), h - source)
            candidates = [10.0, self.width() - side - 10]
            if x < w / 2:
                candidates.reverse()
            reserved.append(_keep_clear(point(self._cursor), 12))
            corners = [
                QRectF(xx, yy, side, side)
                for yy in (10.0, self.height() - side - 10)
                for xx in candidates
            ]
            lens = next(
                (r for r in corners if not any(r.intersects(area) for area in reserved)),
                None,
            )
            if lens is None:
                return
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawImage(lens, self._image, QRectF(left, top, source, source))
            p.setPen(QPen(palette.color(QPalette.ColorRole.WindowText), 1))
            p.drawRect(lens)
            cx = lens.left() + (x - left + 0.5) * side / source
            cy = lens.top() + (y - top + 0.5) * side / source
            center = QPointF(cx, cy)
            for pen in _pens("front", 1.25):
                p.setPen(pen)
                for v in (QPointF(1, 0), QPointF(0, 1)):
                    # 中間留三個單位供精準辨讀，十字線不覆蓋取樣點。
                    for direction in (-1, 1):
                        p.drawLine(center + v * (direction * 2), center + v * (direction * 9))

    def _empty_plate(self, p: QPainter, palette: QPalette):
        """空白圖版僅顯示裁切記號與提示，避免誤以為已取得可辨識的畫面。"""
        x, y = self.width() / 2, self.height() / 2
        ink = palette.color(QPalette.ColorRole.WindowText)
        guide = QColor(ink)
        guide.setAlpha(105)
        p.setPen(QPen(guide, 1))
        for dx in (-1, 1):
            for dy in (-1, 1):
                corner = QPointF(x + dx * (x - 18), y + dy * (y - 18))
                p.drawLine(corner, corner - QPointF(dx * 14, 0))
                p.drawLine(corner, corner - QPointF(0, dy * 14))
        if not self._empty_message:
            return
        # 十字與圓心作為印刷套準記號，不會進入截圖、樣本或觸控規劃。
        p.setPen(QPen(palette.color(QPalette.ColorRole.Highlight), 1.5))
        p.drawEllipse(QPointF(x, y - 18), 13, 13)
        p.drawLine(QPointF(x - 19, y - 18), QPointF(x + 19, y - 18))
        p.drawLine(QPointF(x, y - 37), QPointF(x, y + 1))
        p.setPen(ink)
        p.drawText(
            QRectF(0, y + 13, self.width(), 28), Qt.AlignmentFlag.AlignCenter, self._empty_message
        )


def _pens(role: str, width: float, dashed: bool = False):
    """原圖可明可暗，先畫墨邊再用淺色區分標記；保留直接指定色碼的標記介面。"""
    for tint, weight in ((OVERLAY["back"], width + 1.8), (OVERLAY.get(role, role), width)):
        pen = QPen(QColor(tint), weight)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        if dashed:
            pen.setDashPattern([6 / weight, 4 / weight])
        yield pen


def _arrow(p: QPainter, start: QPointF, end: QPointF, role: str, dashed: bool):
    """箭桿避開起點，箭頭以邏輯像素繪製，縮小原圖時仍有足夠線寬。"""
    distance = hypot(end.x() - start.x(), end.y() - start.y())
    if not distance:
        return
    unit = (end - start) / distance
    neck = end - unit * min(distance * 0.4, 9)
    wing = QPointF(-unit.y(), unit.x()) * min(distance * 0.2, 5)
    head = QPolygonF([neck + wing, end, neck - wing])
    if distance > 8:
        for pen in _pens(role, 2.5, dashed):
            p.setPen(pen)
            p.drawLine(start + unit * 8, end)
    for pen in _pens(role, 2.5):
        p.setPen(pen)
        p.drawPolyline(head)


def _keep_clear(center: QPointF, radius: int) -> QRectF:
    """中心周圍預留空間，文字與放大鏡不應覆蓋此範圍。"""
    return QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2)


def _label_rect(
    canvas: QRectF, image: QRectF, tip: QPointF, width: int, height: int, reserved: list[QRectF]
) -> QRectF | None:
    """圖側有足夠留白時在邊欄標示，否則依序在箭頭四周尋找放得下的位置。"""
    # 文字本身已有 7 px 內距。一般寬度的直式預覽也能把圖說留在原圖外。
    safe = canvas.adjusted(2, 5, -2, -5)
    y = max(safe.top(), min(safe.bottom() - height, tip.y() - height / 2))
    gutters = [image.left() - width - 2, image.right() + 2]
    offsets = [tip.x() - width - 14, tip.x() + 14]
    if tip.x() >= image.center().x():
        gutters.reverse()
        offsets.reverse()
    # 同一側的手指方向和彈射預估需分開，水平空間不足時考慮上下方。
    candidates = [QRectF(x, y, width, height) for x in gutters + offsets]
    x = max(safe.left(), min(safe.right() - width, tip.x() - width / 2))
    candidates.extend(QRectF(x, v, width, height) for v in (tip.y() - height - 14, tip.y() + 14))
    for rect in candidates:
        if safe.contains(rect) and not any(rect.intersects(area) for area in reserved):
            return rect
    # 極窄畫布或箭頭位於角落時，選最近的可用位置，避免圖說跳到對角。
    other = (
        QRectF(left, top, width, height)
        for left in (safe.left(), x, safe.right() - width)
        for top in range(int(safe.top()), int(safe.bottom() - height) + 1, height + 4)
    )
    return min(
        (box for box in other if not any(box.intersects(area) for area in reserved)),
        key=lambda box: (box.center() - tip).manhattanLength(),
        default=None,
    )
