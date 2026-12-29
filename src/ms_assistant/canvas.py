"""等比預覽、辨識結果與校準標記。所有介面事件僅傳遞原圖座標。"""

from __future__ import annotations

from math import atan2, cos, radians, sin
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .strategy import Gesture, Point, Rect, to_image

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

        def outline(box, color, dashed=False):
            if box is None:
                return
            # 先畫窄墨邊，再畫彩線。虛線單位與筆寬成比例，需換算以保持兩層對齊。
            boundary = QRectF(point(box[:2]), point(box[2:]))
            width = 1.6 if dashed else 2.2
            for ink, weight in ((QColor(16, 17, 16, 190), width + 1.8), (QColor(color), width)):
                pen = QPen(ink, weight)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                if dashed:
                    pen.setDashPattern([6 / weight, 4 / weight])
                p.setPen(pen)
                p.drawRect(boundary)

        def dot(at, color):
            center = point(at)
            p.setPen(QPen(QColor("#101928"), 4))
            p.drawEllipse(center, 8, 8)
            p.setPen(QPen(QColor(color), 2))
            p.drawEllipse(center, 8, 8)
            p.drawEllipse(center, 2, 2)

        def arrow(start, end, color, label, dashed=False):
            # 線寬與文字固定為介面單位，避免高解析原圖的箭頭縮小到無法辨讀。
            a, b = point(start), point(end)
            theta = atan2(b.y() - a.y(), b.x() - a.x())
            for ink, weight in ((QColor(20, 21, 20, 200), 5), (QColor(color), 3)):
                pen = QPen(ink, weight)
                if dashed:
                    pen.setDashPattern([9 / weight, 7 / weight])
                p.setPen(pen)
                p.drawLine(a, b)
            p.setBrush(QColor(color))
            p.setPen(QPen(QColor("#191b18"), 1))
            p.drawPolygon(
                QPolygonF(
                    [b] + [b - QPointF(10 * cos(theta + t), 10 * sin(theta + t)) for t in (-0.48, 0.48)]
                )
            )
            tw = p.fontMetrics().horizontalAdvance(label) + 14
            th = p.fontMetrics().height() + 6
            left = max(ox, min(target.right() - tw, b.x() + 9))
            top = max(oy, min(target.bottom() - th, b.y() - th - 8))
            badge = QRectF(left, top, tw, th)
            p.setBrush(QColor("#fcf9ee"))
            p.drawRect(badge)
            p.fillRect(QRectF(left + 1, top + 1, 3, th - 2), QColor(color))
            p.setPen(QColor("#191b18"))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, label)
            p.setBrush(Qt.BrushStyle.NoBrush)

        for box, color in self.marks:
            outline(box, color, True)
        result = self.recognition
        if result is not None:
            # 只顯示當前頁，避免數十個無關候選遮住舊截圖。
            focus = self.focus_state or result.state
            for hit in result.hits:
                if hit.state != focus:
                    continue
                outline(hit.search, "#87bfff", True)
                outline(hit.second_box, "#ffb65d", True)
                outline(hit.box, "#41e3be" if hit.passed else "#ff748e")
            if result.target is not None and result.state == focus:
                dot(result.target, "#fff16d")
        if self.pin is not None:
            dot(self.pin, "#e3bcff")
        if self.gesture is not None:
            g = self.gesture
            if self.projection is not None:
                theta = radians(g.angle + self.projection)
                x, y = g.start
                length = min(w, h) * 0.2
                arrow(
                    g.start,
                    (x + length * cos(theta), y + length * sin(theta)),
                    "#e3bcff",
                    "彈射預估",
                    True,
                )
            arrow(g.start, g.end, "#41e3be", "手指拖曳")
            dot(g.start, "#41e3be")
        if self._origin is not None and self._cursor is not None and self._mode == "rect":
            outline(self._box(), "#ffffff")
        if self._mode and self._cursor is not None and min(w, h) > 8:
            # 直接從原圖取樣，方便避開倒數字樣及發光邊緣。放大鏡不參與座標換算。
            p.setClipping(False)
            x, y = self._cursor
            side = min(132.0, self.width() * 0.36, self.height() * 0.36)
            source = min(44, w, h)
            left = min(max(0, x - source // 2), w - source)
            top = min(max(0, y - source // 2), h - source)
            offset = 10 if x >= w / 2 else self.width() - side - 10
            lens = QRectF(offset, 10, side, side)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawImage(lens, self._image, QRectF(left, top, source, source))
            p.setPen(QPen(palette.color(QPalette.ColorRole.WindowText), 2))
            p.drawRect(lens)
            cx = offset + (x - left + 0.5) * side / source
            cy = 10 + (y - top + 0.5) * side / source
            for color, width in (("#03101f", 3), ("#ffffff", 1)):
                p.setPen(QPen(QColor(color), width))
                p.drawLine(QPointF(cx - 7, cy), QPointF(cx + 7, cy))
                p.drawLine(QPointF(cx, cy - 7), QPointF(cx, cy + 7))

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
        # 十字與圓心作為印刷套準記號，不會進入截圖、樣本或觸控規劃。
        p.setPen(QPen(palette.color(QPalette.ColorRole.Highlight), 1.5))
        p.drawEllipse(QPointF(x, y - 18), 13, 13)
        p.drawLine(QPointF(x - 19, y - 18), QPointF(x + 19, y - 18))
        p.drawLine(QPointF(x, y - 37), QPointF(x, y + 1))
        p.setPen(ink)
        p.drawText(QRectF(0, y + 13, self.width(), 28), Qt.AlignmentFlag.AlignCenter, "請擷取或匯入 PNG")
