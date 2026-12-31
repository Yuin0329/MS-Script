"""檢查 Windows 兩種包裝的產品名稱、啟動入口與發行附件。"""

import subprocess
import sys

from ms_assistant import __version__
from scripts.release import APP_NAME, ROOT, project_version


def test_folder_version_info(tmp_path):
    # 以實際建置參數輸出版本檔，確認中文目錄和含空格的路徑都能使用。
    target = tmp_path / "版本 資訊.txt"
    name = subprocess.check_output(
        [sys.executable, str(ROOT / "scripts/release.py"), "--onedir-info", str(target)],
        text=True,
    ).strip()
    assert name == APP_NAME == "MonsterStrikeAssistant"
    data = target.read_text(encoding="utf-8")
    assert f"StringStruct('OriginalFilename', '{name}.exe')" in data
    assert "StringStruct('ProductName', 'Monster Strike Assistant')" in data
    assert f"StringStruct('FileVersion', '{__version__}')" in data
    assert (ROOT / "assets" / f"{name}.ico").is_file()
    assert rf"dist\{name}\{name}.exe" in (ROOT / "Start.cmd").read_text(encoding="utf-8")


def test_release_filename():
    # 發行說明、上傳命令和專案版號必須一致，避免打包成功後才發現找不到附件。
    assert project_version() == __version__
    tag = f"v{__version__}"
    notes = ROOT / ".github/releases" / f"{tag}.md"
    workflow = ROOT / ".github/workflows/release.yml"
    assert f"{APP_NAME}-{tag}-Windows-x64.exe" in notes.read_text(encoding="utf-8")
    assert f"{APP_NAME}-$TAG-Windows-x64.exe" in workflow.read_text(encoding="utf-8")
