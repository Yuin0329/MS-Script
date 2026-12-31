"""針對淺紙、深紙與雙色疊圖，逐對檢查畫面實際使用的 sRGB 對比。"""

import pytest

from ms_assistant.style import DARK, LIGHT, OVERLAY


def _luminance(color: str) -> float:
    """以 WCAG 相對亮度公式先做 sRGB 線性化，避免直接加權十六進位色碼。"""
    red, green, blue = bytes.fromhex(color.removeprefix("#"))

    def linear(value: int) -> float:
        channel = value / 255
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue)


def _check(foreground: str, background: str, threshold: float):
    """比較時保留完整精度，接近門檻的色組不能靠顯示四捨五入通過。"""
    dark, light = sorted((_luminance(foreground), _luminance(background)))
    ratio = (light + 0.05) / (dark + 0.05)
    assert ratio >= threshold, f"{foreground} 對 {background} 為 {ratio:.3f}，需至少 {threshold}"


@pytest.mark.parametrize("ink", [LIGHT, DARK], ids=["light", "dark"])
def test_readable_labels_and_actions(ink):
    # 包含停用文字、表頭、離線狀態、說明及滑鼠移入後的目錄與按鈕。
    for background in (ink.background, ink.surface, ink.wash):
        for foreground in (ink.text, ink.muted, ink.primary, ink.danger):
            _check(foreground, background, 4.5)
    # 選單選中及按鈕按下時的反白文字，明暗主題各用自己的前景色。
    for background in (ink.primary, ink.hover, ink.pressed):
        _check(ink.onPrimary, background, 4.5)
    _check(ink.background, ink.danger, 4.5)


@pytest.mark.parametrize("ink", [LIGHT, DARK], ids=["light", "dark"])
def test_visible_control_boundaries(ink):
    # 行星圖記、球面紋路與箭頭都要能從相鄰底色辨別。
    for neighbor in (ink.background, ink.surface, ink.text, ink.onPrimary):
        _check(ink.illustration, neighbor, 3)
    # 必要邊界只採控制框線或高對比焦點色，不把純裝飾的細分隔線算入。
    for background in (ink.background, ink.surface):
        for edge in (ink.controlBorder, ink.primary, ink.hover, ink.pressed, ink.danger):
            _check(edge, background, 3)
    # 懸停底色上使用主色作為邊界及焦點輪廓。
    _check(ink.primary, ink.wash, 3)


def test_overlay_strokes_and_captions():
    # 原圖明暗無法預先決定，因此檢查同一標記的亮色筆畫和墨邊之間的對比。
    for role, tint in OVERLAY.items():
        if role != "back":
            _check(tint, OVERLAY["back"], 4.5 if role == "front" else 3)
