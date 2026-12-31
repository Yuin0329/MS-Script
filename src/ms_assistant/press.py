"""版面共用的圖記、目錄和單行文字。所有尺寸均為 Qt 邏輯像素。"""

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QSizePolicy, QWidget

from .style import colors


def symbol(part, ink):
    """單色線性圖示，讓系統缺少符號字型時仍具有相同外觀。"""
    pix = QPixmap(72, 72)
    pix.fill(Qt.GlobalColor.transparent)
    pix.setDevicePixelRatio(3)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(
        QPen(
            QColor(ink), 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
        )
    )
    center = QPointF(12, 12)
    if part == "history":
        p.drawEllipse(center, 9, 9)
        p.drawLine(12, 7, 12, 12)
        p.drawLine(12, 12, 16, 14)
    elif part == "moon":
        curve = QPainterPath(QPointF(10, 3))
        curve.cubicTo(0, 6, 0, 20, 12, 21)
        curve.cubicTo(17, 21, 20, 18, 21, 14)
        curve.cubicTo(14, 17, 7, 11, 10, 3)
        p.drawPath(curve)
    elif part == "sun":
        p.drawEllipse(center, 4.5, 4.5)
        p.translate(center)
        for _ in range(8):
            p.drawLine(0, 8, 0, 10)
            p.rotate(45)
    elif part == "add":
        p.drawLine(4, 12, 20, 12)
        p.drawLine(12, 4, 12, 20)
    elif part == "offline":
        p.drawEllipse(center, 6, 6)
        p.drawLine(5, 19, 19, 5)
    elif part == "observe":
        p.drawEllipse(center, 9, 6)
        p.drawEllipse(center, 2.5, 2.5)
    elif part == "alert":
        p.drawPolygon(QPolygonF([QPointF(12, 2), QPointF(22, 20), QPointF(2, 20)]))
        p.drawLine(12, 9, 12, 13)
        p.drawPoint(12, 16)
    else:
        p.setBrush(QColor(ink))
        p.setPen(Qt.PenStyle.NoPen)
        if part == "pause":
            for x in (6, 14):
                p.drawRect(x, 4, 4, 16)
        elif part == "stop":
            p.drawRect(5, 5, 14, 14)
        elif part in ("play", "step"):
            p.drawPolygon(QPolygonF([QPointF(5, 4), QPointF(18, 12), QPointF(5, 20)]))
            if part == "step":
                p.drawRect(18, 4, 2, 16)
    p.end()
    return pix


def decorate(button, part, ink):
    """只有主題或操作改變才建立圖示，不在每張辨識畫面重畫。"""
    key = part + ink
    if button.property("symbol") == key:
        return
    button.setProperty("symbol", key)
    button.setIconSize(QSize(18, 18))
    button.setIcon(QIcon(symbol(part, ink)))


class Progress(QWidget):
    """僅呈現已確認的通關比例，達標前不預測剩餘時間。"""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(3)
        self.fraction = 0

    def report(self, wins, limit):
        self.fraction = min(1, wins / limit)
        self.setAccessibleName(f"已完成 {wins} 場，上限 {limit} 場")
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        c = colors(self)
        p.fillRect(self.rect(), QColor(c.rule))
        p.fillRect(QRectF(0, 0, self.width() * self.fraction, 3), QColor(c.primary))
        p.end()


class Bearing(QWidget):
    """依 Android 原圖的正角方向顯示手指向量，和預覽箭頭使用同一筆手勢。"""

    def __init__(self):
        super().__init__()
        self.setFixedSize(50, 50)
        self.degrees = 0
        self.setToolTip("手指移動方向，向右為 0°，順時針為正。")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = colors(self)
        p.translate(25, 25)
        p.setPen(QPen(QColor(c.controlBorder), 1))
        p.drawEllipse(QPointF(), 19, 19)
        for _ in range(4):
            p.drawLine(17, 0, 22, 0)
            p.rotate(90)
        p.rotate(self.degrees)
        p.setPen(QPen(QColor(c.primary), 2))
        p.drawLine(-9, 0, 14, 0)
        p.drawLine(14, 0, 8, 5)
        p.drawLine(14, 0, 8, -5)
        p.end()


class Clip(QLabel):
    """保留完整的無障礙文字與工具提示，長關卡名稱不會撐開預覽。"""

    def __init__(self, role=""):
        super().__init__()
        self.setObjectName(role)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().windowText().color())
        content = self.contentsRect()
        short = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, content.width())
        painter.drawText(content, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, short)
        painter.end()


class Entry(QPushButton):
    """整列使用原生按鈕的啟用與焦點行為。只讓箭頭平移，不重排標題。"""

    highlighted = Signal(int)
    departed = Signal()

    def __init__(self, index, title, callback):
        super().__init__(title)
        self.index = index
        self.current = index == 1
        self.setObjectName("entry")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(60)
        self.setMaximumHeight(108)
        self.clicked.connect(callback)
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(140)
        self.motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.motion.valueChanged.connect(lambda value: self.update())

    def sizeHint(self):
        return QSize(274, 86)

    def set_current(self, active):
        if self.current == active:
            return
        self.motion.stop()
        # 快速掠過後折返時從當下位置起步，保留游標的連續回饋。
        start = self.motion.currentValue()
        self.motion.setStartValue(float(self.current) if start is None else start)
        self.motion.setEndValue(1.0 if active else 0.0)
        self.current = active
        self.motion.start()
        self.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        if self.isEnabled():
            self.highlighted.emit(self.index)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.highlighted.emit(self.index)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.departed.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            if not event.isAutoRepeat():
                self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        c = colors(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        ink = c.primary if self.current else c.text
        if not self.isEnabled():
            ink = c.muted
        if self.isDown():
            p.fillRect(self.rect(), QColor(c.wash))
        p.setPen(QPen(QColor(c.primary if self.current else c.rule), 1))
        p.drawLine(0, h - 1, w, h - 1)
        if self.hasFocus():
            p.setPen(QPen(QColor(c.primary), 2))
            p.drawRect(self.rect().adjusted(1, 1, -1, -1))
        p.setPen(QColor(c.primary if self.current else c.muted))
        number = QFont("Georgia")
        number.setPixelSize(19)
        number.setItalic(True)
        p.setFont(number)
        p.drawText(QRectF(8, 0, 36, h), Qt.AlignmentFlag.AlignVCenter, f"{self.index:02d}")
        title = QFont(QApplication.instance().property("serif"))
        title.setPixelSize(26 if w >= 335 else 23)
        title.setWeight(QFont.Weight.Bold)
        title.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1)
        p.setFont(title)
        p.setPen(QColor(ink))
        p.drawText(QRectF(52, 0, w - 95, h), Qt.AlignmentFlag.AlignVCenter, self.text())
        p.setPen(QPen(QColor(ink), 1.8))
        offset = (
            self.motion.currentValue() if self.motion.currentValue() is not None else float(self.current)
        )
        tip = QPointF(w - 17 + 4 * offset, h / 2 - 6 - 3 * offset)
        for point in (QPointF(-15, 15), QPointF(-14, 0), QPointF(0, 14)):
            p.drawLine(tip, tip + point)
        p.end()
