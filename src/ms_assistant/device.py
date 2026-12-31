"""本機 ADB 介面。列舉不選機，擷取失敗時絕不回傳前一張畫面。"""

from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

import cv2
import numpy as np

if TYPE_CHECKING:
    from .executor import Gate


MAX_AGE = 2.0  # 單調秒數，包含傳輸、解碼、前景檢查與比對時間。
_LOCAL = re.compile(r"(?:emulator-|(?:127\.0\.0\.1|localhost|\[::1\]):)([0-9]{1,5})")
_FOCUS = re.compile(
    r"^[ \t]*(?:\*[ \t]*)?(mCurrentFocus|mFocusedApp|mResumedActivity|"
    r"ResumedActivity|topResumedActivity|mTopResumedActivity)[ \t]*[:=][ \t]*(.*)$",
    re.MULTILINE,
)
_COMPONENT = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/[.\w$]+")


class DeviceError(RuntimeError):
    """裝置或影像不可信，呼叫端應停止並請使用者重新核對。"""


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    serial: str
    state: str
    details: str = ""

    @property
    def eligible(self) -> bool:
        # 手機 USB 序號、遠端 IP、離線及未授權項目均只供查看。
        match = _LOCAL.fullmatch(self.serial)
        return bool(
            match
            and 0 < int(match[1]) <= 65535
            and self.state == "device"
            and "usb:" not in self.details
        )

    @property
    def transport(self) -> str | None:
        # 較新的 ADB 在裝置重連時會改變 transport_id，即使序號相同。
        match = re.search(r"\btransport_id:([0-9]+)\b", self.details)
        return match[1] if match else None


@dataclass(frozen=True, slots=True, eq=False)
class Frame:
    image: np.ndarray
    serial: str
    seq: int
    at: float
    package: str
    revision: str = ""

    @property
    def size(self) -> tuple[int, int]:
        # NumPy 為高、寬，外部座標一律為 Android 原圖的寬、高。
        return self.image.shape[1], self.image.shape[0]


def discover() -> list[str]:
    """僅找出現存的程式路徑。掃描時不執行 ADB，也不連接埠。"""
    candidates: list[Path] = []
    binary = shutil.which("adb.exe")
    if binary:
        candidates.append(Path(binary))
    for key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.getenv(key):
            candidates.append(Path(os.environ[key]) / "platform-tools" / "adb.exe")
    if os.getenv("LOCALAPPDATA"):
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk/platform-tools/adb.exe")
    if os.name == "nt":
        # 僅搜尋有限的常見資料夾；非標準安裝位置可由使用者瀏覽指定。
        roots = [Path(f"{letter}:/") for letter in "CDEFG"]
        roots.extend(
            Path(os.environ[k]) for k in ("ProgramFiles", "ProgramFiles(x86)") if k in os.environ
        )
        for root in roots:
            for pattern in ("LDPlayer*/adb.exe", "LDPlayer*/LDPlayer*/adb.exe", "ChangZhi/*/adb.exe"):
                try:
                    candidates.extend(root.glob(pattern))
                except OSError:
                    continue
        # 本機另有安裝 Google Play Games 時，只列出 ADB 路徑供選擇，不自動選取裝置。
        for key in ("ProgramFiles", "ProgramFiles(x86)"):
            if key in os.environ:
                try:
                    candidates.extend(Path(os.environ[key]).glob("Google/Play Games/*/emulator/adb.exe"))
                except OSError:
                    continue
    return list(dict.fromkeys(str(p.absolute()) for p in candidates if p.is_file()))


def _executable(path: str) -> str:
    # 限定使用者指定的 ADB，避免將文字欄當成命令列或批次檔執行。
    candidate = Path(path)
    if candidate.name.lower() != "adb.exe" or not candidate.is_file():
        raise DeviceError("請選擇模擬器或 Android Platform Tools 資料夾內的 adb.exe。")
    return str(candidate.resolve())


