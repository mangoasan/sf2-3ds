#!/usr/bin/env python3
"""Build and validate the recovered engine; snapshot only a complete pass."""
import argparse
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

from sf2_recovery import ROOT, sha256

# Producers of shared build artifacts or prepared XML/JSON files always run in
# Stage 1 sequentially before parallel consumers start.
STAGE1_NAMES = {
    "build-engine",
    "compile-scenes",
    "compile-models",
    "move-document",
    "attack-xml",
    "action-factory",
    "action-factory-hardfp",
    "item-data",
    "item-data-hardfp",
    "perk-document",
    "perk",
    "perk-hardfp",
    "build-lab",
    "build-fighter",
}

# Perk scripts isolate every temporary .so and sanitizer binary under
# build/recovery/tmp/<job>/ via sf2_recovery.temp_path, so softfp/hardfp
# variants can run concurrently with zero shared-file races.
ISOLATED_PERK_SCRIPTS = {
    "verify-perk-runtime.py",
    "verify-perk-numeric.py",
    "verify-perk-string.py",
    "verify-perk-queries.py",
    "verify-perk-context.py",
    "verify-perk-persistent.py",
    "verify-perk-handlers.py",
    "verify-perk-provider.py",
    "verify-perk-trigger.py",
    "verify-perk-events.py",
    "verify-perk-conditions.py",
    "verify-perk-modifiers.py",
    "verify-perk-expiration.py",
    "verify-perk-setmodframes.py",
    "verify-perk-modvariable.py",
    "verify-perk-setvariable.py",
    "verify-perk-setcooldown.py",
    "verify-perk-changeimpulse.py",
    "verify-perk-hiteffectscale.py",
    "verify-perk-additionaldamage.py",
    "verify-perk-disableinterval.py",
    "verify-perk-sethit.py",
    "verify-perk-addmagiccharge.py",
    "verify-perk-addbullets.py",
    "verify-perk-modinvisibility.py",
    "verify-perk-settactic.py",
    "verify-perk-provoke.py",
    "verify-perk-lifesteal.py",
    "verify-perk-modhealthchange.py",
    "verify-perk-applymodeffect.py",
    "verify-perk-modicon.py",
    "verify-perk-manager.py",
    "verify-perk-rating.py",
    "verify-fight-cooldown.py",
    "verify-fight-zoom.py",
    "verify-fight-shake.py",
    "verify-fight-pause-end.py",
    "verify-scene-timers.py",
    "verify-scene-visibility.py",
    "verify-sprite-dirty.py",
    "verify-camera-follow.py",
    "verify-camera-caller.py",
    "verify-scene-zoom.py",
    "verify-model-scene.py",
    "verify-pose-loop.py",
    "verify-input-keys.py",
    "verify-input-history.py",
    "verify-input-dispatch.py",
    "verify-input-dispatch-absent.py",
    "verify-input-round-start.py",
    "verify-model-frame.py",
    "verify-model-frame-prelude.py",
    "verify-model-animation-play.py",
    "verify-model-update-play.py",
    "verify-model-pending-set.py",
    "verify-move-transition.py",
    "verify-move-select.py",
    "verify-move-conditions.py",
    "verify-move-conditions-name.py",
    "verify-move-conditions-round.py",
    "verify-move-conditions-numeric.py",
    "verify-move-inner.py",
    "verify-move-model-conditions.py",
    "verify-move-event.py",
    "verify-move-event-animation.py",
    "verify-move-event-hit.py",
    "verify-move-event-mod-expires.py",
    "verify-move-context-animation.py",
    "verify-move-context-prepare.py",
    "verify-move-context-fight.py",
    "verify-move-context-manager.py",
    "verify-move-candidate-producer.py",
    "verify-move-action-producer.py",
    "verify-move-event-dispatch.py",
    "verify-move-manager-update.py",
    "verify-move-registration.py",
    "verify-move-points.py",
    "verify-move-sound.py",
    "verify-fight-cycle.py",
    "verify-fight-pack.py",
    "verify-fight-enemy.py",
    "verify-fight-hit.py",
    "verify-fight-round.py",
    "verify-fight-ai.py",
    "verify-perk-ownership.py",
}

# Longest-jobs-first scheduling weights (measured seconds) to avoid straggler tails.
WEIGHTS = {
    "perk-setvariable": 260, "perk-setvariable-hardfp": 260,
    "perk-modvariable": 140, "perk-modvariable-hardfp": 140,
    "animation-align": 120,
    "perk-disableinterval": 110, "perk-disableinterval-hardfp": 110,
    "perk-sethit": 100, "perk-sethit-hardfp": 100,
    "perk-conditions": 95, "perk-conditions-hardfp": 95,
    "perk-additionaldamage": 90, "perk-additionaldamage-hardfp": 90,
    "animation-wall": 90,
    "perk-hiteffectscale": 85, "perk-hiteffectscale-hardfp": 85,
    "perk-modifiers": 80, "perk-modifiers-hardfp": 80,
    "perk-addbullets": 80, "perk-addbullets-hardfp": 80,
    "perk-addmagiccharge": 75, "perk-addmagiccharge-hardfp": 75,
    "perk-setmodframes": 70, "perk-setmodframes-hardfp": 70,
    "perk-setcooldown": 65, "perk-setcooldown-hardfp": 65,
    "perk-settactic": 65, "perk-settactic-hardfp": 65,
    "perk-changeimpulse": 60, "perk-changeimpulse-hardfp": 60,
    "perk-modinvisibility": 50, "perk-modinvisibility-hardfp": 50,
    "perk-expiration": 45, "perk-expiration-hardfp": 45,
    "perk-provoke": 38, "perk-provoke-hardfp": 38,
    "perk-lifesteal": 26, "perk-lifesteal-hardfp": 26,
    "perk-modhealthchange": 26, "perk-modhealthchange-hardfp": 26,
    "perk-applymodeffect": 30, "perk-applymodeffect-hardfp": 30,
    "perk-modicon": 45, "perk-modicon-hardfp": 45,
    "perk-manager": 10, "perk-manager-hardfp": 10,
    "perk-rating": 12, "perk-rating-hardfp": 12,
    "fight-cooldown": 20, "fight-cooldown-hardfp": 20,
    "fight-zoom": 5, "fight-zoom-hardfp": 5,
    "fight-shake": 5, "fight-shake-hardfp": 5,
    "fight-pause-end": 5, "fight-pause-end-hardfp": 5,
    "scene-timers": 5, "scene-timers-hardfp": 5,
    "scene-visibility": 5, "scene-visibility-hardfp": 5,
    "sprite-dirty": 8, "sprite-dirty-hardfp": 8,
    "camera-follow": 12, "camera-follow-hardfp": 12,
    "camera-caller": 12, "camera-caller-hardfp": 12,
    "scene-zoom": 12, "scene-zoom-hardfp": 12,
    "model-scene": 12, "model-scene-hardfp": 12,
    "pose-loop": 20, "pose-loop-hardfp": 20,
    "input-dispatch": 80, "input-dispatch-hardfp": 80,
    "input-dispatch-absent": 30, "input-dispatch-absent-hardfp": 30,
    "input-round-start": 20, "input-round-start-hardfp": 20,
    "model-frame": 40, "model-frame-hardfp": 40,
    "model-frame-prelude": 45, "model-frame-prelude-hardfp": 45,
    "model-animation-play": 60, "model-animation-play-hardfp": 60,
    "model-update-play": 90, "model-update-play-hardfp": 90,
    "model-pending-set": 60, "model-pending-set-hardfp": 60,
    "move-transition": 15, "move-transition-hardfp": 15,
    "move-select": 30, "move-select-hardfp": 30,
    "move-conditions": 25, "move-conditions-hardfp": 25,
    "move-conditions-name": 15, "move-conditions-name-hardfp": 15,
    "move-conditions-round": 15, "move-conditions-round-hardfp": 15,
    "move-conditions-numeric": 10, "move-conditions-numeric-hardfp": 10,
    "move-inner": 30, "move-inner-hardfp": 30,
    "move-model-conditions": 30, "move-model-conditions-hardfp": 30,
    "move-event": 40, "move-event-hardfp": 40,
    "move-event-animation": 30, "move-event-animation-hardfp": 30,
    "move-event-hit": 30, "move-event-hit-hardfp": 30,
    "move-event-mod-expires": 10, "move-event-mod-expires-hardfp": 10,
    "move-context-animation": 30, "move-context-animation-hardfp": 30,
    "move-context-prepare": 30, "move-context-prepare-hardfp": 30,
    "move-context-fight": 30, "move-context-fight-hardfp": 30,
    "move-context-manager": 30, "move-context-manager-hardfp": 30,
    "move-candidate-producer": 30, "move-candidate-producer-hardfp": 30,
    "move-action-producer": 30, "move-action-producer-hardfp": 30,
    "move-event-dispatch": 30, "move-event-dispatch-hardfp": 30,
    "move-manager-update": 30, "move-manager-update-hardfp": 30,
    "move-registration": 230, "move-registration-hardfp": 230,
    "move-points": 170, "move-points-hardfp": 170,
    "move-sound": 190, "move-sound-hardfp": 190,
    "fight-cycle": 700, "fight-cycle-hardfp": 700,
    "fight-pack": 480, "fight-pack-hardfp": 480, "fighter-preview-fight-pack": 200,
    "fight-enemy": 900, "fight-enemy-hardfp": 900, "fighter-preview-fight-enemy": 520,
    "fight-hit": 1100, "fight-hit-hardfp": 1100, "fighter-preview-fight-hit": 600,
    "fight-round": 1400, "fight-round-hardfp": 1400, "fighter-preview-fight-round": 800,
    "fight-ai": 1500, "fight-ai-hardfp": 1500, "fighter-preview-fight-ai": 700,
    # measured 18 December under the full load; the three variants of one script run one after another
    "fight-perks": 1700, "fight-perks-hardfp": 1500, "fighter-preview-fight-perks": 900,
    "fight-battles": 1600, "fight-battles-hardfp": 960, "fighter-preview-fight-battles": 700,
    "fight-tactic-table": 1500, "fight-tactic-table-hardfp": 1500, "fighter-preview-fight-tactic-table": 600,
    "fight-weapons": 1500, "fight-weapons-hardfp": 1500, "fight-triggers": 1600, "fight-triggers-hardfp": 1600,
    "fight-children": 1500, "fight-children-hardfp": 1500, "difficulty": 400, "quests": 300, "act-pack": 300,
    "fighter-preview-model": 12,
    "fighter-preview-pose-loop": 20,
}


