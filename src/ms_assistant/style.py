"""紙本編輯風格。字型與線寬用 Qt 邏輯像素，深淺模式共用版面層級。"""

import os
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QProxyStyle,
    QSpinBox,
    QStyle,
    QStyleOptionSpinBox,
)


@dataclass(frozen=True)
class Inks:
    """明暗版各自指定墨色。名稱與設計稿對應，QSS、圖示與畫布共用。"""

    background: str
    surface: str
    text: str
    muted: str
    primary: str
    onPrimary: str
    illustration: str
    danger: str
    rule: str
    controlBorder: str
    hover: str
    pressed: str
    wash: str


# 霧藍只用於品牌圖記與球體。操作沿用松綠，辨識疊圖和原始影像各自獨立。
LIGHT = Inks(
    "#F6F4EE",
    "#EDECE5",
    "#222C29",
    "#59665F",
    "#245D52",
    "#FAFBF7",
    "#607F96",
    "#AC3934",
    "#D5D9D0",
    "#79847B",
    "#1B5047",
    "#153F37",
    "#E3EDE6",
)
DARK = Inks(
    "#191E1D",
    "#242B29",
    "#EAECE5",
    "#AFBBB4",
    "#94CEBB",
    "#122D27",
    "#68869D",
    "#FF9990",
    "#3B4843",
    "#6C8077",
    "#AADACB",
    "#80BDAC",
    "#2B3E37",
)

# 在原始影像上用雙色描邊，不以主題或截圖色彩推測辨識狀態。
OVERLAY = {
    "back": "#122D27",
    "front": "#FAFBF7",
    "hit": "#94CEBB",
    "search": "#ACD3F5",
    "second": "#F9B385",
    "failed": "#FF9990",
    "allowed": "#D8C8E4",
    "forbidden": "#FF9990",
    "target": "#FFDA84",
}


def colors(widget=None) -> Inks:
    """整個應用程式使用同一主題，亦可在尚未建立視窗時取得圖示配色。"""
    app = QApplication.instance()
    return DARK if app and app.property("darkPaper") else LIGHT


class PaperStyle(QProxyStyle):
    """保留 Fusion 的命中範圍，以一致的墨色描出核取方塊。"""

    def drawPrimitive(self, element, option, painter, widget=None):
        # 使用原生分頁關閉鈕的命中範圍，滑鼠移入才以警示色強調。
        if element == QStyle.PrimitiveElement.PE_IndicatorTabClose:
            painter.save()
            c = colors(widget)
            active = option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Sunken)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(c.danger if active else c.muted), 2 if active else 1.5))
            center = QRectF(option.rect).center()
            for y in (-4, 4):
                delta = QPointF(4, y)
                painter.drawLine(center - delta, center + delta)
            painter.restore()
            return
        if element != QStyle.PrimitiveElement.PE_IndicatorCheckBox:
            return super().drawPrimitive(element, option, painter, widget)
        painter.save()
        c = colors(widget)
        checked = bool(option.state & QStyle.StateFlag.State_On)
        focus = bool(option.state & (QStyle.StateFlag.State_HasFocus | QStyle.StateFlag.State_MouseOver))
        rect = QRectF(option.rect).adjusted(1, 1, -1, -1)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(
            QPen(QColor(c.primary if focus or checked else c.controlBorder), 2 if focus else 1)
        )
        painter.setBrush(QColor(c.primary if checked else c.background))
        painter.drawRoundedRect(rect, 2, 2)
        if checked:
            painter.setPen(QPen(QColor(c.onPrimary), 1.8))
            middle = rect.center() + QPointF(-1, 2.5)
            painter.drawLine(middle, middle + QPointF(-3, -3))
            painter.drawLine(middle, middle + QPointF(5, -6))
        painter.restore()

    def pixelMetric(self, metric, option=None, widget=None):
        if metric in (QStyle.PixelMetric.PM_IndicatorWidth, QStyle.PixelMetric.PM_IndicatorHeight):
            return 18
        return super().pixelMetric(metric, option, widget)


class Choice(QComboBox):
    """圖示用固定邏輯尺寸，避免不同 Windows 主題把下拉箭頭畫成黑色。"""

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(colors(self).muted), 1.6))
        center = QPointF(self.width() - 16, self.height() / 2)
        for offset in (-5, 5):
            painter.drawLine(center + QPointF(offset, -2), center + QPointF(0, 2))
        painter.end()


class _Marks:
    """Qt Fusion 自訂配色後可能略過微調按鈕圖案，依原生可點擊範圍補畫加減號。"""

    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        painter = QPainter(self)
        color = self.palette().windowText().color()
        if not self.isEnabled():
            color = QColor(colors(self).muted)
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
    pix = QPixmap(256, 256)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(2, 2)
    painter.translate(64, 64)
    painter.rotate(-40)
    painter.setPen(QPen(QColor(colors().illustration), 7))
    painter.drawEllipse(QRectF(-67, -21, 134, 42))
    painter.setBrush(QColor(colors().illustration))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(QPointF(), 43, 43)
    painter.setPen(QPen(QColor(colors().background), 5))
    painter.drawArc(QRectF(-67, -21, 134, 42), 210 * 16, 120 * 16)
    painter.end()
    return QIcon(pix)


