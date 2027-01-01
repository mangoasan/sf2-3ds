#!/usr/bin/env python3
"""Exercise original animation lab on isolated Azahar Old/New profiles."""
import argparse
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import time

from elftools.elf.elffile import ELFFile
from PIL import Image
from sf2_recovery import ROOT, sha256
from sf2_emulator import EmulatorProcess

AZAHAR = ROOT / ".tools/azahar/azahar-macos-arm64-2127.1"
FIELDS = ("magic", "version", "abi_ok", "scene_ok", "clip", "working_index", "sample_index", "paused", "playing",
          "facing", "pose_ticks", "pose_crc", "source_crc", "heap_used", "source_bytes", "working_bytes",
          "slider", "cpu_ms", "gpu_ms", "rendered_edges", "error", "source_frame", "active_attacks", "active_edges")
PACKET = struct.Struct("<9Ii6I3f2I3I")


def set_option(config, key, value):
    for name, setting in ((key, value), (key + "\\default", "false")):
        pattern = re.compile(r"^" + re.escape(name) + r"=.*$", re.MULTILINE)
        if not pattern.search(config):
            raise RuntimeError(f"Missing emulator setting {name}")
        config = pattern.sub(lambda match: name + "=" + setting, config)
    return config


def bounds(path):
    with Image.open(path).convert("RGB") as image:
        if image.size != (400, 480):
            raise RuntimeError(f"Screenshot dimensions {image.size}")
        points = [(x, y) for y in range(35, 220) for x in range(400)
                  if max(image.getpixel((x, y))) < 80]
    if len(points) < 80:
        raise RuntimeError("Original collision geometry was not rendered")
    return [min(x for x, y in points), min(y for x, y in points), max(x for x, y in points), max(y for x, y in points)]


