"""將真實 Qt 截圖並列為校樣。改版比較使用原尺寸，明暗巡檢另產生縮圖，不改寫來源。"""

import argparse
import os
from pathlib import Path

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from ms_assistant import __version__
from ms_assistant.style import DARK, LIGHT, theme

COMPARISONS = ("home", "demo", "editor", "selection", "done")


def plate(source, target, before=None):
    """只比相同尺寸的同頁，避免把不同倍率的差異當成排版改變。"""
    review = before is None
    left = source if review else before / source.name
    right = source.with_stem(source.stem + "-dark") if review else source
    a, b = (QImage(str(path)) for path in (left, right))
    if a.isNull() or b.isNull() or (not review and a.size() != b.size()):
        raise ValueError(f"請核對來源圖與尺寸　{left}　{right}　{a.size()}　{b.size()}")
    output = target / source.name
    if output.resolve() in (left.resolve(), right.resolve(), source.resolve()):
        raise ValueError("輸出目錄不得覆寫原始截圖")
    # 巡檢時對話框保留原尺寸，其餘頁面縮到可同時看到兩張全圖。
    w = min(642, max(a.width(), b.width())) if review else a.width()
    if review:
        a, b = (im.scaledToWidth(w, Qt.TransformationMode.SmoothTransformation) for im in (a, b))
    gutter = 12 if review else 28
    header = 0 if review else 72
    page = QImage(
        2 * w + 3 * gutter, header + max(a.height(), b.height()) + 2 * gutter, QImage.Format.Format_RGB32
    )
    ink = DARK if source.stem.endswith("-dark") else LIGHT
    page.fill(QColor(ink.surface))
    p = QPainter(page)
    try:
        for i, (im, title) in enumerate(((a, "改版前"), (b, "改版後"))):
            x = gutter + i * (w + gutter)
            if not review:
                font = QFont("Microsoft JhengHei UI")
                font.setPixelSize(23)
                font.setBold(True)
                p.setFont(font)
                p.setPen(QColor(ink.primary))
                p.drawText(QRect(x, gutter, w, header - 10), Qt.AlignmentFlag.AlignVCenter, title)
                font = QFont("Consolas")
                font.setPixelSize(18)
                p.setFont(font)
                p.setPen(QColor(ink.muted))
                p.drawText(
                    QRect(x, gutter, w, header - 10),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                    ("v0.1.0", f"v{__version__}")[i],
                )
                p.fillRect(x, gutter + header - 10, w, 1, QColor(ink.controlBorder))
            p.drawImage(x, gutter + header, im)
    finally:
        p.end()
    if not page.save(str(output)):
        raise OSError(f"無法寫入 {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--before", type=Path, help="有指定時輸出五種主畫面的原尺寸改版前後圖")
    args = parser.parse_args()
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication([])
    theme(app)
    args.output.mkdir(parents=True, exist_ok=True)
    if args.before:
        for name in COMPARISONS:
            for suffix in ("", "-dark"):
                plate(args.source / (name + suffix + ".png"), args.output, args.before)
    else:
        for source in args.source.glob("*.png"):
            if not source.stem.endswith("-dark"):
                plate(source, args.output)


if __name__ == "__main__":
    main()
