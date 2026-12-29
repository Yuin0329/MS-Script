"""離線首頁的向量插圖。單純繪製幾何示意，不加入校準或畫面來源。"""

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget


class Cover(QWidget):
    """保留印刷圖版的裁切與半色調。只在尺寸或配色改變時重繪。"""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(220, 210)
        self.setAccessibleName("離線封面插畫，兩顆彈珠與拖曳軌跡")

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()
            # 主視覺以 500 單位的方形設計，四邊向外延伸到任意畫布。
            scale = min(w, h) / 500
            dark = self.palette().window().color().lightness() < 128
            paper = QColor("#30312f" if dark else "#e9e6dc")
            ink = QColor("#ece8de" if dark else "#232521")
            ember = QColor("#f25730" if dark else "#ed4b24")
            guide = QColor("#555550" if dark else "#cbc9bf")
            p.fillRect(self.rect(), paper)
            p.translate(w / 2, h / 2)
            p.scale(scale, scale)
            p.translate(-250, -250)
            edge_x, edge_y = (500 - w / scale) / 2, (500 - h / scale) / 2
            p.setPen(QPen(guide, 0.7))
            for n in range(-350, 901, 40):
                p.drawLine(n, -500, n, 1000)
                p.drawLine(-500, n, 1000, n)
            # 細線圓弧、準星及軌跡方向均為插畫，實際拖曳只由 Canvas 顯示。
            center = QPointF(186, 292)
            p.setPen(QPen(ink, 0.8))
            for r in (195, 218, 310):
                p.drawEllipse(center, r, r)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink)
            p.drawEllipse(QPointF(389, 99), 48, 48)
            p.setPen(QPen(paper, 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for r in range(4, 42, 5):
                p.drawEllipse(QPointF(389, 99), r, 40)
            # 下層網點球。以印刷密度漸變模擬落影，圖案完全由本機幾何運算產生。
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink)
            for y in range(-150, 151, 6):
                for x in range(-150, 151, 6):
                    if x * x + y * y <= 150 * 150:
                        r = 1.7 - (x + y) / 240
                        p.drawEllipse(QPointF(240 + x, 325 + y), r, r)
            p.setBrush(ember)
            p.drawEllipse(center, 152, 152)
            p.save()
            p.translate(center)
            p.rotate(-38)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#fff3dc"), 1.2))
            for r in range(9, 152, 13):
                p.drawEllipse(QPointF(), 151, r)
            p.restore()
            p.setBrush(ink)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(center, 9, 9)
            p.setBrush(paper)
            p.drawEllipse(center, 3, 3)
            p.save()
            p.translate(center)
            p.rotate(-43.5)
            p.setPen(QPen(ink, 2.6))
            p.drawLine(9, 0, 206, 0)
            p.setBrush(ink)
            p.drawPolygon(
                QPolygonF([QPointF(215, 0), QPointF(194, -8), QPointF(199, 0), QPointF(194, 8)])
            )
            p.restore()
            # 版面角標對齊外緣，維持與主工作台相同的欄寬。
            p.setPen(QPen(ink, 1.3))
            for x, y in (
                (edge_x + 20, edge_y + 20),
                (480 - edge_x, edge_y + 20),
                (edge_x + 20, 480 - edge_y),
                (480 - edge_x, 480 - edge_y),
            ):
                p.drawLine(QPointF(x - 6, y), QPointF(x + 6, y))
                p.drawLine(QPointF(x, y - 6), QPointF(x, y + 6))
            font = QFont("Georgia")
            font.setItalic(True)
            font.setPixelSize(51)
            p.setFont(font)
            p.drawText(QPointF(edge_x + 34, edge_y + 73), "Fig. 01")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ember)
            mark = QPainterPath()
            for n in range(32):
                radius = 28 if n % 2 == 0 else 14
                angle = n * math.pi / 16
                pt = QPointF(
                    436 - edge_x + radius * math.sin(angle), 431 - edge_y + radius * math.cos(angle)
                )
                mark.lineTo(pt) if n else mark.moveTo(pt)
            p.drawPath(mark)
        finally:
            p.end()
