#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""One entry point for offline checks, observation and a single Mac session."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
MAC = ROOT / "mac"
PYTHON = [sys.executable, "-B", "-u"]
HARNESS = [*PYTHON, str(MAC / "mac_harness.py")]


def check():
    """Build locally and exercise the runner with simulated inputs only."""
    subprocess.run(["sh", MAC / "build.sh"], check=True)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (MAC, MAC / "core"))))
    suites = sorted((ROOT / "tests").glob("test_*.py"))
    if not suites:
        sys.exit("缺少 tests/，请使用完整源码")
    for script in suites:
        result = subprocess.run([*PYTHON, script], env=env, capture_output=True, text=True)
        if result.returncode:
            sys.exit(f"{script.name} 失败\n{result.stdout}{result.stderr}")
    print(f"✓ {len(suites)} 组离线测试通过")
    replay = json.loads(subprocess.check_output([*HARNESS, "replay"]))
    if replay.get("status") != "done" or replay.get("posted") != 0 or replay.get("input_enabled") is not False:
        sys.exit(f"回放检查未通过 {replay}")
    print(f"✓ 模拟回执 {replay['synthetic_confirmations']} 条，发送鼠标事件 0 次")
    bench = json.loads(subprocess.check_output([*PYTHON, MAC / "watch_bench.py"]))
    print(f"✓ 合成日志更新 {bench['synthetic_append_to_state_n']} 次，"
          f"中位数 {bench['median_ms']} ms，P95 {bench['p95_ms']} ms")


def serve(mode):
    """Use a fresh stop latch. Keep the session's JSON stream on stdin/stdout."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(MAC))
    import mac_harness as harness

    with tempfile.TemporaryDirectory(prefix="hs-hud-") as directory:
        os.environ["HS_HUD_DIR"] = directory
        hud = harness.play_hud.configured()
        panel = subprocess.Popen([MAC / "overlay", directory],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 4
            while True:
                if panel.poll() is not None or (Path(directory) / "stop").exists():
                    raise RuntimeError("悬浮窗已退出或已停手，请检查输入监控权限和空格键")
                if hud.clear():
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("悬浮窗未就绪，请检查输入监控权限和空格键")
                time.sleep(0.05)
            harness.serve(mode, hand_shadow=True)
        finally:
            (Path(directory) / "close").touch()
            try:
                panel.wait(timeout=2)
            except subprocess.TimeoutExpired:
                panel.kill()
                panel.wait()


def main():
    parser = argparse.ArgumentParser(description="炉石指令台 · macOS")
    commands = parser.add_subparsers(dest="command")
    cards = commands.add_parser("import-cards", help="从本机导入有权使用的卡牌 JSON 或 JSON.GZ")
    cards.add_argument("file", type=Path)
    commands.add_parser("check", help="编译并离线自检")
    for name, help_text in [("replay", "回放合成样例"), ("probe", "查看窗口与权限"),
                            ("status", "读取日志状态"), ("watch", "持续观察日志"),
                            ("checkpoint", "只读核对最近回执")]:
        commands.add_parser(name, help=help_text)
    for name, help_text in [("preflight", "排队前检查"), ("serve", "启动单局服务和空格停手")]:
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--mode", choices=["practice", "ranked"], required=True)
        if name == "serve":
            command.add_argument("--arm", required=True, action="store_true",
                                 help="允许执行 Codex 明确提交的前台操作")
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
    elif args.command == "import-cards":
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(MAC / "core"))
        from local_cards import import_cards
        print(f"✓ 已导入 {import_cards(args.file)} 条本地卡牌记录")
    elif args.command == "check":
        check()
    elif args.command == "serve":
        if not all(os.access(MAC / name, os.X_OK) for name in ("native", "overlay")):
            parser.error("请先运行 ./hs check")
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        serve(args.mode)
    else:
        extra = ["--mode", args.mode] if args.command == "preflight" else []
        os.execv(sys.executable, [*HARNESS, args.command, *extra])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"hs · {exc}")
