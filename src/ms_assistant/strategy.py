"""Android 座標及拖曳規劃。所有策略都只回傳預覽資料，無法自行操作裝置。"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Protocol

# 左上為原點，x 向右、y 向下。矩形一律左上含、右下不含，與影像切片一致。
Point = tuple[int, int]
Rect = tuple[int, int, int, int]


@dataclass
class Strategy:
    """角度以手指移動方向表示；projection 是另行實測的彈射偏移角。"""

    start: Point
    safe: Rect
    length: int
    duration: int
    angle: float
    mode: str = "fixed"
    high: float = 90.0
    seed: int = 0
    forbidden: tuple[Rect, ...] = ()
    projection: float | None = None


@dataclass(frozen=True)
class Gesture:
    """同一份不可變線段供畫面、二次確認及輸出共用，避免重抽角度。"""

    start: Point
    end: Point
    duration: int
    angle: float


class Planner(Protocol):
    """後續可替換成依辨識結果規劃路徑的策略，最終仍須通過安全區檢查。"""

    def __call__(self, strategy: Strategy, battle: int, turn: int) -> Gesture: ...


def to_image(point: tuple[float, float], size: Point, viewport: Point) -> Point | None:
    """預覽尺寸與事件座標須同為 Qt 邏輯像素，不再乘螢幕縮放倍率。"""
    w, h = viewport
    width, height = size
    if min(w, h, width, height) <= 0:
        return None
    scale = min(w / width, h / height)
    x = (point[0] - (w - width * scale) / 2) / scale
    y = (point[1] - (h - height * scale) / 2) / scale
    if 0 <= x < width and 0 <= y < height:
        return int(x), int(y)
    return None


def contains(rect: Rect, point: Point) -> bool:
    """判定像素是否落在左閉右開的範圍。"""
    return rect[0] <= point[0] < rect[2] and rect[1] <= point[1] < rect[3]


def check_rect(rect: Rect, size: Point | None = None) -> None:
    """拒絕負座標或空框，避免 NumPy 負索引從另一側取樣。"""
    if not isinstance(rect, (tuple, list)) or len(rect) != 4 or any(type(v) is not int for v in rect):
        raise ValueError("區域需要四個整數座標")
    x, y, right, bottom = rect
    if not (0 <= x < right and 0 <= y < bottom):
        raise ValueError("框選區域為空或座標錯誤")
    if size and (right > size[0] or bottom > size[1]):
        raise ValueError("框選區域超出原圖")


def _intersects(start: Point, end: Point, rect: Rect) -> bool:
    """計算線段與兩軸禁區的參數交集。向外保留半像素，涵蓋輸入取整誤差。"""
    low, high = 0.0, 1.0
    for axis in (0, 1):
        a, b = rect[axis] - 0.5, rect[axis + 2] - 0.5
        origin = start[axis]
        delta = end[axis] - origin
        if delta == 0:
            if not a <= origin <= b:
                return False
            continue
        left, right = sorted(((a - origin) / delta, (b - origin) / delta))
        low, high = max(low, left), min(high, right)
        if low > high:
            return False
    return True


def check_strategy(strategy: Strategy, size: Point | None = None) -> None:
    """先驗證固定參數，再對每次實際抽出的線段做一次路徑檢查。"""
    if strategy is None:
        raise ValueError("尚未校準手指拖曳策略")
    check_rect(strategy.safe, size)
    for area in strategy.forbidden:
        check_rect(area, size)
    if len(strategy.start) != 2 or any(type(v) is not int for v in strategy.start):
        raise ValueError("請指定整數拖曳起點")
    if not contains(strategy.safe, strategy.start):
        raise ValueError("手指起點超出拖曳安全區")
    if type(strategy.length) is not int or not 2 <= strategy.length <= 100000:
        raise ValueError("拖曳長度至少為 2 像素且不得超過畫面")
    if type(strategy.duration) is not int or not 1 <= strategy.duration <= 3000:
        raise ValueError("拖曳時間需介於 1 至 3000 毫秒")
    if strategy.mode not in ("fixed", "range") or type(strategy.seed) is not int:
        raise ValueError("角度模式或亂數種子無效")
    angles = [strategy.angle, strategy.high]
    if strategy.projection is not None:
        angles.append(strategy.projection)
    if any(type(a) not in (int, float) or not -360 <= a <= 360 for a in angles):
        raise ValueError("角度須介於 -360° 至 360°")
    if strategy.mode == "range" and strategy.high < strategy.angle:
        raise ValueError("角度範圍上限不可小於下限")


def plan(strategy: Strategy, battle: int, turn: int) -> Gesture:
    """依種子、場次與回合獨立取樣。其他裝置或多次預覽均不會改變結果。"""
    check_strategy(strategy)
    angle = strategy.angle
    if strategy.mode == "range":
        rng = random.Random(f"{strategy.seed}/{battle}/{turn}")
        angle = rng.uniform(angle, strategy.high)
    radians = math.radians(angle)
    x, y = strategy.start
    end = (
        round(x + strategy.length * math.cos(radians)),
        round(y + strategy.length * math.sin(radians)),
    )
    # 矩形是凸集合，兩端在安全區內代表整條線段都在；禁區則逐一做線段相交測試。
    if not contains(strategy.safe, end):
        raise ValueError("手指拖曳將超出安全區，請調整角度或長度")
    if any(_intersects(strategy.start, end, area) for area in strategy.forbidden):
        raise ValueError("手指拖曳將穿過禁區")
    return Gesture(strategy.start, end, strategy.duration, angle)