# The game around the fights: the port against the original data read by another parser, two of them against the ARM code.
GAME_CHECKS = ("model-join", "fight-player", "difficulty", "data-files", "film", "story", "shop", "rewards", "perk-tree", "achievements", "battle-rules", "model-repeats", "zones", "forge", "magic-ring")


# The matrix and its audit: some reports record them, no result depends on
# them; check-engine is pinned by workflow_sha256, the audit by the snapshot.
WORKFLOW = frozenset(("tools/check-engine.py", "tools/audit-engine-checkpoint.py"))
# Inputs that every check depends on without naming them.
GLOBAL_INPUTS = ("tools/sf2_recovery.py", "tools/build-engine-armv6k")
ENGINE_ELFS = ("build/recovery/armv6k/sf2-animation-armv6k.elf", "build/recovery/armv6k/sf2-engine-hardfp.elf")
# Checks of code linked into an application depend on its built ELF.
APPLICATION_ELFS = {
    "fighter-preview-": "build/fighter-preview/sf2-fighter-preview.elf",
    "animation-lab-": "build/animation-lab/sf2-animation-lab.elf",
    "rotation-lab": "build/animation-lab/sf2-animation-lab.elf",
    "attack-lab": "build/animation-lab/sf2-animation-lab.elf",
}
# Objects next to the ELFs (copied by the builds). A report that ran code of an ELF
# records the objects of the engine modules it compiled and the support objects;
# an ELF that only gained new modules (new objects) leaves those reports valid.
OBJECT_DIRS = ("build/recovery/armv6k", "build/fighter-preview/obj")
FIGHTER_ELF = "build/fighter-preview/sf2-fighter-preview.elf"
MAKEFILES = ("engine/Makefile", "fighter/Makefile")
ELF_KEYS = ("arm_elf_sha256", "armv6k_elf_sha256")
MODULE_RULE = re.compile(r"^\$\(OUT\)/[a-z0-9_]+\.o: src/[a-z0-9_]+\.c\b")


def build_recipe(rel, text=None, blank_lines=False):
    """A Makefile without its module list, its per-module compile rules and empty lines.

    The module list only adds objects; what a module rule compiles is pinned by
    the object itself. Flags, link rules and the rest stay. blank_lines gives the
    hash that snapshots up to 0557ea4 recorded (a new rule added an empty line)."""
    out, skip = [], False
    for line in ((ROOT / rel).read_text() if text is None else text).splitlines():
        if skip and line.startswith("\t"):
            skip = False
            continue
        skip = False
        if line.startswith("ENGINE_NAMES :="):
            continue
        if MODULE_RULE.match(line):
            skip = True
            continue
        if not line.strip() and not blank_lines:
            continue
        out.append(line)
    return hashlib_sha256("\n".join(out).encode())


def runs_elf(name, data):
    return any(k in data for k in ELF_KEYS) or name.startswith("fighter-preview-") or \
        str(data.get("artifact", "")).endswith(".elf")


def object_inputs(name, data):
    """Hashes of the objects a report depends on; {} for a report that ran no ELF code."""
    if not runs_elf(name, data):
        return {}
    recorded = {**data.get("source_hashes", {}), **data.get("implementation_sha256", {})}
    modules = {Path(p).stem for p in recorded if p.startswith("engine/src/") and p.endswith(".c")}
    dirs = OBJECT_DIRS if name.startswith("fighter-preview-") else OBJECT_DIRS[:1]
    found = {}
    for directory in dirs:
        for path in sorted((ROOT / directory).glob("*.o")):
            stem = path.stem[5:] if path.stem.startswith("hard_") else path.stem
            module = (ROOT / "engine/src" / (stem + ".c")).is_file()
            if stem == "main" or (module and modules and stem not in modules):
                continue
            found[path.relative_to(ROOT).as_posix()] = sha256(path.read_bytes())
    found.update({rel + "#recipe": build_recipe(rel) for rel in MAKEFILES})
    return found


IMPORT = re.compile(r"^\s*(?:from\s+([A-Za-z_][\w]*)\s+import|import\s+([A-Za-z_][\w, ]*))", re.M)
TOOL_PATH = re.compile(r"tools/([\w.-]+\.py)")


def script_inputs(script):
    """The verifier and the tools/ modules it loads, transitively."""
    found, todo = set(), ["tools/" + script]
    while todo:
        rel = todo.pop()
        if rel in found or rel in WORKFLOW or not (ROOT / rel).is_file():
            continue
        found.add(rel)
        text = (ROOT / rel).read_text(errors="replace")
        names = [m.group(1) or m.group(2) for m in IMPORT.finditer(text)]
        for group in names:
            for name in group.split(","):
                name = name.strip().split(" ")[0]
                if name and (ROOT / "tools" / (name + ".py")).is_file():
                    todo.append("tools/" + name + ".py")
        todo += ["tools/" + m.group(1) for m in TOOL_PATH.finditer(text)]
    return found


