"""純視覺辨識。回傳可供核對的正、次佳位置與原因，不持有任何輸入介面。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import cv2
import numpy as np

from .profiles import Profile, Template, check_image, fingerprint, is_demo, overview
from .strategy import Point, Rect, contains


@dataclass(frozen=True)
class Hit:
    """分數僅供同一模板內的位置比較，絕非辨識成功機率。"""

    state: str
    role: str
    search: Rect
    box: Rect
    score: float
    second_box: Rect | None
    second_score: float | None
    passed: bool
    issue: str = ""


@dataclass(frozen=True)
class Recognition:
    state: str
    reason: str
    hits: tuple[Hit, ...] = ()
    target: Point | None = None


class Recognizer(Protocol):
    """日後的模型辨識器也須提供同樣的狀態、位置及拒絕原因。"""

    def __call__(self, image: np.ndarray, profile: Profile) -> Recognition: ...


def match(image: np.ndarray, template: Template, state: str, role: str) -> Hit:
    """在指定 ROI 搜尋，將兩個候選的左上角還原到 Android 原始像素座標。"""
    x, y, right, bottom = template.search
    height, width = template.image.shape[:2]
    roi = image[y:bottom, x:right]
    if roi.shape[0] < height or roi.shape[1] < width:
        raise ValueError("模板大於搜尋區")
    scores = cv2.matchTemplate(roi, template.image, cv2.TM_CCOEFF_NORMED)
    if not np.isfinite(scores).all():
        raise ValueError("出現非有限的辨識分數")

    def absolute(px: int, py: int) -> Rect:
        left, top = x + px, y + py
        return left, top, left + width, top + height

    _, best, _, (bx, by) = cv2.minMaxLoc(scores)
    box = absolute(bx, by)
    # 左上角的距離若兩軸都小於模板尺寸，兩框必有交集，不能拿來計算次佳分差。
    scores[max(0, by - height + 1) : by + height, max(0, bx - width + 1) : bx + width] = -2
    _, other, _, (ox, oy) = cv2.minMaxLoc(scores)
    second_box = absolute(ox, oy) if other > -2 else None
    second_score = other if second_box is not None else None
    issue = ""
    if best < template.threshold:
        issue = "低於門檻"
    elif second_score is not None and best - second_score < template.gap:
        issue = "有兩個相近的獨立候選"
    else:
        # 正規化相關係數對整片變暗不敏感。另比原始色差，攔截半透明遮罩後的舊按鈕。
        patch = image[box[1] : box[3], box[0] : box[2]]
        difference = cv2.absdiff(patch, template.image)
        if max(cv2.mean(difference)[:3]) > 18:
            issue = "亮度或色彩改變，疑似畫面遮罩"
    return Hit(state, role, template.search, box, best, second_box, second_score, not issue, issue)


def _occluded(current: np.ndarray, expected: np.ndarray) -> bool:
    """頁首與按鈕都還在時，額外檢查中部大塊異常。小面積動畫不單獨構成阻擋。"""
    delta = cv2.absdiff(current, expected)
    # 取 16×24 摘要中的中央區域。相鄰方塊或橫條同時劇變，常見於沒有暗幕的對話框。
    center = delta[3:-3, 2:-2].max(axis=2)
    changed = (center > 44).astype(np.uint8)
    if np.mean(center) > 38:
        return True
    return any(
        cv2.erode(
            changed, np.ones(shape, dtype=np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0
        ).any()
        for shape in ((4, 4), (2, 7))
    )


def recognize(image: np.ndarray, profile: Profile) -> Recognition:
    """優先攔截阻擋項目與衝突。缺少任一必要證據都不提供點擊位置。"""
    hits: list[Hit] = []
    candidates: list[tuple[str, Point | None, str]] = []
    warnings: list[str] = []
    try:
        check_image(image, profile.size)
        if is_demo(image) != profile.demo:
            raise ValueError("示範與實機畫面來源不符")
        summary = overview(image)
        for state, page in profile.pages.items():
            page.check(state, profile.size, profile.demo)
            anchor = match(image, page.anchor, state, "頁面")
            hits.append(anchor)
            # 校準精靈在尚未命中時，也需要顯示按鈕與次佳候選的搜尋結果。
            targets = [match(image, t, state, f"目標 {i}") for i, t in enumerate(page.targets, 1)]
            hits.extend(targets)
            guards = [match(image, t, state, f"核對 {i}") for i, t in enumerate(page.guards, 1)]
            hits.extend(guards)
            if anchor.score < page.anchor.threshold:
                continue
            if state.startswith("BLOCKED"):
                warnings.append(f"命中阻擋特徵 {state}")
                continue
            if not anchor.passed:
                warnings.append(f"{state} 頁面{anchor.issue}")
                continue
            # 額外核對用於區分相似關卡、隊伍或費用，任一項不符即使按鈕存在也必須停下。
            failed = next((g for g in guards if not g.passed), None)
            if failed is not None:
                warnings.append(f"{state} {failed.role} 未通過（{failed.issue}）")
                continue
            # 移動中的戰場大幅變動是預期行為，此時只允許被動等待。
            if state != "IN_MOTION" and _occluded(summary, page.anchor.summary):
                warnings.append(f"{state} 畫面中部大幅改變，請檢查彈窗")
                continue
            if state == "IN_MOTION" or (state == "VICTORY" and not targets):
                candidates.append((state, None, "頁面特徵吻合"))
                continue
            for target, template in zip(targets, page.targets):
                # 好友依使用者順序選擇。高優先者若有同名衝突，不改選另一個人。
                if target.score < template.threshold:
                    continue
                if not target.passed:
                    warnings.append(f"{state} {target.role}{target.issue}")
                    break
                if state == "TURN_READY":
                    candidates.append((state, None, "戰鬥介面及可出手提示吻合"))
                    break
                a, b, c, d = target.box
                point = ((a + c) // 2, (b + d) // 2)
                if page.allowed is None or not contains(page.allowed, point):
                    warnings.append(f"{state} 未設定允許點擊區或命中位置越界")
                    break
                candidates.append((state, point, f"頁面及{target.role}吻合，中心 {point}"))
                break
            else:
                if state == "FRIEND_LIST":
                    warnings.append("無可用的指定好友，請核對選擇頁")
    except (ValueError, TypeError, AttributeError, IndexError, cv2.error) as exc:
        return Recognition("BLOCKED", f"影像或校準資料錯誤｜{exc}", tuple(hits))
    if warnings:
        return Recognition("BLOCKED", "、".join(warnings), tuple(hits))
    if len(candidates) > 1:
        conflict = "、".join(candidate[0] for candidate in candidates)
        return Recognition("BLOCKED", f"頁面辨識衝突｜{conflict}", tuple(hits))
    if not candidates:
        return Recognition("UNKNOWN", "未取得完整的頁面及操作特徵", tuple(hits))
    state, target, reason = candidates[0]
    return Recognition(state, reason, tuple(hits), target)


def validate_sample(image: np.ndarray, profile: Profile, state: str, positive: bool) -> tuple[bool, str]:
    """用獨立樣本檢查整份設定；不把模板原圖、重複樣本或其他阻擋項當作正例。"""
    page = profile.pages.get(state)
    if not page:
        return False, "請先建立此頁模板"
    try:
        check_image(image, profile.size)
    except ValueError as exc:
        return False, str(exc)
    if profile.demo or is_demo(image):
        return False, "示範圖片不可計入實機驗證"
    key = fingerprint(image)
    if key in {t.source for t in (page.anchor, *page.targets, *page.guards)}:
        return False, "請另取不同時點的圖片，建立模板的原圖不計入驗證"
    if key in page.positive | page.negative | page.failures:
        return False, "這張圖已檢查，重複樣本不計入"
    result = recognize(image, profile)
    if state.startswith("BLOCKED"):
        found = any(h.state == state and h.score >= page.anchor.threshold for h in result.hits)
    else:
        found = result.state == state
    if found != positive or result.reason.startswith("影像或校準資料錯誤"):
        page.failures.add(key)
        return False, f"驗證失敗，辨識為 {result.state}（{result.reason}）。請重新建立此頁模板"
    (page.positive if positive else page.negative).add(key)
    return True, f"通過，正例 {len(page.positive)} 張、反例 {len(page.negative)} 張"
