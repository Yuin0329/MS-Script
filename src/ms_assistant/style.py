"""紙本編輯風格。字型與線寬用 Qt 邏輯像素，深淺模式共用版面層級。"""

import os
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QDoubleSpinBox, QSpinBox, QStyle, QStyleOptionSpinBox


class _Marks:
    """Qt Fusion 自訂配色後可能略過微調按鈕圖案，依原生可點擊範圍補畫加減號。"""

    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        painter = QPainter(self)
        color = self.palette().windowText().color()
        if not self.isEnabled():
            color.setAlpha(95)
        painter.setPen(QPen(color, 1.5))
        for control in (QStyle.SubControl.SC_SpinBoxUp, QStyle.SubControl.SC_SpinBoxDown):
            box = self.style().subControlRect(QStyle.ComplexControl.CC_SpinBox, option, control, self)
            x, y = box.center().x(), box.center().y()
            painter.drawLine(x - 4, y, x + 4, y)
            if control == QStyle.SubControl.SC_SpinBoxUp:
                painter.drawLine(x, y - 4, x, y + 4)
        painter.end()


class IntegerSpin(_Marks, QSpinBox):
    """整數欄位，沿用 Qt 原生數值檢查。"""


class DecimalSpin(_Marks, QDoubleSpinBox):
    """可輸入小數的角度與相似度欄位。"""


