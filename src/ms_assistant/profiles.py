"""校準模型與單檔儲存。只記錄必要模板、低解析亮度摘要與樣本指紋。"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .device import DeviceError, decode_png
from .strategy import Point, Rect, Strategy, check_rect, check_strategy, contains, plan

# 原始示範圖含無損 PNG 可保留的像素標記，避免用「匯入 PNG」繞過示範設定限制。
DEMO_MARK = np.frombuffer(b"ms-assistant/demo-only!!", dtype=np.uint8).reshape(8, 3)
FORMAT = 1
_PAGE = re.compile(
    r"QUEST_LIST|FRIEND_LIST|START_READY|TURN_READY|IN_MOTION|VICTORY"
    r"|RESULT_[1-9]\d{0,2}|REPLAY_READY|BLOCKED(?:_\d{1,3})?"
)
_BATTLE = {"TURN_READY", "IN_MOTION"}
_ROUTES = {
    "QUEST_LIST": {"FRIEND_LIST", "START_READY"},
    "FRIEND_LIST": {"START_READY"},
    "START_READY": _BATTLE,
    "VICTORY": {"RESULT_1", "REPLAY_READY"},
    "REPLAY_READY": {"FRIEND_LIST", "START_READY", *_BATTLE},
    "TURN_READY": {"IN_MOTION", "VICTORY"},
    "IN_MOTION": {"TURN_READY", "VICTORY"},
}


def is_demo(image: np.ndarray) -> bool:
    """示範資料僅用於離線回放。"""
    return np.array_equal(image[0, : len(DEMO_MARK)], DEMO_MARK)


def fingerprint(image: np.ndarray) -> str:
    """按解碼後像素去重，重新壓縮同一張 PNG 也不會增加驗證數。"""
    return hashlib.sha256(np.ascontiguousarray(image)).hexdigest()


def overview(image: np.ndarray) -> np.ndarray:
    """僅保留 16 × 24 個色塊作為大幅遮擋檢查依據，不保留整張截圖。"""
    return cv2.resize(image, (16, 24), interpolation=cv2.INTER_AREA)


def check_image(image: np.ndarray, size: Point | None = None) -> Point:
    """拒絕非彩色、空圖、黑屏與方向變化。"""
    if (
        not isinstance(image, np.ndarray)
        or image.ndim != 3
        or image.shape[2] != 3
        or image.dtype != np.uint8
        or not image.size
    ):
        raise ValueError("需要非空的 BGR 彩色原圖")
    h, w = image.shape[:2]
    if size is not None and size != (w, h):
        raise ValueError("解析度或方向與校準不符")
    if int(image.max()) < 5:
        raise ValueError("畫面全黑")
    return w, h


@dataclass(eq=False)
class Template:
    """來源框、可移動的搜尋區及實際模板分開保存。"""

    image: np.ndarray
    box: Rect
    search: Rect
    threshold: float
    gap: float
    source: str
    size: Point
    summary: np.ndarray
    demo: bool = False

    def check(self, size: Point, demo: bool) -> None:
        if type(self.demo) is not bool or self.demo != demo:
            raise ValueError("示範模板不可用於實機設定")
        if self.size != size:
            raise ValueError("模板來源與設定解析度不符")
        check_rect(self.box, size)
        check_rect(self.search, size)
        w, h = check_image(self.image)
        x, y, right, bottom = self.box
        sx, sy, ex, ey = self.search
        if (w, h) != (right - x, bottom - y) or min(w, h) < 2:
            raise ValueError("模板與來源框尺寸不符或過小")
        if w > ex - sx or h > ey - sy:
            raise ValueError("模板大於搜尋區")
        if not (sx <= x and sy <= y and right <= ex and bottom <= ey):
            raise ValueError("搜尋區須涵蓋模板原始位置")
        # 分通道量測，避免單一鮮豔顏色因 B、G、R 數值不同而被誤當成有紋理。
        if float(cv2.meanStdDev(self.image)[1].max()) < 4.0:
            raise ValueError("模板接近純色，請框選有文字或圖案的區域")
        if (
            type(self.threshold) not in (int, float)
            or not 0 < self.threshold <= 1
            or type(self.gap) not in (int, float)
            or not 0 < self.gap <= 1
        ):
            raise ValueError("門檻與最低分差需大於 0 且不超過 1")
        if self.summary.shape != (24, 16, 3) or self.summary.dtype != np.uint8:
            raise ValueError("遮擋檢查摘要損壞")
        if not re.fullmatch(r"[0-9a-f]{64}", self.source):
            raise ValueError("模板來源指紋損壞")


def make_template(
    image: np.ndarray,
    box: Rect,
    search: Rect | None = None,
    threshold: float = 0.90,
    gap: float = 0.05,
    *,
    demo: bool = False,
) -> Template:
    """預設容許位置偏移八像素，靠近邊界時只縮小搜尋區，不改動模板。"""
    w, h = check_image(image)
    if is_demo(image) != demo:
        raise ValueError("示範圖片僅供離線回放")
    check_rect(box, (w, h))
    x, y, right, bottom = box
    if search is None:
        search = max(0, x - 8), max(0, y - 8), min(w, right + 8), min(h, bottom + 8)
    template = Template(
        image[y:bottom, x:right].copy(),
        box,
        search,
        threshold,
        gap,
        fingerprint(image),
        (w, h),
        overview(image),
        demo,
    )
    template.check((w, h), demo)
    return template


@dataclass
class Page:
    """頁面特徵獨立於按鈕特徵。好友候選以清單順序決定優先級。"""

    anchor: Template
    targets: list[Template] = field(default_factory=list)
    allowed: Rect | None = None
    positive: set[str] = field(default_factory=set)
    negative: set[str] = field(default_factory=set)
    failures: set[str] = field(default_factory=set)
    guards: list[Template] = field(default_factory=list)

    def check(self, state: str, size: Point, demo: bool) -> None:
        if not _PAGE.fullmatch(state):
            raise ValueError("不支援的頁面名稱")
        if self.anchor is None:
            raise ValueError("缺少頁面模板")
        self.anchor.check(size, demo)
        if self.allowed is not None:
            check_rect(self.allowed, size)
        if state.startswith("BLOCKED") or state == "IN_MOTION":
            if self.targets or self.guards:
                raise ValueError("此頁只能觀察，不可設定按鈕或核對特徵")
        elif state != "FRIEND_LIST" and len(self.targets) > 1:
            raise ValueError("只有好友頁允許多個依序比對的目標")
        for guard in self.guards:
            guard.check(size, demo)
        x, y, r, b = self.anchor.box
        for target in self.targets:
            target.check(size, demo)
            x1, y1, x2, y2 = target.box
            if max(x, x1) < min(r, x2) and max(y, y1) < min(b, y2):
                raise ValueError("頁面及操作特徵需各自框選，不可重疊")
            if self.allowed and not contains(self.allowed, ((x1 + x2) // 2, (y1 + y2) // 2)):
                raise ValueError("目標中心超出允許點擊區")
        for sample in self.positive | self.negative | self.failures:
            if not re.fullmatch(r"[0-9a-f]{64}", sample):
                raise ValueError("驗證樣本指紋損壞")
        if self.positive & self.negative:
            raise ValueError("同一張圖不能同時當作正例和反例")


def _successors(state: str) -> set[str]:
    if re.fullmatch(r"RESULT_[1-9]\d{0,2}", state):
        return {f"RESULT_{int(state[7:]) + 1}", "REPLAY_READY"}
    return _ROUTES.get(state, set())


@dataclass
class Profile:
    """一個目標關卡。允許分次儲存草稿，啟動前依場次檢查實際需要的頁面。"""

    name: str
    package: str
    size: Point
    start: str = "TURN_READY"
    strategy: Strategy | None = None
    route: dict[str, tuple[str, ...]] = field(default_factory=dict)
    pages: dict[str, Page] = field(default_factory=dict)
    demo: bool = False
    revision: str = field(default_factory=lambda: uuid.uuid4().hex)

    def check(self) -> None:
        """檢查結構和範圍。路線採白名單，設定檔不能增加任意操作。"""
        if type(self.demo) is not bool or not isinstance(self.revision, str) or not self.revision:
            raise ValueError("設定版本錯誤")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("請輸入關卡名稱")
        if not isinstance(self.package, str) or (
            self.package and not re.fullmatch(r"[A-Za-z]\w*(?:\.\w+)+", self.package, re.ASCII)
        ):
            raise ValueError("前景套件名稱格式錯誤")
        if (
            len(self.size) != 2
            or any(type(v) is not int or not 2 <= v <= 8192 for v in self.size)
            or self.size[0] * self.size[1] > 20_000_000
        ):
            raise ValueError("原始解析度無效")
        if self.start not in ("TURN_READY", "QUEST_LIST"):
            raise ValueError("起點必須為戰鬥或關卡清單")
        if self.strategy is not None:
            check_strategy(self.strategy, self.size)
            plan(self.strategy, 1, 1)
        for state, destinations in self.route.items():
            valid = _successors(state)
            if (
                not valid
                or not isinstance(destinations, (tuple, list))
                or not set(destinations) <= valid
            ):
                raise ValueError(f"{state} 的後繼頁面不合法")
        for state, page in self.pages.items():
            try:
                page.check(state, self.size, self.demo)
            except ValueError as exc:
                raise ValueError(f"{state}｜{exc}") from exc

    def pending(self) -> list[str]:
        """取得尚未通過兩正、兩反驗證的項目；建立模板的圖片不計入。"""
        return [
            f"{s} 待驗證（正例 {len(p.positive)}/2、反例 {len(p.negative)}/2、失敗 {len(p.failures)}）"
            for s, p in self.pages.items()
            if len(p.positive) < 2 or len(p.negative) < 2 or p.failures
        ]

    def missing(self, limit: int) -> list[str]:
        """只走會使用的路線，單場戰鬥在勝利當下結束，因此不要求結算按鈕。"""
        if type(limit) is not int or limit < 1:
            return ["場數必須為正整數"]
        issues = []
        try:
            self.check()
        except (ValueError, TypeError, AttributeError) as exc:
            issues.append(f"設定錯誤｜{exc}")
        if not self.package:
            issues.append("請綁定前景套件")
        if self.strategy is None:
            issues.append("請設定拖曳起點、安全區及角度")
        required = {*_BATTLE, "VICTORY", self.start}
        if limit > 1:
            required.add("REPLAY_READY")
        pending = list(required)
        while pending:
            state = pending.pop()
            if state in _BATTLE or (state == "VICTORY" and limit == 1):
                continue
            destinations = self.route.get(state, ())
            if not destinations:
                issues.append(f"{state} 缺少已確認的後繼頁面")
            for next_state in destinations:
                if next_state not in required:
                    pending.append(next_state)
                    required.add(next_state)
        for state in sorted(required):
            page = self.pages.get(state)
            if page is None:
                issues.append(f"{state} 缺少頁面特徵")
            elif page.failures:
                issues.append(f"{state} 請修正驗證失敗的模板")
            elif state == "TURN_READY" and not page.targets:
                issues.append("TURN_READY 缺少可出手提示")
            elif (
                state not in _BATTLE
                and (state != "VICTORY" or limit > 1)
                and (not page.targets or not page.allowed)
            ):
                issues.append(f"{state} 缺少按鈕模板或允許點擊區")
        return sorted(issues)


def _encode(template: Template) -> dict:
    """模板 PNG 內嵌，原子替換時不會留下指向上一版圖檔的路徑。"""
    ok, data = cv2.imencode(".png", template.image)
    if not ok:
        raise ValueError("無法編碼模板")
    return {
        "png": base64.b64encode(data).decode("ascii"),
        "box": template.box,
        "search": template.search,
        "threshold": template.threshold,
        "gap": template.gap,
        "source": template.source,
        "size": template.size,
        "demo": template.demo,
        "summary": base64.b64encode(template.summary).decode("ascii"),
    }


def _decode(data: dict) -> Template:
    """使用與裝置端相同的 PNG 格式與尺寸防護。"""
    image = decode_png(base64.b64decode(data["png"], validate=True))
    summary = np.frombuffer(base64.b64decode(data["summary"], validate=True), np.uint8)
    return Template(
        image,
        tuple(data["box"]),
        tuple(data["search"]),
        data["threshold"],
        data["gap"],
        data["source"],
        tuple(data["size"]),
        summary.reshape((24, 16, 3)),
        data["demo"],
    )


def _relative(profile: Profile) -> dict:
    """另存可核對的比例座標。框的排他邊界除以全寬高，像素點則除以寬高減一。"""
    width, height = profile.size

    def box(rect):
        if rect is None:
            return None
        return [v / (width if i % 2 == 0 else height) for i, v in enumerate(rect)]

    result = {}
    if profile.strategy is not None:
        strategy = profile.strategy
        result["start"] = [strategy.start[0] / (width - 1), strategy.start[1] / (height - 1)]
        result["safe"] = box(strategy.safe)
        result["forbidden"] = [box(area) for area in strategy.forbidden]
    result["pages"] = {
        state: {
            "allowed": box(page.allowed),
            "templates": [
                {"box": box(t.box), "search": box(t.search)}
                for t in (page.anchor, *page.targets, *page.guards)
            ],
        }
        for state, page in profile.pages.items()
    }
    return result


def load_profile(path: str | Path) -> Profile:
    """只讀取本版 JSON 的明確欄位，拒絕未知版本或缺圖，不載入可執行物件。"""
    path = Path(path)
    if path.stat().st_size > 96 * 1024 * 1024:
        raise ValueError("校準檔超過 96 MiB，請縮小模板")
    try:
        data = json.loads(path.read_text("utf-8"))
        if data["format"] != FORMAT:
            raise ValueError("此設定檔版本尚不支援")
        pages = {}
        for state, saved in data["pages"].items():
            allowed = tuple(saved["allowed"]) if saved["allowed"] is not None else None
            pages[state] = Page(
                _decode(saved["anchor"]),
                [_decode(t) for t in saved["targets"]],
                allowed,
                set(saved["positive"]),
                set(saved["negative"]),
                guards=[_decode(t) for t in saved.get("guards", [])],
            )
        strategy = None
        if data["strategy"] is not None:
            raw = data["strategy"]
            raw["start"], raw["safe"] = tuple(raw["start"]), tuple(raw["safe"])
            raw["forbidden"] = tuple(tuple(box) for box in raw["forbidden"])
            strategy = Strategy(**raw)
        profile = Profile(
            data["name"],
            data["package"],
            tuple(data["size"]),
            data["start"],
            strategy,
            {s: tuple(v) for s, v in data["route"].items()},
            pages,
            data["demo"],
            data["revision"],
        )
        profile.check()
        if _relative(profile) != data["relative"]:
            raise ValueError("原始與相對座標不一致，請重新校準")
        return profile
    except (
        KeyError,
        TypeError,
        AttributeError,
        DeviceError,
        cv2.error,
        RecursionError,
        OverflowError,
    ) as exc:
        raise ValueError(f"無法讀取設定檔，內容缺失或範本損壞（{exc}）") from exc


def save_profile(profile: Profile, path: str | Path) -> None:
    """結構或驗證失敗不得覆蓋；寫入後重新解碼檢查，成功才替換並更新版本。"""
    path = Path(path)
    profile.check()
    revision = uuid.uuid4().hex
    pages = {}
    for state, page in profile.pages.items():
        if page.failures:
            raise ValueError(f"{state} 驗證失敗，請重新建立此頁特徵再儲存")
        pages[state] = {
            "anchor": _encode(page.anchor),
            "targets": [_encode(t) for t in page.targets],
            "guards": [_encode(t) for t in page.guards],
            "allowed": page.allowed,
            "positive": sorted(page.positive),
            "negative": sorted(page.negative),
        }
    data = {
        "format": FORMAT,
        "name": profile.name,
        "package": profile.package,
        "size": profile.size,
        "start": profile.start,
        "route": profile.route,
        "demo": profile.demo,
        "revision": revision,
        "strategy": asdict(profile.strategy) if profile.strategy else None,
        "pages": pages,
        "relative": _relative(profile),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        load_profile(temporary)
        os.replace(temporary, path)
        profile.revision = revision
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
