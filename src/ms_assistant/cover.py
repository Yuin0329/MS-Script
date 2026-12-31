"""首頁軌道圖版。圖號和目錄連動，畫面由可縮放的原創幾何圖形組成。"""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .style import colors


class Cover(QWidget):
    """插畫僅供目錄與空白預覽使用，與視覺辨識管線完全分離。"""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(190, 185)
        self.number = 1
        self.setAccessibleName("彈珠與手指軌跡的向量圖版")

    def select(self, number):
        if self.number != number:
            self.number = number
            self.update()

    def paintEvent(self, event):
        c = colors(self)
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()
            paper, ink, marble = QColor(c.surface), QColor(c.text), QColor(c.illustration)
            p.fillRect(self.rect(), paper)
            # 線條維持邏輯像素。格線以版心為基準，縮窄時保留圖號及主球。
            pitch = max(38, round(min(w, h) / 10))
            p.setPen(QPen(QColor(c.rule), 0.8))
            for x in range(w // 2 % pitch, w, pitch):
                p.drawLine(x, 0, x, h)
            for y in range(h // 2 % pitch, h, pitch):
                p.drawLine(0, y, w, y)
            inset = round(min(w, h) * 0.042)
            p.setPen(QPen(QColor(c.muted), 1))
            for x in (inset, w - inset):
                for y in (inset, h - inset):
                    p.drawLine(x - 5, y, x + 5, y)
                    p.drawLine(x, y - 5, x, y + 5)
            p.save()
            scale = min(w, h) / 500
            p.translate(w / 2, h / 2)
            p.scale(scale, scale)
            p.translate(-250, -250)
            center = QPointF(207, 284)
            p.setPen(QPen(QColor(c.controlBorder), 0.9))
            for radius in (177, 200):
                p.drawEllipse(center, radius, radius)
            # 外軌在左上保留圖號的空間，各種圖版比例都不讓軌道穿過文字。
            p.drawArc(QRectF(center.x() - 266, center.y() - 266, 532, 532), 180 * 16, 271 * 16)
            p.setBrush(ink)
            p.setPen(Qt.PenStyle.NoPen)
            moon = QPointF(395, 96)
            p.drawEllipse(moon, 38, 38)
            p.save()
            p.translate(moon)
            p.rotate(16)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(paper, 1.05))
            for r in range(5, 36, 7):
                p.drawEllipse(QPointF(), r, 35)
            p.restore()
            # 網點只落在球體邊緣。暗版用較輕的亮度，保留紙張質地。
            p.setBrush(QColor(c.controlBorder))
            for y in range(-144, 145, 9):
                for x in range(-144, 145, 9):
                    if x * x + y * y < 144 * 144 and (x + 34) ** 2 + (y + 18) ** 2 > 154**2:
                        p.drawEllipse(center + QPointF(34 + x, 18 + y), 1.3, 1.3)
            p.setBrush(marble)
            p.drawEllipse(center, 147, 147)
            p.save()
            p.translate(center)
            p.rotate(-37)
            p.setBrush(Qt.BrushStyle.NoBrush)
            # 淺版留紙白細線，深版以墨綠線襯出淺色方向箭頭，減少密集亮紋。
            p.setPen(QPen(QColor(c.onPrimary), 1.2))
            for r in range(11, 147, 15):
                p.drawEllipse(QPointF(), 146, r)
            p.restore()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink)
            p.drawEllipse(center, 6, 6)
            p.save()
            p.translate(center)
            p.rotate(-45)
            p.setPen(QPen(ink, 2.7))
            p.drawLine(0, 0, 202, 0)
            for side in (-1, 1):
                p.drawLine(202, 0, 189, side * 10)
            p.restore()
            # 軌道遠端的小型定位星保留舊版記號，去掉高飽和實心星芒。
            p.setPen(QPen(QColor(c.muted), 1.2))
            for i in range(4):
                angle = i * math.pi / 4
                distance = 12 if i % 2 else 18
                delta = QPointF(math.cos(angle) * distance, math.sin(angle) * distance)
                star = QPointF(446, 448)
                p.drawLine(star - delta, star + delta)
            p.restore()
            font = QFont("Georgia")
            font.setItalic(True)
            font.setPixelSize(max(16, round(min(w, h) * 0.068)))
            p.setFont(font)
            p.setPen(ink)
            p.drawText(QPointF(inset * 1.65, inset * 3.15), f"Fig. {self.number:02d}")
        finally:
            p.end()