def theme(app, dark=False):
    app.setProperty("darkPaper", dark)
    if not app.property("paperStyle"):
        app.setStyle(PaperStyle("Fusion"))
        app.setProperty("paperStyle", True)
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
    c = DARK if dark else LIGHT
    app.setProperty("serif", serif)
    palette = QPalette()
    for role, color in (
        ("Window", c.background),
        ("WindowText", c.text),
        ("Base", c.background),
        ("AlternateBase", c.surface),
        ("Button", c.background),
        ("ButtonText", c.text),
        ("Text", c.text),
        ("Highlight", c.primary),
        ("HighlightedText", c.onPrimary),
        ("ToolTipBase", c.surface),
        ("ToolTipText", c.text),
        ("PlaceholderText", c.muted),
        ("Link", c.primary),
        ("Mid", c.controlBorder),
    ):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(c.muted))
    app.setPalette(palette)
    # 邊界與焦點佔相同空間。輸入元件外框保留 2 px 的焦點位置。
    app.setStyleSheet(f"""
    QWidget {{color:{c.text}; font-size:15px; selection-background-color:{c.primary};
              selection-color:{c.onPrimary};}}
    QDialog,QMainWindow,QWidget#root,QFrame#band,QScrollArea,QWidget#paper,QWidget#detailPage {{background:{c.background};}}
    QLabel,QFrame#card,QFrame#band {{background:transparent;border:none;}}
    QLabel#masthead,QLabel#title,QLabel#status {{font-family:"{serif}";font-size:26px;font-weight:750;}}
    QLabel#masthead {{font-size:30px;letter-spacing:2px;}}
    QLabel#status {{font-size:36px;letter-spacing:1px;}}
    QLabel#section {{font-size:18px;font-weight:700;}}
    QLabel#controlLabel {{font-size:15px;font-weight:650;}}
    QLabel#sub,QLabel#chip {{font-size:14px;color:{c.muted};}}
    QLabel#copy {{font-size:15px;color:{c.muted};}}
    QLabel#mono,QLabel#metric,QLabel#counter,QLabel#time {{
        font-family:Consolas,"Microsoft JhengHei UI";font-size:15px;color:{c.muted};}}
    QLabel#metric {{font-size:24px;color:{c.primary};}}
    QLabel#counter {{font-size:18px;color:{c.text};}}
    QLabel#time {{font-size:14px;}}
    QLabel#folio,QLabel#number {{font:italic 18px Georgia;color:{c.muted};}}
    QLabel#number {{font-size:23px;color:{c.primary};}}
    QLabel#mint,QLabel#kicker {{color:{c.primary};font-weight:700;}}
    QLabel#warning {{color:{c.danger};font-weight:700;}}
    QLabel#rule,QFrame#rule {{background:{c.rule};border:0;min-height:1px;max-height:1px;}}
    QFrame#blackRule {{background:{c.text};border:0;min-height:1px;max-height:1px;}}
    QFrame#vertical {{background:{c.rule};border:0;min-width:1px;max-width:1px;}}
    QPushButton,QToolButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit,QTextEdit,QPlainTextEdit,
    QListWidget,QTableWidget,QAbstractItemView {{
        background:{c.background};border:1px solid {c.controlBorder};border-radius:3px;padding:7px 11px;}}
    QPushButton,QToolButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit {{min-height:22px;}}
    QPushButton,QToolButton {{font-weight:600;}}
    QPushButton:hover,QToolButton:hover {{color:{c.primary};border-color:{c.primary};background:{c.wash};}}
    QPushButton:pressed,QToolButton:pressed {{color:{c.onPrimary};background:{c.primary};}}
    QSpinBox,QDoubleSpinBox,QSpinBox QLineEdit,QDoubleSpinBox QLineEdit {{
        font-family:Consolas,"Microsoft JhengHei UI";font-size:16px;}}
    QLineEdit {{placeholder-text-color:{c.muted};}}
    QComboBox,QSpinBox,QDoubleSpinBox {{padding-right:6px;}}
    QComboBox::drop-down {{width:28px;border:0;}}
    Choice::down-arrow {{width:0;height:0;}}
    QComboBox:hover,QLineEdit:hover,QSpinBox:hover,QDoubleSpinBox:hover {{border-color:{c.primary};}}
    QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus,QTextEdit:focus,
    QPlainTextEdit:focus,QTableWidget:focus,QListWidget:focus {{
        border:2px solid {c.primary};padding:6px 10px;}}
    QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus {{padding-right:5px;}}
    QSpinBox::up-button,QDoubleSpinBox::up-button,QSpinBox::down-button,QDoubleSpinBox::down-button {{
        width:23px;background:{c.surface};border-left:1px solid {c.controlBorder};}}
    QSpinBox::up-button:hover,QDoubleSpinBox::up-button:hover,QSpinBox::down-button:hover,
    QDoubleSpinBox::down-button:hover {{background:{c.wash};border-left-color:{c.primary};}}
    QSpinBox::up-arrow,QDoubleSpinBox::up-arrow,QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {{
        width:10px;height:10px;}}
    QPushButton#nav,QPushButton#disclosure {{
        background:transparent;border:1px solid transparent;padding:7px 8px;color:{c.muted};}}
    QPushButton#disclosure {{padding:7px 0;color:{c.text};}}
    QPushButton#nav:hover,QPushButton#disclosure:hover {{background:{c.wash};color:{c.primary};}}
    QPushButton#nav:pressed,QPushButton#disclosure:pressed {{background:{c.surface};color:{c.primary};}}
    QPushButton#primary {{background:{c.primary};color:{c.onPrimary};border-color:{c.primary};}}
    QPushButton#primary:hover {{background:{c.hover};border-color:{c.hover};}}
    QPushButton#primary:pressed {{background:{c.pressed};border-color:{c.pressed};}}
    QPushButton#danger {{color:{c.danger};border-color:{c.danger};}}
    QPushButton#danger:hover,QPushButton#danger:pressed {{color:{c.background};background:{c.danger};}}
    QPushButton:focus,QToolButton:focus,QPushButton#nav:focus,QPushButton#disclosure:focus {{
        outline:none;border:2px solid {c.primary};padding:6px 10px;}}
    QPushButton#nav:focus {{padding:6px 7px;}}
    QPushButton#disclosure:focus {{padding:6px 0;}}
    QPushButton#primary:focus {{border:2px solid {c.onPrimary};padding:6px 10px;
        outline:1px solid {c.primary};outline-offset:0;}}
    QPushButton#danger:focus {{border:2px solid {c.danger};padding:6px 10px;}}
    QPushButton#entry {{border:none;background:transparent;min-height:45px;padding:0 42px;}}
    QPushButton:disabled,QPushButton#primary:disabled,QPushButton#outline:disabled,QToolButton:disabled,
    QSpinBox:disabled,QDoubleSpinBox:disabled,QLineEdit:disabled,QComboBox:disabled {{
        color:{c.muted};background:{c.surface};border:1px solid {c.controlBorder};font-weight:400;}}
    QComboBox QAbstractItemView,QMenu {{background:{c.background};padding:4px;border:1px solid {c.controlBorder};}}
    QComboBox QAbstractItemView::item,QMenu::item {{padding:8px 16px;}}
    QMenu::item:selected,QComboBox QAbstractItemView::item:selected {{
        background:{c.primary};color:{c.onPrimary};}}
    QMenu::item:disabled {{color:{c.muted};}}
    QMenu::separator {{height:1px;background:{c.rule};margin:5px 10px;}}
    QTabWidget::pane,QScrollArea {{border:0;}}
    QTabBar::tab {{color:{c.muted};background:transparent;padding:9px 15px;border-bottom:1px solid {c.rule};}}
    QTabBar::tab:hover {{color:{c.primary};background:{c.wash};}}
    QTabBar::tab:selected {{color:{c.primary};border-bottom:2px solid {c.primary};font-weight:bold;}}
    QTabBar:focus::tab:selected {{background:{c.wash};}}
    QHeaderView::section {{background:{c.surface};color:{c.muted};padding:8px 10px;border:none;}}
    QPlainTextEdit#events {{background:transparent;color:{c.text};border:none;padding:0;font-family:Consolas,"Microsoft JhengHei UI";font-size:15px;}}
    QPlainTextEdit#reviewText {{background:transparent;color:{c.text};font-weight:600;border:none;padding:0;}}
    QPlainTextEdit#reviewText:focus {{border-bottom:2px solid {c.primary};}}
    QScrollBar:vertical {{background:transparent;width:10px;margin:0;}}
    QScrollBar:horizontal {{background:transparent;height:10px;margin:0;}}
    QScrollBar::handle {{background:{c.controlBorder};border-radius:3px;min-height:32px;min-width:32px;margin:2px;}}
    QScrollBar::handle:hover {{background:{c.primary};}}
    QScrollBar::add-line,QScrollBar::sub-line {{width:0;height:0;}}
    QScrollBar::add-page,QScrollBar::sub-page {{background:transparent;}}
    QToolTip {{background:{c.surface};color:{c.text};border:1px solid {c.controlBorder};padding:6px 10px;}}
    QMessageBox QLabel {{font-size:15px;}}
    """)
