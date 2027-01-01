#!/usr/bin/env python3
"""Smoke-test the hardware lab in isolated Azahar Old/New 3DS profiles."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
AZAHAR = ROOT / ".tools/azahar/azahar-macos-arm64-2127.1"


def set_option(config, key, value):
    for name, val in [(key, value), (key + "\\default", "false")]:
        pattern = re.compile(r"^" + re.escape(name) + r"=.*$", re.MULTILINE)
        if not pattern.search(config):
            raise RuntimeError(f"Missing emulator setting: {name}")
        config = pattern.sub(lambda _: name + "=" + val, config)
    return config


def player_bounds(path):
    with Image.open(path).convert("RGB") as image:
        # RPC at scale 1 gives a 400x480 top/bottom layout.
        if image.size != (400, 480):
            raise RuntimeError(f"Unexpected screenshot layout: {image.size}")
        points = [(x, y) for y in range(100, 200) for x in range(400)
                  if image.getpixel((x, y)) == (141, 215, 228)]
    if not points:
        raise RuntimeError("Player was not rendered")
    return [min(x for x, _ in points), max(x for x, _ in points)]


def health_segments(path):
    with Image.open(path).convert("RGB") as image:
        return sum(image.getpixel((220 + 13 * i, 46)) == (243, 170, 105) for i in range(10))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["old", "new"], required=True)
    parser.add_argument("--depth", type=int, choices=[0, 100], default=100)
    args = parser.parse_args()
    profile = ROOT / "build" / ("emulator-" + args.model)
    config_dir = profile / "config/azahar-emu"
    config_dir.mkdir(parents=True, exist_ok=True)
    config = (ROOT / ".tools/azahar-user/config/azahar-emu/qt-config.ini").read_text()
    for key, value in {"enable_rpc_server": "true", "is_new_3ds": str(args.model == "new").lower(),
                       "render_3d": "0", "factor_3d": str(args.depth), "layout_option": "0",
                       "resolution_factor": "1", "confirmClose": "false", "volume": "0"}.items():
        config = set_option(config, key, value)
    (config_dir / "qt-config.ini").write_text(config)
    shutil.copytree(ROOT / ".tools/azahar-user/share/azahar-emu/sysdata",
                    profile / "share/azahar-emu/sysdata", dirs_exist_ok=True)
    env = dict(os.environ, XDG_DATA_HOME=str(profile / "share"),
               XDG_CONFIG_HOME=str(profile / "config"), XDG_CACHE_HOME=str(profile / "cache"))
    spec = importlib.util.spec_from_file_location("AzaharRPC", AZAHAR / "scripting/AzaharRPC.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rpc = module.AzaharRPC(timeout=0.5, retries=0)
    results = ROOT / "build/checks"
    results.mkdir(parents=True, exist_ok=True)
    with (results / (args.model + "-emulator.log")).open("w") as log:
        process = subprocess.Popen([str(AZAHAR / "Azahar.app/Contents/MacOS/azahar"),
                                    str(ROOT / "build/3ds-probe.3dsx")], env=env, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 30
            while True:
                if process.poll() is not None:
                    raise RuntimeError("Emulator exited before boot")
                try:
                    stats = rpc.perf_stats()
                    if stats and stats["game_fps"] > 0:
                        break
                except TimeoutError:
                    pass
                if time.monotonic() > deadline:
                    raise RuntimeError("Emulator boot timed out")
                time.sleep(0.2)
            time.sleep(0.5)
            idle = results / (args.model + "-idle.png")
            rpc.save_screenshot(str(idle), res_scale=1)
            before = player_bounds(idle)
            def capture(name):
                path = results / (args.model + "-" + name + ".png")
                rpc.save_screenshot(str(path), res_scale=1)
                return path

            def tap(button, settle=0.4):
                rpc.set_input(buttons=(button,)); time.sleep(0.08); rpc.set_input()
                time.sleep(settle)

            # The lower screen displays status only: a touch must not attack or dash.
            rpc.set_input(touch=(40, 170)); time.sleep(0.12); rpc.set_input()
            time.sleep(0.15)
            touched = capture("touch")
            if player_bounds(touched) != before or health_segments(touched) != 10:
                raise AssertionError("Touch unexpectedly changed the fight")
            tap("R", 0.15)
            dash = capture("dash")
            after = player_bounds(dash)
            shift = after[0] - before[0]
            if shift != 48:
                raise AssertionError(f"R dash moved {shift}px, expected 48")
            rpc.set_input(buttons=("RIGHT",)); time.sleep(1.3); rpc.set_input()
            tap("A")
            if health_segments(capture("punch")) != 9:
                raise AssertionError("A did not land a punch")
            tap("B")
            if health_segments(capture("kick")) != 7:
                raise AssertionError("B did not land a kick")
            tap("SELECT", 0.1)
            reset = capture("reset")
            if player_bounds(reset) != before:
                raise AssertionError("Reset did not restore the player")
            tap("X", 1.0)
            if health_segments(capture("magic")) != 7:
                raise AssertionError("X did not cast magic")
            tap("Y", 0.7)
            if health_segments(capture("shuriken")) != 6:
                raise AssertionError("Y did not throw a shuriken")
            tap("START", 0.1)
            rpc.set_input(buttons=("RIGHT",)); time.sleep(0.3); rpc.set_input()
            if player_bounds(capture("paused")) != before:
                raise AssertionError("Movement continued while paused")
            tap("START", 0.1)
            stats = rpc.perf_stats()
            report = {"model": args.model, "button_dash_pixels": shift,
                      "physical_actions_passed": ["A:punch", "B:kick", "X:magic", "Y:shuriken"],
                      "touch_has_no_combat_action": True, "pause_and_reset_passed": True,
                      "slider_percent": args.depth, "emulator_stats": stats,
                      "limitation": "Emulator results do not establish real-hardware performance or 3D comfort."}
            (results / (args.model + ".json")).write_text(json.dumps(report, indent=2) + "\n")
            print(json.dumps(report, indent=2), flush=True)
        finally:
            try: rpc.set_input()
            except TimeoutError: pass
            process.terminate()
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait()


if __name__ == "__main__":
    main()
