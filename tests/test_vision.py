"""獨立幾何樣本、遮擋、衝突、模式隔離與校準檔往返測試。"""

import json
from dataclasses import replace

import cv2
import numpy as np
import pytest

from ms_assistant.profiles import Page, Profile, load_profile, make_template, save_profile
from ms_assistant.strategy import Strategy
from ms_assistant.synthetic import demo_profile, render
from ms_assistant.vision import recognize, validate_sample


@pytest.fixture()
def calibration():
    """以和示範圖不同的圖案，測試使用者自行編輯模板的流程。"""
    image = np.full((200, 160, 3), 45, np.uint8)
    cv2.putText(image, "PAGE", (10, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.66, (95, 224, 239), 2)
    cv2.circle(image, (40, 155), 11, (173, 89, 220), -1)
    cv2.line(image, (33, 155), (48, 155), (241, 126, 59), 3)
    anchor = make_template(image, (8, 7, 70, 33))
    button = make_template(image, (25, 140, 55, 170), (0, 128, 160, 190))
    p = Profile("測試", "local.test", (160, 200))
    p.pages["FRIEND_LIST"] = Page(anchor, [button], (16, 128, 144, 190))
    return image, p


def test_demo_recognition():
    # 每一頁都走真實的 BGR 模板比對，包括沒有設定任何模板的未知畫面。
    profile = demo_profile()
    assert not profile.missing(2)
    for state in [*profile.pages, "UNKNOWN"]:
        result = recognize(render(state), profile)
        assert result.state == state, (state, result.reason)
        if state not in ("TURN_READY", "IN_MOTION", "BLOCKED", "UNKNOWN"):
            assert result.target is not None


def test_distinct_second_and_friend_priority(calibration):
    image, p = calibration
    result = recognize(image, p)
    assert result.target == (40, 155)
    hit = result.hits[1]
    assert hit.score > 0.99 and hit.passed
    x, y, r, b = hit.second_box
    assert r <= 25 or x >= 55 or b <= 140 or y >= 170
    # 兩個相同好友必須阻擋，不能改選低順位。
    image[140:170, 105:135] = image[140:170, 25:55]
    result = recognize(image, p)
    assert result.state == "BLOCKED" and result.target is None
    assert result.hits[1].second_score > 0.99
    # 高順位目標完全消失，才可以選擇下個唯一命中者。
    image[140:170, 105:135] = 45
    cv2.rectangle(image, (108, 145), (133, 164), (219, 164, 87), -1)
    p.pages["FRIEND_LIST"].targets.append(make_template(image, (102, 140, 138, 170)))
    assert recognize(image, p).target == (40, 155)
    image[140:170, 25:55] = 45
    assert recognize(image, p).target == (120, 155)
    image[140:170] = 45
    assert recognize(image, p).state == "BLOCKED"


def test_reject_corrupt_and_ambiguous_inputs(calibration, monkeypatch):
    image, p = calibration
    # 全黑、錯誤方向、傾斜影像通道皆無法用作輸入。
    for invalid in [None, np.zeros_like(image), image[:, :, 0], image.transpose(1, 0, 2)]:
        result = recognize(invalid, p)
        assert result.state == "BLOCKED" and result.target is None
    with pytest.raises(ValueError):
        make_template(image, (25, 140, 55, 170), (25, 140, 38, 170))
    with pytest.raises(ValueError):
        make_template(np.full_like(image, (255, 0, 0)), (0, 0, 20, 20))
    with pytest.raises(ValueError):
        make_template(image, (25, 140, 55, 170), threshold=float("nan"))
    page = p.pages["FRIEND_LIST"]
    p.pages["QUEST_LIST"] = page
    assert "衝突" in recognize(image, p).reason
    p.pages.pop("QUEST_LIST")
    page.targets = []
    assert recognize(image, p).target is None
    monkeypatch.setattr(cv2, "matchTemplate", lambda *_: np.array([[float("nan")]]))
    assert "非有限" in recognize(image, p).reason


def test_reject_covered_or_shifted_target(calibration):
    image, p = calibration
    # 半透明變暗在正規化相關係數下仍接近 1，必須另外檢查色差。
    assert recognize(image // 2, p).state == "BLOCKED"
    overlay = image.copy()
    overlay[55:129, 32:130] = 234
    assert recognize(overlay, p).state == "BLOCKED"
    # 搜尋區內仍可命中，但點擊範圍只准許原位置，不能跟著誤移。
    p.pages["FRIEND_LIST"].allowed = (32, 144, 50, 166)
    image[140:170, 105:135] = image[140:170, 25:55]
    image[140:170, 25:55] = 45
    assert recognize(image, p).state == "BLOCKED"


def test_blocked_always_overrides(calibration):
    image, p = calibration
    # 已校準的消耗、復活或其他對話框優先於背景仍可見的正常按鈕。
    p.pages["BLOCKED_2"] = Page(p.pages["FRIEND_LIST"].anchor)
    result = recognize(image, p)
    assert result.state == "BLOCKED" and result.target is None and "BLOCKED_2" in result.reason


def test_added_guards_required_even_when_button_unchanged(calibration, tmp_path):
    # 已校準出擊頁的隊伍、消耗提示分開驗證，避免只憑共同頁首與按鈕出擊。
    image, p = calibration
    page = p.pages.pop("FRIEND_LIST")
    p.pages["START_READY"] = page
    for y in (65, 95):
        cv2.rectangle(image, (21, y), (80, y + 5), (243, 231, 87), -1)
        box = (15, y - 5, 120, y + 10)
        page.guards.append(make_template(image, box, search=box))
    path = tmp_path / "核對.json"
    save_profile(p, path)
    loaded = load_profile(path)
    assert recognize(image, loaded).state == "START_READY"
    image[95:101] = 45
    result = recognize(image, loaded)
    assert result.state == "BLOCKED" and result.target is None and "核對 2" in result.reason


def test_draft_and_route_requirements():
    p = demo_profile()
    p.pages = {key: p.pages[key] for key in ("TURN_READY", "IN_MOTION", "VICTORY")}
    p.pages["VICTORY"] = Page(p.pages["VICTORY"].anchor)
    p.route = {}
    assert not p.missing(1)
    assert p.missing(2)
    p.start = "QUEST_LIST"
    assert any("QUEST_LIST" in issue for issue in p.missing(1))
    p.route = {"QUEST_LIST": ("VICTORY",)}
    with pytest.raises(ValueError):
        p.check()


def test_demo_isolation(tmp_path):
    # 直接匯入示範圖或切換設定旗標都不能將示範模板轉成實機模板。
    image = render("TURN_READY")
    with pytest.raises(ValueError):
        make_template(image, (26, 38, 395, 104))
    p = demo_profile()
    sample = tmp_path / "demo.json"
    save_profile(p, sample)
    assert load_profile(sample).demo is True
    with pytest.raises(ValueError):
        save_profile(replace(p, demo=False), sample)


def test_atomic_roundtrip_and_independent_samples(calibration, tmp_path, monkeypatch):
    image, profile = calibration
    profile.strategy = Strategy((80, 110), (20, 48, 140, 160), 30, 260, 0)
    state = "FRIEND_LIST"
    assert not validate_sample(image, profile, state, True)[0]
    for i in (0, 1):
        # 以微小背景變化代表不同擷取，反例則去掉好友目標。
        sample = image.copy()
        sample[i, 10:30] = 130
        assert validate_sample(sample, profile, state, True)[0]
        assert not validate_sample(sample, profile, state, True)[0]
        sample[140:170] = 45
        assert validate_sample(sample, profile, state, False)[0]
    assert not profile.pending()
    path = tmp_path / "繁中 測試" / "關卡一.json"
    save_profile(profile, path)
    version = profile.revision
    before = path.read_bytes()
    loaded = load_profile(path)
    assert loaded.revision == version and not loaded.pending()
    assert loaded.strategy == profile.strategy
    assert recognize(image, loaded).target == (40, 155)

    def fail(*_):
        raise OSError("測試寫入失敗")

    monkeypatch.setattr("ms_assistant.profiles.os.replace", fail)
    with pytest.raises(OSError):
        save_profile(profile, path)
    assert profile.revision == version and path.read_bytes() == before
    assert not list(path.parent.glob("*.tmp"))
    image[0, 5] = 155
    assert not validate_sample(image, profile, state, False)[0]
    with pytest.raises(ValueError):
        save_profile(profile, path)
    assert path.read_bytes() == before
    bad = json.loads(before)
    del bad["pages"][state]["anchor"]["png"]
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        load_profile(path)