def icon():
    """沿用封面上的行星與軌跡圖記。"""
    pix = QPixmap(128, 128)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(64, 64)
    painter.rotate(-40)
    painter.setPen(QPen(QColor("#e74a25"), 7))
    painter.drawEllipse(QRectF(-67, -21, 134, 42))
    painter.setBrush(QColor("#e74a25"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(QPointF(), 43, 43)
    painter.setPen(QPen(QColor("#fff8e8"), 5))
    painter.drawArc(QRectF(-67, -21, 134, 42), 210 * 16, 120 * 16)
    painter.end()
    return QIcon(pix)


def theme(app, dark=False):
    if app.style().objectName().lower() != "fusion":
        app.setStyle("Fusion")
    fonts = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
    # 離屏 Qt 有時無法列出系統字體，改從本機載入。缺字型時保留系統回退。
    if not app.property("pressFonts"):
        for file in (
            "msjh.ttc",
            "msjhbd.ttc",
            "NotoSerifTC-VF.ttf",
            "mingliu.ttc",
            "georgia.ttf",
            "georgiai.ttf",
            "georgiab.ttf",
            "consola.ttf",
            "consolab.ttf",
        ):
            if (fonts / file).is_file():
                QFontDatabase.addApplicationFont(str(fonts / file))
        app.setProperty("pressFonts", True)
    serif = next(
        (
            font
            for font in ("Noto Serif TC", "Noto Serif CJK TC", "PMingLiU", "Microsoft JhengHei UI")
            if font in QFontDatabase.families()
        ),
        app.font().family(),
    )
    app.setFont(QFont("Microsoft JhengHei UI", 10))
    if dark:
        bg, plate, line, ink, mute, accent, red, tint, ghost = (
            "#1d1e1d",
            "#282927",
            "#50504b",
            "#f4efe5",
            "#b7b6ac",
            "#ff7951",
            "#ff8866",
            "#3d3029",
            "#92918a",
        )
    else:
        bg, plate, line, ink, mute, accent, red, tint, ghost = (
            "#f6f3ec",
            "#eae8df",
            "#c8c6bd",
            "#181c19",
            "#616360",
            "#b44027",
            "#bb3017",
            "#f4e3d9",
            "#787973",
        )
    palette = QPalette()
    for role, color in (
        ("Window", bg),
        ("WindowText", ink),
        ("Base", bg),
        ("AlternateBase", plate),
        ("Button", bg),
        ("ButtonText", ink),
        ("Text", ink),
        ("Highlight", accent),
        ("HighlightedText", bg),
        ("ToolTipBase", plate),
        ("ToolTipText", ink),
    ):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(f"""
    QWidget {{ color:{ink}; font-size:14px; }}
    QMainWindow,QDialog,QWidget#root,QScrollArea,QFrame#band {{background:{bg};}}
    QFrame#card {{background:transparent;border:0;}}
    QFrame#band {{border:0;}}
    QLabel {{background:transparent;}}
    QLabel#title,QLabel#status,QLabel#masthead {{font-family:"{serif}";font-size:25px;font-weight:800;}}
    QLabel#masthead {{font-size:31px;letter-spacing:2px;}}
    QLabel#status {{font-size:34px;font-weight:800;}}
    QLabel#sub {{color:{mute};font-size:13px;}}
    QLabel#copy {{color:{mute};font-size:15px;}}
    QLabel#section {{font-size:14px;font-weight:700;}}
    QLabel#kicker {{font-family:Consolas,"Microsoft JhengHei UI";font-weight:700;font-size:13px;
                      letter-spacing:1px;color:{accent};}}
    QLabel#folio {{font:italic 17px Georgia;color:{mute};}}
    QLabel#number {{font:italic 24px Georgia;color:{accent};}}
    QLabel#mint,QLabel#chip {{color:{accent};font-weight:700;}}
    QLabel#rule,QFrame#rule {{background:{line};border:0;min-height:1px;max-height:1px;}}
    QFrame#blackRule {{background:{ink};border:0;min-height:1px;max-height:1px;}}
    QFrame#vertical {{background:{line};border:0;min-width:1px;max-width:1px;}}
    QLabel#warning {{color:{red};font-weight:700;}}
    QPushButton,QToolButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit,QTextEdit,QPlainTextEdit,
    QListWidget,QTableWidget {{background:{bg};border:1px solid {line};border-radius:0;
       padding:6px 10px;selection-background-color:{accent};selection-color:{bg};}}
    QPushButton {{font-weight:600;min-height:19px;}}
    QSpinBox,QDoubleSpinBox {{padding-right:4px;}}
    QSpinBox::up-button,QDoubleSpinBox::up-button,QSpinBox::down-button,QDoubleSpinBox::down-button {{
        width:20px;background:{plate};border-left:1px solid {line};}}
    QSpinBox::up-arrow,QDoubleSpinBox::up-arrow,QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {{
        width:10px;height:10px;}}
    QPushButton#nav {{background:transparent;border:1px solid transparent;padding:6px 7px;}}
    QPushButton#nav:hover {{color:{accent};border-bottom:1px solid {accent};}}
    QPushButton#disclosure {{background:transparent;border:0;padding:0;min-height:36px;}}
    QPushButton#disclosure:hover,QPushButton#disclosure:focus {{background:{tint};}}
    QPushButton#primary {{background:{ink};color:{bg};border:1px solid {ink};font-weight:700;}}
    QPushButton#primary:hover {{background:{accent};border:1px solid {accent};}}
    QPushButton#danger {{color:{red};border:1px solid {red};}}
    QPushButton#danger:hover {{background:{red};color:{bg};}}
    QPushButton#outline {{border:1px solid {ink};}}
    QPushButton:hover,QToolButton:hover,QComboBox:hover,QLineEdit:focus {{border:1px solid {accent};color:{accent};}}
    QPushButton:pressed {{background:{tint};}}
    QPushButton#entry {{background:transparent;color:{ink};border:0;border-bottom:1px solid {line};
        text-align:left;padding:0 34px 0 42px;font-family:"{serif}";font-size:25px;font-weight:700;}}
    QPushButton#entry:hover,QPushButton#entry:focus {{border-bottom:1px solid {accent};color:{accent};}}
    QPushButton#entry:pressed {{background:{tint};}}
    QPushButton:disabled,QPushButton#primary:disabled,QPushButton#outline:disabled,
    QSpinBox:disabled,QComboBox:disabled {{
        color:{ghost};background:transparent;border:1px solid {line};font-weight:400;}}
    QComboBox QAbstractItemView, QMenu {{background:{bg};padding:5px;border:1px solid {line};}}
    QMenu::item {{padding:7px 22px;}} QMenu::item:selected {{background:{tint};}}
    QTabWidget::pane,QScrollArea {{border:0px;}}
    QTabBar::tab {{background:transparent;color:{mute};padding:8px 12px;border-bottom:1px solid {line};}}
    QTabBar::tab:selected {{color:{accent};border-bottom:2px solid {accent};font-weight:bold;}}
    QHeaderView::section {{background:{plate};color:{mute};border:none;padding:7px;}}
    QPlainTextEdit#events {{background:transparent;color:{mute};border:0;padding:0;font-size:13px;}}
    QScrollBar:vertical {{background:transparent;width:9px;}}
    QScrollBar::handle:vertical {{background:{line};min-height:30px;}}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
    QToolTip {{border:1px solid {line};padding:5px;}}
    """)