def attacking_pixels(path):
    with Image.open(path).convert("RGB") as image:
        return sum(1 for y in range(35, 220) for x in range(400)
                   if image.getpixel((x, y)) == (200, 65, 45))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=("old", "new"), required=True)
    parser.add_argument("--depth", type=int, choices=(0, 100), default=100)
    parser.add_argument("--direct-executable", action="store_true",
                        help="fallback launch; macOS displays a warning that must be acknowledged in the UI")
    args = parser.parse_args()
    app = ROOT / "build/animation-lab"
    label = f"{args.model}-depth{args.depth}"
    profile, checks = app / ("emulator-" + label), app / "checks" / label
    checks.mkdir(parents=True, exist_ok=True)
    config_dir = profile / "config/azahar-emu"
    config_dir.mkdir(parents=True, exist_ok=True)
    config = (ROOT / ".tools/azahar-user/config/azahar-emu/qt-config.ini").read_text()
    for key, value in {"enable_rpc_server": "true", "is_new_3ds": str(args.model == "new").lower(),
                       "render_3d": "0", "factor_3d": str(args.depth), "layout_option": "0",
                       "resolution_factor": "1", "confirmClose": "false", "volume": "0",
                       "check_for_update_on_start": "false"}.items():
        config = set_option(config, key, value)
    (config_dir / "qt-config.ini").write_text(config)
    shutil.copytree(ROOT / ".tools/azahar-user/share/azahar-emu/sysdata", profile / "share/azahar-emu/sysdata", dirs_exist_ok=True)
    # Preserve the already prepared emulator system configuration, including
    # its certificates. sysdata alone may enter the frontend setup dialog before
    # any homebrew code or RPC service can start. Each test still has its own
    # writable NAND; the user's base profile is never changed.
    shutil.copytree(ROOT / ".tools/azahar-user/share/azahar-emu/nand", profile / "share/azahar-emu/nand", dirs_exist_ok=True)
    with (app / "sf2-animation-lab.elf").open("rb") as stream:
        elf = ELFFile(stream)
        address = next(s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()
                       if s.name == "sf2_lab_telemetry")
    spec = importlib.util.spec_from_file_location("AzaharRPC", AZAHAR / "scripting/AzaharRPC.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rpc = module.AzaharRPC(timeout=0.5, retries=0)
    manifest = json.loads((app / "assets-manifest.json").read_text())
    environment = dict(os.environ, XDG_DATA_HOME=str(profile / "share"),
                       XDG_CONFIG_HOME=str(profile / "config"), XDG_CACHE_HOME=str(profile / "cache"))
    peak_heap, observations = 0, []

    def read():
        nonlocal peak_heap
        value = rpc.read_memory(address, PACKET.size)
        if not value or len(value) != PACKET.size:
            raise RuntimeError("Telemetry unavailable")
        result = dict(zip(FIELDS, PACKET.unpack(value)))
        if result["magic"] != 0x4c324653 or result["version"] != 2:
            raise RuntimeError("Lab telemetry not initialized")
        if result["error"]:
            raise RuntimeError(f"Lab error {result['error']}")
        peak_heap = max(peak_heap, result["heap_used"])
        return result

    def wait_for(predicate, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = read()
            if predicate(value): return value
            time.sleep(0.05)
        raise RuntimeError("Expected lab state did not arrive")

    def tap(button, settle=0.15):
        rpc.set_input(buttons=(button,)); time.sleep(0.1); rpc.set_input(); time.sleep(settle)

    def capture(name):
        path = checks / (name + ".png")
        rpc.save_screenshot(str(path), res_scale=1)
        return path

    with (checks / "emulator.log").open("w") as log:
        process = None
        try:
            process = EmulatorProcess(AZAHAR / "Azahar.app", app / "sf2-animation-lab.3dsx",
                                      environment, checks / "emulator.log", args.direct_executable)
            deadline = time.monotonic() + 40
            last_startup_error = None
            while True:
                if process.poll() is not None: raise RuntimeError("Emulator exited before startup")
                try:
                    initial = read()
                    if initial["rendered_edges"]: break
                except (TimeoutError, RuntimeError) as error:
                    last_startup_error = str(error)
                if time.monotonic() > deadline:
                    raise RuntimeError(f"Lab startup timed out: {last_startup_error}")
                time.sleep(0.15)
            if not initial["abi_ok"] or not initial["scene_ok"]: raise RuntimeError("ABI or scene self-test failed")
            if abs(initial["slider"] - args.depth / 100) > 0.05: raise RuntimeError("Stereo slider mismatch")
            observations.append(initial)
            tap("START")
            before = wait_for(lambda state: state["paused"] == 1)
            time.sleep(0.15)
            before = read()
            idle_path = capture("idle-paused")
            idle_bounds = bounds(idle_path)
            rpc.set_input(touch=(50, 160)); time.sleep(0.2); rpc.set_input(); time.sleep(0.15)
            after = read()
            if (after["pose_crc"], after["pose_ticks"], after["clip"]) != (before["pose_crc"], before["pose_ticks"], before["clip"]):
                raise RuntimeError("Touch changed the paused animation")
            tap("START")
            wait_for(lambda state: state["paused"] == 0)
            for button, index in (("A", 1), ("B", 2), ("X", 3), ("Y", 4)):
                tap(button, 0.25)
                value = wait_for(lambda state: state["clip"] == index)
                if value["source_crc"] != manifest["clips"][index]["crc32"]:
                    raise RuntimeError(f"{button} did not load the expected original clip")
                if not value["rendered_edges"]: raise RuntimeError("No original edges rendered")
                observations.append(value)
                capture(button.lower() + "-pose")
            tap("LEFT")
            wait_for(lambda state: state["facing"] == -1)
            tap("START")
            wait_for(lambda state: state["paused"] == 1)
            tap("DOWN")
            wait_for(lambda state: state["playing"] and state["working_index"] == 0)
            before_step = read()
            tap("UP")
            stepped = wait_for(lambda state: state["pose_ticks"] == before_step["pose_ticks"] + 1)
            time.sleep(0.15)
            paused_crc = read()["pose_crc"]
            time.sleep(0.25)
            if read()["pose_crc"] != paused_crc: raise RuntimeError("Pose advanced while paused")
            before_edges = read()["rendered_edges"]
            tap("L")
            wait_for(lambda state: state["rendered_edges"] != before_edges)
            before_pan = bounds(capture("before-pan"))
            rpc.set_input(circle_pad=(120, 0)); time.sleep(0.4); rpc.set_input(); time.sleep(0.15)
            after_pan = bounds(capture("after-pan"))
            if after_pan[0] - before_pan[0] < 4: raise RuntimeError("Circle Pad did not move the view")
            if read()["pose_crc"] != paused_crc: raise RuntimeError("View control modified original pose data")
            tap("R")
            centered = bounds(capture("centered"))
            if abs(centered[0] - before_pan[0]) > 1: raise RuntimeError("R did not reset the view")
            tap("L")
            wait_for(lambda state: state["rendered_edges"] == before_edges)
            tap("SELECT")
            wait_for(lambda state: state["clip"] == 0 and state["facing"] == 1 and not state["paused"])
            # Rewind the original UpperCut while paused and inspect every
            # source frame through the Attack end boundary, using buttons only.
            tap("A")
            wait_for(lambda state: state["clip"] == 1)
            tap("START")
            wait_for(lambda state: state["paused"] == 1)
            tap("DOWN")
            wait_for(lambda state: state["source_frame"] == 2000000000)
            windows = manifest["clips"][1]["attack_windows"]
            if not windows: raise RuntimeError("UpperCut has no original Attack data")
            last_checked_frame = max(window["end"] for window in windows) + 1
            frame_checks, seen_frames = [], set()
            highlight_checked = False
            for _ in range(200):
                before_step = read()
                tap("UP", 0.02)
                value = wait_for(lambda state: state["pose_ticks"] == before_step["pose_ticks"] + 1)
                source_frame = value["source_frame"]
                active = [w for w in windows if w["start"] <= source_frame <= w["end"]]
                expected_edges = sum(w["resolved_parts"] for w in active)
                if (value["active_attacks"], value["active_edges"]) != (len(active), expected_edges):
                    raise RuntimeError(f"Attack window mismatch at original frame {source_frame}")
                if source_frame not in seen_frames:
                    seen_frames.add(source_frame)
                    frame_checks.append({"source_frame":source_frame,"active_attacks":len(active),"active_edges":expected_edges})
                if source_frame == min(w["start"] for w in windows) and not highlight_checked:
                    path = capture("original-attack-window")
                    if attacking_pixels(path) < 20: raise RuntimeError("Active original edges were not highlighted")
                    highlight_checked = True
                if source_frame >= last_checked_frame:
                    if attacking_pixels(capture("after-attack-window")):
                        raise RuntimeError("Edges remain highlighted outside the original Attack window")
                    break
            else: raise RuntimeError("Could not step through original Attack window")
            expected_frames = set(range(manifest["clips"][1]["first"], last_checked_frame + 1))
            if seen_frames != expected_frames or not highlight_checked: raise RuntimeError("Original frame coverage incomplete")
            observations.append(value)
            tap("SELECT")
            wait_for(lambda state: state["clip"] == 0 and not state["paused"])
            stats = rpc.perf_stats()
            report = {"model": args.model, "slider_percent": args.depth,
                      "binary_sha256": sha256((app / "sf2-animation-lab.3dsx").read_bytes()),
                      "launch_mode": process.launch_mode,
                      "original_abi_golden_checks": ["lerp: passed on emulated 3DS", "rotation: passed on emulated 3DS"],
                      "scene_and_clip_checksums": "passed", "physical_clip_buttons": ["A", "B", "X", "Y"],
                      "facing_pause_replay_single_step": "passed", "touch_ignored": True,
                      "circle_pad_view_and_reset": "passed", "idle_geometry_bounds": idle_bounds,
                      "original_attack_windows":frame_checks,"attack_highlight_pixels":"passed",
                      "attack_data_sha256":manifest["attack_data_sha256"],
                      "lab_peak_heap_bytes": peak_heap, "emulator_stats": stats, "observations": observations,
                      "limitations": ["Diagnostic collision-geometry renderer; not the complete game",
                                      "Gesture clips do not implement damage, magic effects or projectiles",
                                      "Emulation does not establish real Old/New performance or stereo comfort"]}
            (checks / "report.json").write_text(json.dumps(report, indent=2) + "\n")
            print(f"PASS: original animation lab / {label}; ABI, source assets, buttons and screens; heap {peak_heap} bytes", flush=True)
        except Exception as error:
            (checks / "report.json").write_text(json.dumps({"status": "failed", "model": args.model,
                "slider_percent": args.depth, "error": str(error),
                "binary_sha256": sha256((app / "sf2-animation-lab.3dsx").read_bytes()),
                "observations": observations}, indent=2) + "\n")
            raise
        finally:
            if process is not None:
                try: rpc.set_input()
                except TimeoutError: pass
                process.terminate()
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait(timeout=5)


if __name__ == "__main__":
    main()