class Reuse:
    """Decides which stage-2 checks may keep the report of the last snapshot.

    A report is reused only when every file it records in implementation_sha256
    and source_hashes still has the recorded SHA-256, when the verifier and the
    tools/ modules it loads equal those of the snapshot (recorded in the
    manifest, or taken from the Git commit of the snapshot), when the global
    inputs are unchanged, and, for checks inside an application, when the
    application ELF equals the snapshot artifact. Anything else runs again."""

    def __init__(self, folder=None):
        self.folder = (ROOT / folder) if folder else ROOT / "docs/recovery"
        self.base = self.folder / "engine-validation.json"
        self.manifest = json.loads(self.base.read_text())
        self.commit = subprocess.run(["git", "log", "-1", "--format=%H", "--", "docs/recovery/engine-validation.json"],
                                     cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        committed = subprocess.run(["git", "show", f"{self.commit}:docs/recovery/engine-validation.json"], cwd=ROOT,
                                   capture_output=True, check=True).stdout
        self.from_git = "report_inputs" not in self.manifest
        if folder and self.from_git:
            raise SystemExit(f"--base {folder}: no inputs of the reports are recorded there")
        if self.from_git and committed != self.base.read_bytes():
            raise SystemExit("--incremental: docs/recovery/engine-validation.json is not committed; run the full matrix")
        self.cache = {}

    def base_hash(self, rel):
        if rel not in self.cache:
            got = subprocess.run(["git", "show", f"{self.commit}:{rel}"], cwd=ROOT, capture_output=True)
            self.cache[rel] = hashlib_sha256(got.stdout) if got.returncode == 0 else None
        return self.cache[rel]

    def same_recipe(self, rel, recorded, now):
        """The snapshot recorded the hash with empty lines: compare its Makefile itself."""
        got = subprocess.run(["git", "show", f"{self.commit}:{rel}"], cwd=ROOT, capture_output=True, text=True)
        return got.returncode == 0 and build_recipe(rel, got.stdout, blank_lines=True) == recorded and \
            build_recipe(rel, got.stdout) == now

    def why_not(self, name, report, script):
        digest = self.manifest["reports"].get(report)
        saved = self.folder / report
        if not digest or not saved.is_file() or sha256(saved.read_bytes()) != digest:
            return "no report in the snapshot"
        data = json.loads(saved.read_text())
        if data.get("status", "pass") not in ("pass", "passed"):
            return "report did not pass"
        recorded = {**data.get("source_hashes", {}), **data.get("implementation_sha256", {})}
        inputs = self.manifest.get("report_inputs", {}).get(report)
        objects = {k: v for k, v in (inputs or {}).items() if k.endswith((".o", "#recipe"))}
        for rel, h in recorded.items():
            if rel in WORKFLOW or (objects and rel in MAKEFILES):
                continue
            if not (ROOT / rel).is_file() or sha256((ROOT / rel).read_bytes()) != h:
                return "changed " + rel
        if objects:
            for rel, h in objects.items():
                now = build_recipe(rel[:-len("#recipe")]) if rel.endswith("#recipe") else \
                    (sha256((ROOT / rel).read_bytes()) if (ROOT / rel).is_file() else None)
                if now != h and not (rel.endswith("#recipe") and self.same_recipe(rel[:-len("#recipe")], h, now)):
                    return "changed " + rel
            for prefix, elf in APPLICATION_ELFS.items():
                if elf != FIGHTER_ELF and name.startswith(prefix) and \
                        sha256((ROOT / elf).read_bytes()) != self.manifest["artifacts"].get(elf):
                    return "changed " + elf
            for rel in sorted(set(GLOBAL_INPUTS) | script_inputs(script)):
                if inputs.get(rel) is None or sha256((ROOT / rel).read_bytes()) != inputs.get(rel):
                    return "changed " + rel
            return None
        for rel in sorted(set(GLOBAL_INPUTS) | script_inputs(script)):
            before = inputs.get(rel) if inputs is not None else self.base_hash(rel)
            if before is None or sha256((ROOT / rel).read_bytes()) != before:
                return "changed " + rel
        for prefix, elf in APPLICATION_ELFS.items():
            if name.startswith(prefix) and sha256((ROOT / elf).read_bytes()) != self.manifest["artifacts"].get(elf):
                return "changed " + elf
        # A report that ran code of the ARM11 engine ELF holds only for that ELF.
        engines = {sha256((ROOT / elf).read_bytes()) for elf in ENGINE_ELFS if (ROOT / elf).is_file()}
        for key in ("arm_elf_sha256", "armv6k_elf_sha256"):
            if key in data and not name.startswith(tuple(APPLICATION_ELFS)) and data[key] not in engines:
                return "changed engine ELF (" + key + ")"
        return None


def hashlib_sha256(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


def main():
    default_jobs = max(1, os.cpu_count() or 1)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-lab", action="store_true", help="also build/audit the 3DS application ELF")
    parser.add_argument("--snapshot", action="store_true", help="save passing reports to docs/recovery")
    parser.add_argument("-j", "--jobs", type=int, default=default_jobs,
                        help=f"parallel worker count for independent checks (default: {default_jobs}; use 1 for sequential)")
    parser.add_argument("--incremental", action="store_true",
                        help="run again only the stage-2 checks whose recorded inputs changed since the last snapshot")
    parser.add_argument("--plan", action="store_true",
                        help="with --incremental: print which checks would run again and why, run nothing")
    parser.add_argument("--keep-going", action="store_true",
                        help="after a failed stage-2 check run the others too; the matrix still fails and publishes nothing, "
                             "the reports that passed go to build/recovery/partial, each as soon as it passed")
    parser.add_argument("--base", metavar="FOLDER",
                        help="with --incremental: the reports to start from, instead of the last snapshot in docs/recovery (build/recovery/partial "
                             "after a matrix that failed or was stopped)")
    parser.add_argument("--collect", metavar="LOG",
                        help="run nothing: put the reports of the checks this log calls passed into build/recovery/partial (refused if a source is newer than the log's reports)")
    args = parser.parse_args()
    if args.jobs < 1:
        raise SystemExit("--jobs must be >= 1")

    output = ROOT / "build/recovery"
    logs = output / "checks"
    logs.mkdir(parents=True, exist_ok=True)
    tmp_root = output / "tmp"
    if tmp_root.exists():
        shutil.rmtree(tmp_root)

    python = sys.executable
    jobs = [
        ("build-engine", [str(ROOT / "tools/build-engine-armv6k")], None, None),
        ("compile-scenes", [python, "tools/compile-scenes.py"], None, None),
        ("compile-models", [python, "tools/compile-models.py"], None, None),
    ]
    for stem, script, arguments in (
        ("animation", "verify-animation.py", []),
        ("animation-hardfp", "verify-animation.py", ["--hard-float", "--arm-elf", "build/recovery/armv6k/sf2-engine-hardfp.elf"]),
        ("scene", "verify-scenes.py", []), ("working-animation", "verify-working-animation.py", []),
        ("animation-step", "verify-animation-step.py", []), ("animation-mirror", "verify-animation-mirror.py", []),
        ("animation-align", "verify-animation-align.py", []), ("animation-player", "verify-animation-player.py", []),
        ("animation-player-hardfp", "verify-animation-player.py", ["--hard-float"]),
        ("animation-wall", "verify-animation-wall.py", []), ("interval", "verify-intervals.py", []),
        ("rotation", "verify-rotation.py", []), ("rotation-hardfp", "verify-rotation.py", ["--hard-float"]),
        ("move", "verify-moves.py", []), ("move-document", "verify-move-document.py", []),
        ("attack-xml", "verify-attack-xml.py", []), ("attack", "verify-attacks.py", []),
        ("attack-hardfp", "verify-attacks.py", ["--hard-float"]),
        ("interval-dispatch", "trace-interval-dispatch.py", ["--portable"]),
        ("interval-dispatch-hardfp", "trace-interval-dispatch.py", ["--portable", "--hard-float"]),
        ("action-base", "verify-action-base.py", []),
        ("action-base-hardfp", "verify-action-base.py", ["--hard-float"]),
        ("action-dispatch", "verify-action-dispatch.py", []),
        ("action-dispatch-hardfp", "verify-action-dispatch.py", ["--hard-float"]),
        ("action-factory", "verify-action-factory.py", []),
        ("action-factory-hardfp", "verify-action-factory.py", ["--hard-float"]),
        ("bullets", "verify-bullets.py", []),
        ("bullets-hardfp", "verify-bullets.py", ["--hard-float"]),
        ("item", "verify-items.py", []),
        ("item-hardfp", "verify-items.py", ["--hard-float"]),
        ("item-resolve", "verify-item-resolution.py", []),
        ("item-resolve-hardfp", "verify-item-resolution.py", ["--hard-float"]),
        ("item-data", "verify-item-data.py", []),
        ("item-data-hardfp", "verify-item-data.py", ["--hard-float"]),
        ("model-assets", "verify-model-assets.py", []),
        ("model-assets-hardfp", "verify-model-assets.py", ["--hard-float"]),
        ("perk-document", "verify-perk-document.py", []),
        ("perk", "verify-perks.py", []),
        ("perk-hardfp", "verify-perks.py", ["--hard-float"]),
        ("perk-runtime", "verify-perk-runtime.py", []),
        ("perk-runtime-hardfp", "verify-perk-runtime.py", ["--hard-float"]),
        ("perk-numeric", "verify-perk-numeric.py", []),
        ("perk-numeric-hardfp", "verify-perk-numeric.py", ["--hard-float"]),
        ("perk-string", "verify-perk-string.py", []),
        ("perk-string-hardfp", "verify-perk-string.py", ["--hard-float"]),
        ("perk-queries", "verify-perk-queries.py", []),
        ("perk-queries-hardfp", "verify-perk-queries.py", ["--hard-float"]),
        ("perk-context", "verify-perk-context.py", []),
        ("perk-context-hardfp", "verify-perk-context.py", ["--hard-float"]),
        ("perk-persistent", "verify-perk-persistent.py", []),
        ("perk-persistent-hardfp", "verify-perk-persistent.py", ["--hard-float"]),
        ("perk-handlers", "verify-perk-handlers.py", []),
        ("perk-handlers-hardfp", "verify-perk-handlers.py", ["--hard-float"]),
        ("perk-provider", "verify-perk-provider.py", []),
        ("perk-provider-hardfp", "verify-perk-provider.py", ["--hard-float"]),
        ("perk-trigger", "verify-perk-trigger.py", []),
        ("perk-trigger-hardfp", "verify-perk-trigger.py", ["--hard-float"]),
        ("perk-events", "verify-perk-events.py", []),
        ("perk-events-hardfp", "verify-perk-events.py", ["--hard-float"]),
        ("perk-conditions", "verify-perk-conditions.py", []),
        ("perk-conditions-hardfp", "verify-perk-conditions.py", ["--hard-float"]),
        ("perk-modifiers", "verify-perk-modifiers.py", []),
        ("perk-modifiers-hardfp", "verify-perk-modifiers.py", ["--hard-float"]),
        ("perk-expiration", "verify-perk-expiration.py", []),
        ("perk-expiration-hardfp", "verify-perk-expiration.py", ["--hard-float"]),
        ("perk-setmodframes", "verify-perk-setmodframes.py", []),
        ("perk-setmodframes-hardfp", "verify-perk-setmodframes.py", ["--hard-float"]),
        ("perk-modvariable", "verify-perk-modvariable.py", []),
        ("perk-modvariable-hardfp", "verify-perk-modvariable.py", ["--hard-float"]),
        ("perk-setvariable", "verify-perk-setvariable.py", []),
        ("perk-setvariable-hardfp", "verify-perk-setvariable.py", ["--hard-float"]),
        ("perk-setcooldown", "verify-perk-setcooldown.py", []),
        ("perk-setcooldown-hardfp", "verify-perk-setcooldown.py", ["--hard-float"]),
        ("perk-changeimpulse", "verify-perk-changeimpulse.py", []),
        ("perk-changeimpulse-hardfp", "verify-perk-changeimpulse.py", ["--hard-float"]),
        ("perk-hiteffectscale", "verify-perk-hiteffectscale.py", []),
        ("perk-hiteffectscale-hardfp", "verify-perk-hiteffectscale.py", ["--hard-float"]),
        ("perk-additionaldamage", "verify-perk-additionaldamage.py", []),
        ("perk-additionaldamage-hardfp", "verify-perk-additionaldamage.py", ["--hard-float"]),
        ("perk-disableinterval", "verify-perk-disableinterval.py", []),
        ("perk-disableinterval-hardfp", "verify-perk-disableinterval.py", ["--hard-float"]),
        ("perk-sethit", "verify-perk-sethit.py", []),
        ("perk-sethit-hardfp", "verify-perk-sethit.py", ["--hard-float"]),
        ("perk-addmagiccharge", "verify-perk-addmagiccharge.py", []),
        ("perk-addmagiccharge-hardfp", "verify-perk-addmagiccharge.py", ["--hard-float"]),
        ("perk-addbullets", "verify-perk-addbullets.py", []),
        ("perk-addbullets-hardfp", "verify-perk-addbullets.py", ["--hard-float"]),
        ("perk-modinvisibility", "verify-perk-modinvisibility.py", []),
        ("perk-modinvisibility-hardfp", "verify-perk-modinvisibility.py", ["--hard-float"]),
        ("perk-settactic", "verify-perk-settactic.py", []),
        ("perk-settactic-hardfp", "verify-perk-settactic.py", ["--hard-float"]),
        ("perk-provoke", "verify-perk-provoke.py", []),
        ("perk-provoke-hardfp", "verify-perk-provoke.py", ["--hard-float"]),
        ("perk-lifesteal", "verify-perk-lifesteal.py", []),
        ("perk-lifesteal-hardfp", "verify-perk-lifesteal.py", ["--hard-float"]),
        ("perk-modhealthchange", "verify-perk-modhealthchange.py", []),
        ("perk-modhealthchange-hardfp", "verify-perk-modhealthchange.py", ["--hard-float"]),
        ("perk-applymodeffect", "verify-perk-applymodeffect.py", []),
        ("perk-applymodeffect-hardfp", "verify-perk-applymodeffect.py", ["--hard-float"]),
        ("perk-modicon", "verify-perk-modicon.py", []),
        ("perk-modicon-hardfp", "verify-perk-modicon.py", ["--hard-float"]),
        ("perk-manager", "verify-perk-manager.py", []),
        ("perk-manager-hardfp", "verify-perk-manager.py", ["--hard-float"]),
        ("perk-rating", "verify-perk-rating.py", []),
        ("perk-rating-hardfp", "verify-perk-rating.py", ["--hard-float"]),
        ("fight-cooldown", "verify-fight-cooldown.py", []),
        ("fight-cooldown-hardfp", "verify-fight-cooldown.py", ["--hard-float"]),
        ("fight-zoom", "verify-fight-zoom.py", []),
        ("fight-zoom-hardfp", "verify-fight-zoom.py", ["--hard-float"]),
        ("fight-shake", "verify-fight-shake.py", []),
        ("fight-shake-hardfp", "verify-fight-shake.py", ["--hard-float"]),
        ("fight-pause-end", "verify-fight-pause-end.py", []),
        ("fight-pause-end-hardfp", "verify-fight-pause-end.py", ["--hard-float"]),
        ("scene-timers", "verify-scene-timers.py", []),
        ("scene-timers-hardfp", "verify-scene-timers.py", ["--hard-float"]),
        ("scene-visibility", "verify-scene-visibility.py", []),
        ("scene-visibility-hardfp", "verify-scene-visibility.py", ["--hard-float"]),
        ("sprite-dirty", "verify-sprite-dirty.py", []),
        ("sprite-dirty-hardfp", "verify-sprite-dirty.py", ["--hard-float"]),
        ("camera-follow", "verify-camera-follow.py", []),
        ("camera-follow-hardfp", "verify-camera-follow.py", ["--hard-float"]),
        ("camera-caller", "verify-camera-caller.py", []),
        ("camera-caller-hardfp", "verify-camera-caller.py", ["--hard-float"]),
        ("scene-zoom", "verify-scene-zoom.py", []),
        ("scene-zoom-hardfp", "verify-scene-zoom.py", ["--hard-float"]),
        ("model-scene", "verify-model-scene.py", []),
        ("model-scene-hardfp", "verify-model-scene.py", ["--hard-float"]),
        ("pose-loop", "verify-pose-loop.py", []),
        ("pose-loop-hardfp", "verify-pose-loop.py", ["--hard-float"]),
        ("input-keys", "verify-input-keys.py", []),
        ("input-keys-hardfp", "verify-input-keys.py", ["--hard-float"]),
        ("input-history", "verify-input-history.py", []),
        ("input-history-hardfp", "verify-input-history.py", ["--hard-float"]),
        ("input-dispatch", "verify-input-dispatch.py", []),
        ("input-dispatch-hardfp", "verify-input-dispatch.py", ["--hard-float"]),
        ("input-dispatch-absent", "verify-input-dispatch-absent.py", []),
        ("input-dispatch-absent-hardfp", "verify-input-dispatch-absent.py", ["--hard-float"]),
        ("input-round-start", "verify-input-round-start.py", []),
        ("input-round-start-hardfp", "verify-input-round-start.py", ["--hard-float"]),
        ("model-frame", "verify-model-frame.py", []),
        ("model-frame-hardfp", "verify-model-frame.py", ["--hard-float"]),
        ("model-frame-prelude", "verify-model-frame-prelude.py", []),
        ("model-frame-prelude-hardfp", "verify-model-frame-prelude.py", ["--hard-float"]),
        ("model-animation-play", "verify-model-animation-play.py", []),
        ("model-animation-play-hardfp", "verify-model-animation-play.py", ["--hard-float"]),
        ("model-update-play", "verify-model-update-play.py", []),
        ("model-update-play-hardfp", "verify-model-update-play.py", ["--hard-float"]),
        ("model-pending-set", "verify-model-pending-set.py", []),
        ("model-pending-set-hardfp", "verify-model-pending-set.py", ["--hard-float"]),
        ("move-transition", "verify-move-transition.py", []),
        ("move-transition-hardfp", "verify-move-transition.py", ["--hard-float"]),
        ("move-select", "verify-move-select.py", []),
        ("move-select-hardfp", "verify-move-select.py", ["--hard-float"]),
        ("move-conditions", "verify-move-conditions.py", []),
        ("move-conditions-hardfp", "verify-move-conditions.py", ["--hard-float"]),
        ("move-conditions-name", "verify-move-conditions-name.py", []),
        ("move-conditions-name-hardfp", "verify-move-conditions-name.py", ["--hard-float"]),
        ("move-conditions-round", "verify-move-conditions-round.py", []),
        ("move-conditions-round-hardfp", "verify-move-conditions-round.py", ["--hard-float"]),
        ("move-conditions-numeric", "verify-move-conditions-numeric.py", []),
        ("move-conditions-numeric-hardfp", "verify-move-conditions-numeric.py", ["--hard-float"]),
        ("move-inner", "verify-move-inner.py", []),
        ("move-inner-hardfp", "verify-move-inner.py", ["--hard-float"]),
        ("move-model-conditions", "verify-move-model-conditions.py", []),
        ("move-model-conditions-hardfp", "verify-move-model-conditions.py", ["--hard-float"]),
        ("move-event", "verify-move-event.py", []),
        ("move-event-hardfp", "verify-move-event.py", ["--hard-float"]),
        ("move-event-animation", "verify-move-event-animation.py", []),
        ("move-event-animation-hardfp", "verify-move-event-animation.py", ["--hard-float"]),
        ("move-event-hit", "verify-move-event-hit.py", []),
        ("move-event-hit-hardfp", "verify-move-event-hit.py", ["--hard-float"]),
        ("move-event-mod-expires", "verify-move-event-mod-expires.py", []),
        ("move-event-mod-expires-hardfp", "verify-move-event-mod-expires.py", ["--hard-float"]),
        ("move-context-animation", "verify-move-context-animation.py", []),
        ("move-context-animation-hardfp", "verify-move-context-animation.py", ["--hard-float"]),
        ("move-context-prepare", "verify-move-context-prepare.py", []),
        ("move-context-prepare-hardfp", "verify-move-context-prepare.py", ["--hard-float"]),
        ("move-context-fight", "verify-move-context-fight.py", []),
        ("move-context-fight-hardfp", "verify-move-context-fight.py", ["--hard-float"]),
        ("move-context-manager", "verify-move-context-manager.py", []),
        ("move-context-manager-hardfp", "verify-move-context-manager.py", ["--hard-float"]),
        ("move-candidate-producer", "verify-move-candidate-producer.py", []),
        ("move-candidate-producer-hardfp", "verify-move-candidate-producer.py", ["--hard-float"]),
        ("move-action-producer", "verify-move-action-producer.py", []),
        ("move-action-producer-hardfp", "verify-move-action-producer.py", ["--hard-float"]),
        ("move-event-dispatch", "verify-move-event-dispatch.py", []),
        ("move-event-dispatch-hardfp", "verify-move-event-dispatch.py", ["--hard-float"]),
        ("move-manager-update", "verify-move-manager-update.py", []),
        ("move-manager-update-hardfp", "verify-move-manager-update.py", ["--hard-float"]),
        ("move-registration", "verify-move-registration.py", []),
        ("move-registration-hardfp", "verify-move-registration.py", ["--hard-float"]),
        ("move-points", "verify-move-points.py", []),
        ("move-points-hardfp", "verify-move-points.py", ["--hard-float"]),
        ("move-sound", "verify-move-sound.py", []),
        ("move-sound-hardfp", "verify-move-sound.py", ["--hard-float"]),
        ("fight-cycle", "verify-fight-cycle.py", []),
        ("fight-cycle-hardfp", "verify-fight-cycle.py", ["--hard-float"]),
        ("fight-pack", "verify-fight-pack.py", []),
        ("fight-pack-hardfp", "verify-fight-pack.py", ["--hard-float"]),
        ("fight-enemy", "verify-fight-enemy.py", []),
        ("fight-enemy-hardfp", "verify-fight-enemy.py", ["--hard-float"]),
        ("fight-hit", "verify-fight-hit.py", []),
        ("fight-hit-hardfp", "verify-fight-hit.py", ["--hard-float"]),
        ("fight-round", "verify-fight-round.py", []),
        ("fight-round-hardfp", "verify-fight-round.py", ["--hard-float"]),
        ("fight-ai", "verify-fight-ai.py", []),
        ("fight-ai-hardfp", "verify-fight-ai.py", ["--hard-float"]),
        ("fight-labels", "verify-fight-labels.py", []),
        ("fight-labels-hardfp", "verify-fight-labels.py", ["--hard-float"]),
        ("fight-bars", "verify-fight-bars.py", []),
        ("fight-bars-hardfp", "verify-fight-bars.py", ["--hard-float"]),
        ("fight-timer", "verify-fight-timer.py", []),
        ("fight-timer-hardfp", "verify-fight-timer.py", ["--hard-float"]),
        ("fight-marks", "verify-fight-marks.py", []),
        ("fight-marks-hardfp", "verify-fight-marks.py", ["--hard-float"]),
        ("fight-panel", "verify-fight-panel.py", []),
        ("fight-panel-hardfp", "verify-fight-panel.py", ["--hard-float"]),
        ("fight-messages", "verify-fight-messages.py", []),
        ("fight-messages-hardfp", "verify-fight-messages.py", ["--hard-float"]),
        ("fight-names", "verify-fight-names.py", []),
        ("fight-names-hardfp", "verify-fight-names.py", ["--hard-float"]),
        ("sound-mixer", "verify-sound-mixer.py", []),
        ("sound-mixer-hardfp", "verify-sound-mixer.py", ["--hard-float"]),
        ("fight-camera", "verify-fight-camera.py", []),
        ("fight-camera-hardfp", "verify-fight-camera.py", ["--hard-float"]),
        ("fight-results", "verify-fight-results.py", []),
        ("fight-results-hardfp", "verify-fight-results.py", ["--hard-float"]),
        ("fight-style", "verify-fight-style.py", []),
        ("fight-style-hardfp", "verify-fight-style.py", ["--hard-float"]),
        ("fight-sparks", "verify-fight-sparks.py", []),
        ("fight-sparks-hardfp", "verify-fight-sparks.py", ["--hard-float"]),
        ("scene-effects", "verify-scene-effects.py", []),
        ("scene-effects-hardfp", "verify-scene-effects.py", ["--hard-float"]),
        ("fight-arrow", "verify-fight-arrow.py", []),
        ("fight-arrow-hardfp", "verify-fight-arrow.py", ["--hard-float"]),
        ("fight-perks", "verify-fight-perks.py", []),
        ("fight-perks-hardfp", "verify-fight-perks.py", ["--hard-float"]),
        ("fight-battles", "verify-fight-battles.py", []),
        ("fight-battles-hardfp", "verify-fight-battles.py", ["--hard-float"]),
        ("fight-tactic-table", "verify-fight-tactic-table.py", []),
        ("fight-tactic-table-hardfp", "verify-fight-tactic-table.py", ["--hard-float"]),
        ("perk-ownership", "verify-perk-ownership.py", []),
        ("perk-ownership-hardfp", "verify-perk-ownership.py", ["--hard-float"]),
        ("fight-attributes", "verify-fight-attributes.py", []),
        ("act-pack", "verify-act-pack.py", []),
        ("fight-weapons", "verify-fight-weapons.py", []),
        ("fight-weapons-hardfp", "verify-fight-weapons.py", ["--hard-float"]),
        ("fight-triggers", "verify-fight-triggers.py", []),
        ("fight-triggers-hardfp", "verify-fight-triggers.py", ["--hard-float"]),
        ("fight-children", "verify-fight-children.py", ["shuriken", "kunai"]),
        ("fight-children-hardfp", "verify-fight-children.py", ["shuriken", "kunai", "--hard-float"]),
        ("quests", "verify-quests.py", []),
    ):
        jobs.append((stem, [python, "tools/" + script] + arguments, stem + "-validation.json", script))
    # These say PASS by their return code and print their result into the log: no report of a fixed form to publish.
    for stem in GAME_CHECKS:
        jobs.append((stem, [python, f"tools/verify-{stem}.py"], None, f"verify-{stem}.py"))
    if args.with_lab:
        jobs += [
            ("build-lab", [str(ROOT / "tools/build-animation-lab")], None, None),
            ("animation-lab-reader", [python, "tools/verify-animation.py", "--hard-float", "--application",
                "--arm-elf", "build/animation-lab/sf2-animation-lab.elf", "--report-name", "animation-lab-reader-validation.json"],
                "animation-lab-reader-validation.json", "verify-animation.py"),
            ("animation-lab-player", [python, "tools/verify-animation-player.py", "--hard-float",
                "--arm-elf", "build/animation-lab/sf2-animation-lab.elf", "--report-name", "animation-lab-player-validation.json"],
                "animation-lab-player-validation.json", "verify-animation-player.py"),
            ("rotation-lab", [python, "tools/verify-rotation.py", "--hard-float",
                "--arm-elf", "build/animation-lab/sf2-animation-lab.elf", "--report-name", "rotation-lab-validation.json"],
                "rotation-lab-validation.json", "verify-rotation.py"),
            ("attack-lab", [python, "tools/verify-attacks.py", "--hard-float",
                "--arm-elf", "build/animation-lab/sf2-animation-lab.elf", "--report-name", "attack-lab-validation.json"],
                "attack-lab-validation.json", "verify-attacks.py"),
            ("build-fighter", [str(ROOT / "tools/build-fighter-preview")], None, None),
            ("fighter-preview-model", [python, "tools/verify-model-scene.py", "--hard-float",
                "--arm-elf", "build/fighter-preview/sf2-fighter-preview.elf", "--report-name", "fighter-preview-model-validation.json"],
                "fighter-preview-model-validation.json", "verify-model-scene.py"),
            ("fighter-preview-pose-loop", [python, "tools/verify-pose-loop.py", "--hard-float",
                "--arm-elf", "build/fighter-preview/sf2-fighter-preview.elf", "--report-name", "fighter-preview-pose-loop-validation.json"],
                "fighter-preview-pose-loop-validation.json", "verify-pose-loop.py"),
            ("fighter-preview-fight-pack", [python, "tools/verify-fight-pack.py", "--application",
                "--report-name", "fighter-preview-fight-pack-validation.json"],
                "fighter-preview-fight-pack-validation.json", "verify-fight-pack.py"),
            ("fighter-preview-fight-enemy", [python, "tools/verify-fight-enemy.py", "--application",
                "--report-name", "fighter-preview-fight-enemy-validation.json"],
                "fighter-preview-fight-enemy-validation.json", "verify-fight-enemy.py"),
            ("fighter-preview-fight-hit", [python, "tools/verify-fight-hit.py", "--application",
                "--report-name", "fighter-preview-fight-hit-validation.json"],
                "fighter-preview-fight-hit-validation.json", "verify-fight-hit.py"),
            ("fighter-preview-fight-round", [python, "tools/verify-fight-round.py", "--application",
                "--report-name", "fighter-preview-fight-round-validation.json"],
                "fighter-preview-fight-round-validation.json", "verify-fight-round.py"),
            ("fighter-preview-fight-labels", [python, "tools/verify-fight-labels.py", "--application",
                "--report-name", "fighter-preview-fight-labels-validation.json"],
                "fighter-preview-fight-labels-validation.json", "verify-fight-labels.py"),
            ("fighter-preview-fight-bars", [python, "tools/verify-fight-bars.py", "--application",
                "--report-name", "fighter-preview-fight-bars-validation.json"],
                "fighter-preview-fight-bars-validation.json", "verify-fight-bars.py"),
            ("fighter-preview-fight-timer", [python, "tools/verify-fight-timer.py", "--application",
                "--report-name", "fighter-preview-fight-timer-validation.json"],
                "fighter-preview-fight-timer-validation.json", "verify-fight-timer.py"),
            ("fighter-preview-fight-marks", [python, "tools/verify-fight-marks.py", "--application",
                "--report-name", "fighter-preview-fight-marks-validation.json"],
                "fighter-preview-fight-marks-validation.json", "verify-fight-marks.py"),
            ("fighter-preview-fight-panel", [python, "tools/verify-fight-panel.py", "--application",
                "--report-name", "fighter-preview-fight-panel-validation.json"],
                "fighter-preview-fight-panel-validation.json", "verify-fight-panel.py"),
            ("fighter-preview-fight-messages", [python, "tools/verify-fight-messages.py", "--application",
                "--report-name", "fighter-preview-fight-messages-validation.json"],
                "fighter-preview-fight-messages-validation.json", "verify-fight-messages.py"),
            ("fighter-preview-fight-names", [python, "tools/verify-fight-names.py", "--application",
                "--report-name", "fighter-preview-fight-names-validation.json"],
                "fighter-preview-fight-names-validation.json", "verify-fight-names.py"),
            ("fighter-preview-sound-mixer", [python, "tools/verify-sound-mixer.py", "--application",
                "--report-name", "fighter-preview-sound-mixer-validation.json"],
                "fighter-preview-sound-mixer-validation.json", "verify-sound-mixer.py"),
            ("fighter-preview-fight-camera", [python, "tools/verify-fight-camera.py", "--application",
                "--report-name", "fighter-preview-fight-camera-validation.json"],
                "fighter-preview-fight-camera-validation.json", "verify-fight-camera.py"),
            ("fighter-preview-fight-results", [python, "tools/verify-fight-results.py", "--application",
                "--report-name", "fighter-preview-fight-results-validation.json"],
                "fighter-preview-fight-results-validation.json", "verify-fight-results.py"),
            ("fighter-preview-fight-style", [python, "tools/verify-fight-style.py", "--application",
                "--report-name", "fighter-preview-fight-style-validation.json"],
                "fighter-preview-fight-style-validation.json", "verify-fight-style.py"),
            ("fighter-preview-fight-sparks", [python, "tools/verify-fight-sparks.py", "--application",
                "--report-name", "fighter-preview-fight-sparks-validation.json"],
                "fighter-preview-fight-sparks-validation.json", "verify-fight-sparks.py"),
            ("fighter-preview-scene-effects", [python, "tools/verify-scene-effects.py", "--application",
                "--report-name", "fighter-preview-scene-effects-validation.json"],
                "fighter-preview-scene-effects-validation.json", "verify-scene-effects.py"),
            ("fighter-preview-fight-arrow", [python, "tools/verify-fight-arrow.py", "--application",
                "--report-name", "fighter-preview-fight-arrow-validation.json"],
                "fighter-preview-fight-arrow-validation.json", "verify-fight-arrow.py"),
            ("fighter-preview-fight-perks", [python, "tools/verify-fight-perks.py", "--application",
                "--report-name", "fighter-preview-fight-perks-validation.json"],
                "fighter-preview-fight-perks-validation.json", "verify-fight-perks.py"),
            ("fighter-preview-fight-battles", [python, "tools/verify-fight-battles.py", "--application",
                "--report-name", "fighter-preview-fight-battles-validation.json"],
                "fighter-preview-fight-battles-validation.json", "verify-fight-battles.py"),
            ("fighter-preview-fight-tactic-table", [python, "tools/verify-fight-tactic-table.py", "--application",
                "--report-name", "fighter-preview-fight-tactic-table-validation.json"],
                "fighter-preview-fight-tactic-table-validation.json", "verify-fight-tactic-table.py"),
            ("fighter-preview-fight-ai", [python, "tools/verify-fight-ai.py", "--application",
                "--report-name", "fighter-preview-fight-ai-validation.json"],
                "fighter-preview-fight-ai-validation.json", "verify-fight-ai.py"),
        ]

    started_all = time.monotonic()
    print_lock = threading.Lock()
    report_digests = {}
    abort = threading.Event()
    failed = []
    reuse = Reuse(args.base) if args.incremental else None
    reused, rerun = [], {}
    if args.plan:
        if reuse is None:
            raise SystemExit("--plan needs --incremental")
        planned = [(name, reuse.why_not(name, report, script)) for name, _c, report, script in jobs
                   if report and name not in STAGE1_NAMES]
        for name, reason in planned:
            print(("RUN   " + name + ": " + reason) if reason else ("REUSE " + name))
        again = [n for n, r in planned if r]
        print(f"{len(again)} checks run again ({sum(WEIGHTS.get(n, 25) for n in again)/60:.0f} min of weights), "
              f"{len(planned) - len(again)} reused; stage 1 always runs")
        return

    # Not a checkpoint: the reports that passed with their inputs, so that a matrix that failed or was stopped can go on (--incremental --base).
    partial = output / "partial"

    def keep(name, report, script):
        with print_lock:
            partial.mkdir(exist_ok=True)
            path = partial / "engine-validation.json"
            now = {rel: sha256((ROOT / rel).read_bytes()) for rel in sorted({*ENGINE_ELFS, *APPLICATION_ELFS.values()}) if (ROOT / rel).is_file()}
            kept = json.loads(path.read_text()) if path.is_file() else {"reports": {}, "report_inputs": {}, "artifacts": now}
            if kept["artifacts"] != now:            # reports of another application ELF hold only through their objects: they say so in report_inputs
                kept["artifacts"] = now
                for old in [r for r in kept["reports"] if not any(k.endswith(".o") for k in kept["report_inputs"].get(r, {}))
                            and next((j[0] for j in jobs if j[2] == r), "").startswith(tuple(APPLICATION_ELFS))]:
                    del kept["reports"][old]
            shutil.copyfile(output / report, partial / report)
            kept.update(status="partial", finished_utc=datetime.now(timezone.utc).isoformat())
            kept["reports"][report] = sha256((output / report).read_bytes())
            kept["report_inputs"][report] = {**{rel: sha256((ROOT / rel).read_bytes()) for rel in sorted(set(GLOBAL_INPUTS) | script_inputs(script))},
                                             **object_inputs(name, json.loads((output / report).read_text()))}
            path.with_suffix(".new").write_text(json.dumps(kept, indent=2) + "\n")
            path.with_suffix(".new").replace(path)

    if args.collect:
        passed = set(re.findall(r"^PASS: (\S+) \([\d.]+s\)$", Path(args.collect).read_text(), re.M))
        for name, _command, report, script in jobs:
            if name in passed and report and script:
                made = (output / report).stat().st_mtime
                data = json.loads((output / report).read_text())
                for rel in sorted(set(GLOBAL_INPUTS) | script_inputs(script) | set(data.get("implementation_sha256", {}))):
                    if rel not in WORKFLOW and (ROOT / rel).stat().st_mtime > made:
                        raise SystemExit(f"--collect: {rel} is newer than {report}")
                keep(name, report, script)
        print(f"{len(json.loads((partial / 'engine-validation.json').read_text())['reports'])} reports kept in {partial.relative_to(ROOT)}")
        return

    def run_one(name, command, report, stream=True, temp_tag=None):
        if abort.is_set():
            return
        if reuse is not None and report and name not in STAGE1_NAMES:
            script = next(j[3] for j in jobs if j[0] == name)
            reason = reuse.why_not(name, report, script)
            if reason is None:
                shutil.copyfile(reuse.folder / report, output / report)
                report_digests[report] = sha256((output / report).read_bytes())
                with print_lock:
                    reused.append(name)
                    print(f"REUSE: {name}", flush=True)
                return
            rerun[name] = reason
        t0 = time.monotonic()
        env = os.environ.copy()
        if temp_tag is not None:
            env["SF2_CHECK_TEMP_TAG"] = temp_tag
        if stream:
            print(f"CHECK: {name}", flush=True)
        else:
            with print_lock:
                print(f"START: {name}", flush=True)
        log_path = logs / (name + ".log")
        with log_path.open("w") as log:
            process = subprocess.Popen(
                command, cwd=ROOT, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            for line in process.stdout:
                log.write(line)
                log.flush()
                if stream:
                    if name.startswith("build"):
                        if "error:" in line or "text\t" in line:
                            print(line.rstrip(), flush=True)
                    else:
                        print(line.rstrip(), flush=True)
            rc = process.wait()
        if rc:
            abort.set()
            if not stream:
                tail = log_path.read_text().splitlines()[-25:]
                with print_lock:
                    print(f"FAIL: {name} (rc={rc}); tail of {log_path}:", flush=True)
                    for row in tail:
                        print("  " + row, flush=True)
            raise RuntimeError(f"{name} failed; see {log_path}")
        if report:
            data = json.loads((output / report).read_text())
            # Refuse to publish reports if source edits raced a running check.
            for path, digest in data.get("implementation_sha256", {}).items():
                if sha256((ROOT / path).read_bytes()) != digest:
                    abort.set()
                    raise RuntimeError(f"Source changed while checking: {path}")
            report_digests[report] = sha256((output / report).read_bytes())
            if args.keep_going and name not in STAGE1_NAMES:
                keep(name, report, next(j[3] for j in jobs if j[0] == name))
        if not stream:
            dt = time.monotonic() - t0
            with print_lock:
                print(f"PASS: {name} ({dt:.1f}s)", flush=True)

    try:
        if args.jobs == 1:
            for name, command, report, _script in jobs:
                run_one(name, command, report, stream=True)
        else:
            stage1 = [j for j in jobs if j[0] in STAGE1_NAMES]
            stage2 = [j for j in jobs if j[0] not in STAGE1_NAMES]
            print(f"Running {len(stage1)} sequential stage-1 jobs, then {len(stage2)} stage-2 jobs with --jobs {args.jobs}", flush=True)
            for name, command, report, _script in stage1:
                run_one(name, command, report, stream=True)

            # Group non-isolated scripts into per-script chains so variants of
            # the same script never share .so/sanitizer/prepared outputs.
            chains = []
            non_isolated = {}
            for job in stage2:
                name, command, report, script = job
                if script in ISOLATED_PERK_SCRIPTS:
                    chains.append([job])
                else:
                    non_isolated.setdefault(script, []).append(job)
            chains.extend(non_isolated.values())
            chains.sort(key=lambda ch: sum(WEIGHTS.get(j[0], 25) for j in ch), reverse=True)

            def run_chain(chain):
                for name, command, report, script in chain:
                    try:
                        run_one(name, command, report, stream=False,
                                temp_tag=name if script in ISOLATED_PERK_SCRIPTS else None)
                    except Exception as error:
                        if not args.keep_going:
                            raise
                        abort.clear()
                        with print_lock:
                            failed.append(name)
                            print(f"FAILED, going on: {name}: {error}", flush=True)

            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                futures = [pool.submit(run_chain, ch) for ch in chains]
                for fut in as_completed(futures):
                    fut.result()
    finally:
        if tmp_root.exists():
            shutil.rmtree(tmp_root, ignore_errors=True)

    if failed:
        passed = json.loads((partial / "engine-validation.json").read_text())["reports"] if (partial / "engine-validation.json").is_file() else {}
        raise SystemExit(f"FAIL: {len(failed)} checks failed ({', '.join(sorted(failed))}); {len(passed)} reports passed, "
                         f"nothing published, {(time.monotonic() - started_all)/60:.1f} min")

    # Preserve canonical report ordering in engine-validation.json.
    reports = {}
    for _name, _command, report, _script in jobs:
        if report:
            reports[report] = report_digests[report]

    # Reports reused through equal objects keep the ELF and Makefile hashes of
    # their own run; these older hashes are published as equivalent ones.
    equivalent = {}
    if args.incremental:
        current_elfs = {p: sha256((ROOT / p).read_bytes()) for p in
                        ("build/recovery/armv6k/sf2-animation-armv6k.elf", "build/recovery/armv6k/sf2-engine-hardfp.elf", FIGHTER_ELF)
                        if (ROOT / p).is_file()}
        for job_name, _c, report, _s in jobs:
            if job_name not in reused or not report:
                continue
            data = json.loads((output / report).read_text())
            base_inputs = reuse.manifest.get("report_inputs", {}).get(report, {})
            if not any(k.endswith(".o") for k in base_inputs):
                continue      # reused by the older rules: same ELF, nothing to declare
                continue
            elfs = [p for p in current_elfs if p != FIGHTER_ELF or job_name.startswith("fighter-preview-")]
            for key in (*ELF_KEYS, "artifact_sha256"):
                h = data.get(key)
                if h and h not in current_elfs.values() and (key != "artifact_sha256" or str(data.get("artifact", "")).endswith(".elf")):
                    for p in elfs:
                        equivalent.setdefault(p, set()).add(h)
            for rel in MAKEFILES:
                h = data.get("implementation_sha256", {}).get(rel) or data.get("source_hashes", {}).get(rel)
                if h and h != sha256((ROOT / rel).read_bytes()):
                    equivalent.setdefault(rel, set()).add(h)

    # Repeat the source check at publication time: an edit after an earlier
    # job must not turn its successful report into a stale checkpoint.
    for name, digest in reports.items():
        path = output / name
        if sha256(path.read_bytes()) != digest:
            raise RuntimeError(f"Report changed while checking: {name}")
        for source_path, source_digest in json.loads(path.read_text()).get("implementation_sha256", {}).items():
            if source_path in WORKFLOW and args.incremental:
                continue
            if source_digest in equivalent.get(source_path, ()):
                continue
            if sha256((ROOT / source_path).read_bytes()) != source_digest:
                raise RuntimeError(f"Source changed after a check: {source_path}")

    artifacts = [output / "armv6k" / name for name in
                 ("libsf2-engine.a", "libsf2-engine-hardfp.a", "sf2-animation-armv6k.elf", "sf2-engine-hardfp.elf")]
    if args.with_lab:
        artifacts += [
            ROOT / "build/animation-lab/sf2-animation-lab.elf",
            ROOT / "build/animation-lab/sf2-animation-lab.3dsx",
            ROOT / "build/fighter-preview/sf2-fighter-preview.elf",
            ROOT / "build/fighter-preview/sf2-fighter-preview.3dsx",
        ]
    manifest = {
        "status": "passed",
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "reports": reports,
        "workflow_sha256": sha256(Path(__file__).read_bytes()),
        "report_inputs": {report: {**{rel: sha256((ROOT / rel).read_bytes())
                                      for rel in sorted(set(GLOBAL_INPUTS) | script_inputs(script))},
                                   **object_inputs(name, json.loads((output / report).read_text()))}
                          for name, _command, report, script in jobs if report and script},
        "artifacts": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in artifacts},
        "limitations": [
            "Selected original functions with typed fixtures; full original game is not launched",
            "ARM11 execution is not real Old/New 3DS hardware validation",
            "Application ELF tests do not validate UI/screens or libctru startup",
        ],
    }
    if args.incremental:
        if equivalent:
            manifest["equivalent_files"] = {k: sorted(v) for k, v in sorted(equivalent.items())}
        manifest["incremental"] = dict(base_finished_utc=reuse.manifest["finished_utc"], base_commit=reuse.commit,
                                       reused=sorted(reused), rerun=dict(sorted(rerun.items())))
        manifest["limitations"].append("Incremental: reports whose recorded inputs did not change are the reports of the base snapshot")
    (output / "engine-validation.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if args.snapshot:
        destination = ROOT / "docs/recovery"
        destination.mkdir(parents=True, exist_ok=True)
        for name in [*reports, "engine-validation.json"]:
            shutil.copyfile(output / name, destination / name)
    elapsed = time.monotonic() - started_all
    mode = f" ({len(reports) - len(reused)} checked, {len(reused)} reused)" if args.incremental else ""
    print(f"PASS: {len(reports)} reports{mode}; {len(artifacts)} artifact checksums in {elapsed/60:.1f} min; full game still pending", flush=True)


if __name__ == "__main__":
    main()