def _command(path: str, *args: str, gate: Gate | None = None) -> bytes:
    """執行固定參數的 ADB 請求。永不重送，尤其不以逾時判斷手勢未生效。"""
    environment = os.environ.copy()
    for key in (
        "ADB_SERVER_SOCKET",
        "ANDROID_ADB_SERVER_ADDRESS",
        "ANDROID_ADB_SERVER_PORT",
        "ANDROID_SERIAL",
    ):
        environment.pop(key, None)

    def launch() -> subprocess.Popen:
        return subprocess.Popen(
            [path, *args],
            shell=False,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    try:
        # 僅把「檢查資格＋建立子程序」視為臨界區，等待回應時可直接停止。
        process = gate.launch(launch) if gate is not None else launch()
        try:
            output, errors = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            if gate is not None:
                raise DeviceError("ADB 觸控逾時，結果未知。請人工核對，禁止重送。") from None
            raise DeviceError("ADB 讀取逾時，請檢查模擬器連線。") from None
    except OSError as error:
        raise DeviceError("ADB 無法啟動或讀取失敗，請檢查執行檔與權限。") from error
    if process.returncode != 0:
        # 原始 stderr 可能含裝置序號或本機路徑，避免直接流入紀錄。
        raise DeviceError(f"ADB 命令失敗（代碼 {process.returncode}），請重新核對連線與畫面。")
    if gate is not None and (output.strip() or errors.strip()):
        # 舊版 Android 的 input 有時只印出錯誤訊息，仍回傳代碼零。
        raise DeviceError("ADB 觸控回應異常，結果未知。請人工核對。")
    return output


def devices(path: str) -> list[DeviceInfo]:
    """列出原始裝置狀態，只有 eligible 的項目可以建立連線。"""
    data = _command(_executable(path), "devices", "-l").decode("utf-8", errors="replace")
    rows = []
    for line in data.splitlines():
        parts = line.split(maxsplit=2)
        if len(parts) >= 2 and not line.startswith(("List of devices", "*", "adb:")):
            rows.append(DeviceInfo(*parts))
    return rows


def parse_foreground(text: str) -> str:
    """只解析前景欄位，拒絕歷史 Activity、未知視窗、分割畫面及互相衝突的結果。"""
    fields = _FOCUS.findall(text)
    packages = set()
    for _, value in fields:
        match = _COMPONENT.search(value)
        if not match:
            raise DeviceError("無法確認前景，有可能出現系統視窗。")
        packages.add(match[1])
    if len(packages) != 1 or all(key == "mFocusedApp" for key, _ in fields):
        raise DeviceError("前景不明或多個視窗互相衝突。請回到遊戲後重新核對。")
    return packages.pop()


def decode_png(data: bytes) -> np.ndarray:
    """先核對 PNG 檔頭與原始尺寸上限，再以 OpenCV 解碼彩色截圖。"""
    if (
        len(data) < 45
        or not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        or not data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")
    ):
        raise DeviceError("截圖不是完整的 PNG。")
    width, height = struct.unpack(">II", data[16:24])
    if min(width, height) < 2 or max(width, height) > 8192 or width * height > 20_000_000:
        raise DeviceError("截圖尺寸異常。")
    try:
        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    except cv2.error as error:
        raise DeviceError("PNG 解碼失敗。") from error
    if image is None or image.shape != (height, width, 3) or image.max() < 5:
        raise DeviceError("截圖損壞或全黑，請檢查模擬器。")
    return image


class Adb:
    """一個實例綁定一個序號；斷線時不會改選其他裝置。"""

    def __init__(self, path: str, serial: str, revision: str = ""):
        if not serial or not _LOCAL.fullmatch(serial):
            raise DeviceError("請手動選擇一台本機模擬器。")
        self.path = _executable(path)
        self._serial = serial
        self.revision = revision
        self._transport = self._selected().transport
        self._capture_lock = Lock()
        self._seq = 0

    @property
    def serial(self) -> str:
        return self._serial

    def _selected(self) -> DeviceInfo:
        rows = [info for info in devices(self.path) if info.serial == self.serial]
        if len(rows) != 1 or not rows[0].eligible:
            raise DeviceError("指定的本機模擬器離線、重複或未授權。請重新選擇。")
        return rows[0]

    def _read(self, *args: str) -> bytes:
        return _command(self.path, "-s", self.serial, *args)

    def foreground(self) -> str:
        text = self._read("shell", "dumpsys", "window").decode("utf-8", errors="replace")
        # 僅在系統完全沒有視窗欄位時改讀 Activity。不可用後者蓋過空白或衝突的焦點。
        if not _FOCUS.search(text):
            text = self._read("shell", "dumpsys", "activity", "activities").decode(
                "utf-8", errors="replace"
            )
        return parse_foreground(text)

    def capture(self) -> Frame:
        if not self._capture_lock.acquire(blocking=False):
            raise DeviceError("此裝置正在擷取畫面，已取消重複請求。")
        try:
            at = time.monotonic()
            image = decode_png(self._read("exec-out", "screencap", "-p"))
            package = self.foreground()
            if time.monotonic() - at > MAX_AGE:
                raise DeviceError("擷取耗時過長，已丟棄過期畫面。")
            self._seq += 1
            return Frame(image, self.serial, self._seq, at, package, self.revision)
        finally:
            self._capture_lock.release()

    def _touch(
        self,
        start: tuple[int, int],
        end: tuple[int, int] | None,
        duration: int,
        size: tuple[int, int],
        gate: Gate,
    ) -> None:
        """僅由 Executor 複查後呼叫，所有觸控參數均為經檢查的整數。"""
        for point in (start,) if end is None else (start, end):
            if len(point) != 2 or any(
                type(n) is not int or not 0 <= n < span for n, span in zip(point, size)
            ):
                raise DeviceError("觸控座標無效或超出 Android 畫面。")
        if type(duration) is not int:
            raise DeviceError("拖曳時間須為整數毫秒。")
        if end is None and duration == 0:
            args = ["tap", *map(str, start)]
        elif end is not None and start != end and 1 <= duration <= 3000:
            args = ["swipe", *map(str, (*start, *end, duration))]
        else:
            raise DeviceError("拖曳端點或時間不符限制。")
        _command(self.path, "-s", self.serial, "shell", "input", *args, gate=gate)

    def check_connection(self) -> None:
        if self._selected().transport != self._transport:
            raise DeviceError("模擬器連線已改變，請重新核對。")
