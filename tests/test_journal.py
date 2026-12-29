"""以暫存目錄驗證匿名紀錄、故障回報與異常截圖保留上限。"""

import json

import numpy as np
import pytest

from ms_assistant.journal import Journal


def test_session_files_and_anonymity(tmp_path):
    folder = tmp_path / "本機 紀錄"
    serial = "127.0.0.1:9899"
    paths = []
    for mode in ("observe", "step", "run"):
        with Journal(mode, serial, f"case_{mode}", folder) as log:
            log.write(action_id="a1", state="TURN_READY", reason=f"{serial} 裝置斷線", serial=serial)
            log.write(state="PAUSED", details={"loop": serial})
            paths.append(log.path)
            assert log.snapshot(np.ones((50, 30, 3), np.uint8)) is None
    assert len(set(paths)) == 3
    for path in paths:
        content = path.read_text(encoding="utf-8")
        assert serial not in content and "裝置斷線" in content
        first, second = map(json.loads, content.splitlines())
        assert first["device"] == second["device"] and first["t"] <= second["t"]
        assert first["mode"] in path.name and "serial" not in first
    assert not list(folder.rglob("*.png"))


def test_log_error_propagates(tmp_path):
    # 記錄檔被鎖住或裝置空間不足時應由上層停止，不能吞掉錯誤。
    path = tmp_path / "occupied"
    path.write_text("occupied")
    with pytest.raises(OSError):
        Journal("step", "emulator-5554", "s", path)
    with Journal("run", "emulator-5554", "id", tmp_path) as log:
        with pytest.raises(ValueError):
            log.write(score=float("nan"))
        assert not log.path.read_bytes()


def test_snapshot_limit_across_sessions(tmp_path):
    folder = tmp_path / "errors"
    folder.mkdir()
    other = folder / "ms-我的圖片.png"
    other.write_bytes(b"other")
    paths = []
    for i in range(4):
        with Journal("observe", "emulator-5554", f"sid{i}", tmp_path, keep=2) as log:
            paths.append(log.snapshot(np.full((25, 60, 3), i + 80, np.uint8)))
    assert set(folder.iterdir()) == {other, *paths[-2:]}
    assert other.read_bytes() == b"other"
