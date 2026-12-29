"""預設開啟離線首頁。命令列只提供無觸控的示範及本機檔案回放。"""

import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(prog="ms_assistant", description="彈珠周回助手")
    commands = parser.add_subparsers(dest="mode")
    commands.add_parser("gui", help="開啟離線首頁")
    demo = commands.add_parser("demo", help="產生並播放幾何示範")
    demo.add_argument("--runs", type=int, default=2)
    replay = commands.add_parser("replay", help="依檔名順序回放 PNG 資料夾")
    replay.add_argument("profile", type=Path)
    replay.add_argument("folder", type=Path)
    replay.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    if args.mode in (None, "gui"):
        from .ui import launch

        return launch()
    from .profiles import load_profile
    from .replay import Replay, png_sequence

    try:
        if args.mode == "demo":
            player = Replay.demo(args.runs)
        else:
            player = Replay(load_profile(args.profile), args.runs, png_sequence(args.folder))
        for item in player.play():
            action = item.action.description.replace("\n", " ") if item.action else ""
            print(f"{item.frame.at:6.2f}s  {item.recognition.state:14s}  {item.message} {action}")
        print(player.controller.reason)
        print(f"離線動作 {len(player.actions)} 筆　紀錄 {player.path}")
        return 0 if player.controller.status == "DONE" else 1
    except (OSError, RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
