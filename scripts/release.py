"""在 Windows x64 建置單檔 EXE，離線驗證後只輸出可發行檔案。"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 資料夾版與單檔版共用檔名前綴、圖示與 Windows 產品資訊。
APP_NAME = "MonsterStrikeAssistant"


def project_version() -> str:
    """讀取發行版號，限制格式以便安全地寫入版本資源與檔名。"""
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("請使用三段式版本號。")
    return version


def version_info(version: str, name: str) -> str:
    """讓檔案總管的詳細資料能辨識產品、組建版本與原始檔名。"""
    numbers = (*map(int, version.split(".")), 0)
    return f"""VSVersionInfo(
    ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers},
                     mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
    kids=[StringFileInfo([StringTable('040404b0', [
        StringStruct('ProductName', 'Monster Strike Assistant'),
        StringStruct('FileDescription', '彈珠周回助手'),
        StringStruct('OriginalFilename', '{name}'),
        StringStruct('ProductVersion', '{version}'),
        StringStruct('FileVersion', '{version}')
    ])]), VarFileInfo([VarStruct('Translation', [1028, 1200])])])"""


def notices() -> str:
    """依實際打包的環境收錄第三方版本及授權文字，不寫入本機絕對路徑。"""
    parts = [
        "彈珠周回助手 / Third-party notices",
        "https://github.com/Yuin0329/MS-Script",
        "Qt, PySide6, Shiboken6 — LGPL-3.0-only",
        "https://download.qt.io/archive/qt/",
        "https://code.qt.io/cgit/pyside/pyside-setup.git/",
        "保留替換函式庫與為偵錯修改而進行逆向工程的權利。可在原始碼環境更換依賴後重新建置。",
        f"Python {platform.python_version()}",
        (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8"),
    ]
    for name in ("PySide6-Essentials", "shiboken6", "numpy", "opencv-python-headless", "pyinstaller"):
        package = importlib.metadata.distribution(name)
        parts.append(f"{name} {package.version} — https://pypi.org/project/{name}/{package.version}/")
        if name in ("PySide6-Essentials", "shiboken6"):
            continue
        for item in package.files or []:
            if ".dist-info/" in str(item) and item.name.upper().startswith(("LICENSE", "COPYING")):
                parts.extend((str(item), package.locate_file(item).read_text(encoding="utf-8")))
    for license_name in ("LGPL-3.0-only", "GPL-3.0-only"):
        parts.append((ROOT / "docs" / "licenses" / f"{license_name}.txt").read_text(encoding="utf-8"))
    return "\n\n".join(parts)


def smoke_test(exe: Path) -> None:
    """在空目錄啟動 GUI 的合成示範，避免把舊報告或其他工作誤認成驗收成功。"""
    subprocess.run([str(exe), "--smoke-test"], cwd=exe.parent, timeout=120, check=True)
    report = json.loads((exe.parent / "build-smoke.json").read_text(encoding="utf-8"))
    (journal,) = (exe.parent / "runs").glob("*.jsonl")
    rows = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
    steps = [row["action_id"].split("/")[-1] for row in rows if row["event"] == "simulated"]
    if (
        report != {"mode": "offline", "planned_runs": 2, "ok": True, "exit_code": 0}
        or rows[-1].get("status") != "DONE"
        or rows[-1].get("wins") != 2
        or steps != ["SWIPE", "NEXT", "NEXT", "REPLAY", "FRIEND", "START", "SWIPE"]
    ):
        raise RuntimeError("封裝程式未完成預期的兩場示範。")


def build() -> None:
    if sys.platform != "win32" or platform.machine().lower() != "amd64" or sys.maxsize <= 2**32:
        raise RuntimeError("請使用 Windows x64 和 64 位元 Python。")
    version = project_version()
    tag = f"v{version}"
    name = f"{APP_NAME}-{tag}-Windows-x64"
    destination = ROOT / "dist" / "releases" / tag
    if destination.exists():
        raise FileExistsError(f"已有 {tag} 發行目錄，請先核對原有檔案。")
    work = ROOT / "build"
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work, prefix="publish-") as folder:
        stage = Path(folder)
        metadata = stage / "version.txt"
        metadata.write_text(version_info(version, name + ".exe"), encoding="utf-8")
        notice = stage / "THIRD-PARTY.txt"
        notice.write_text(notices(), encoding="utf-8")
        # 獨立建置，不讀取 dist 下使用者正在執行的程式或資料。
        command = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--windowed",
            "--onefile",
            "--noupx",
            "--icon",
            str(ROOT / "assets" / f"{APP_NAME}.ico"),
            "--name",
            name,
            "--paths",
            str(ROOT / "src"),
            "--specpath",
            str(stage),
            "--workpath",
            str(stage / "work"),
            "--distpath",
            str(stage / "app"),
            "--version-file",
            str(metadata),
            "--add-data",
            f"{notice}{os.pathsep}.",
            str(ROOT / "scripts" / "launcher.py"),
        ]
        subprocess.run(command, cwd=ROOT, check=True)
        exe = stage / "app" / (name + ".exe")
        smoke_test(exe)
        # 僅複製明確列出的附件，測試日誌、個人模板、虛擬環境都留在發行包以外。
        destination.mkdir(parents=True)
        sums = []
        for path in (exe, notice):
            target = shutil.copyfile(path, destination / path.name)
            with target.open("rb") as stream:
                sums.append(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {path.name}\n")
        (destination / "SHA256SUMS.txt").write_text("".join(sums), encoding="ascii", newline="\n")
    print(f"{tag} 封裝驗證完成，已離線通過兩場與七筆模擬操作。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--onedir-info", type=Path, help="只寫入資料夾版的版本資源並輸出程式名稱")
    args = parser.parse_args()
    if args.onedir_info:
        # PowerShell 直接使用此名稱設定 PyInstaller 輸出，避免重複維護兩套檔名。
        args.onedir_info.write_text(version_info(project_version(), f"{APP_NAME}.exe"), encoding="utf-8")
        print(APP_NAME)
    else:
        build()
