#!/usr/bin/env python3
"""Package two original fighter models (SFM1) and the Moves of the bare-fists
loadout (SFMV with its turn file SFDR, tools/sf2_fight_pack.py, and its hit
file SFHT, tools/sf2_fight_hits.py) for the 3DS two-fighter application; the
rules of the fight (tools/sf2_fight_rules.py) and the Tactic of the opponent
(tools/sf2_fight_tactics.py) go into the generated header."""
import argparse
import json
import shutil
import subprocess
import sys
import zlib
from pathlib import Path
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from sf2_fight_hits import PROGRESS, STAGES, WARRIOR, compile_hits
from sf2_fight_pack import LOADOUTS, MOVE_PERKS, OPPONENT, OPPONENT_PERKS, PLAYER, TAUGHT, Pack, directions, load_world
from sf2_fight_tactic_table_oracle import OriginalFightTables
from sf2_fight_rules import header_lines, read_rules
from sf2_fight_tactics import header_lines as tactic_lines, read_tactics
from sf2_model_assets import compile_model_scene
from sf2_recovery import ROOT, INPUT, sha256
from sf2_fight_labels_assets import prepare as prepare_labels
from sf2_fight_bars_assets import prepare as prepare_bars
from sf2_fight_hud_assets import prepare as prepare_hud
from sf2_fight_scene_assets import prepare as prepare_scene
from sf2_fight_sounds_assets import prepare as prepare_sounds
from sf2_fight_style_assets import prepare as prepare_style
from sf2_fight_sparks_assets import prepare as prepare_sparks
from sf2_fight_battles_assets import prepare as prepare_battles
from sf2_app_assets import prepare as prepare_app

MODELS_DIR = INPUT / "unpacked/files/assets/models"
FIGHTERS = [
    ("Shadow", "shadow.sfm", ["skeleton.xml", "body.xml", "head.xml"]),
    ("Kenji", "kenji.sfm", ["skeleton.xml", "body_kenji.xml", "head_kenji.xml"]),
]


def plain_files(world, settings):
    """What the fight verifiers with --application run inside the built ELF: the Moves of level 1 only, without
    perks. The application does not hold these files; its own are checked by verify-fight-perks.py."""
    pack = Pack(world)
    turns, hits = directions(world, pack), compile_hits(world, pack, settings)
    return {"pack": {"sha256": sha256(pack.data), "bytes": len(pack.data)}, "turns": {"sha256": sha256(turns)}, "hits": {"sha256": sha256(hits)},
            "tactic": read_tactics(world, pack)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--act", type=Path, help="a folder that tools/sf2_act_files.py has filled")
    args = parser.parse_args()
    romfs, source = args.destination / "romfs", args.destination / "source"
    for folder in (romfs / "models", romfs / "fight", source):
        folder.mkdir(parents=True, exist_ok=True)

    # The fights of the game have a pack of their own: another process makes it at the same time.
    # --act FOLDER takes it from an earlier build instead, for work on the screens only.
    if args.act:
        for name in json.loads((args.act / 'act.json').read_text())['files']:
            (args.destination / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(args.act / name, args.destination / name)
        shutil.copyfile(args.act / 'act.json', args.destination / 'act.json')
    act = None if args.act else subprocess.Popen([sys.executable, Path(__file__).with_name('sf2_act_files.py'), args.destination])
    labels = prepare_labels(args.destination)
    bars = prepare_bars(args.destination)
    hud = prepare_hud(args.destination)
    location = prepare_scene(args.destination)
    fighters = []
    for label, filename, xml_files in FIGHTERS:
        paths = [MODELS_DIR / name for name in xml_files]
        blob = compile_model_scene(paths)
        (romfs / "models" / filename).write_bytes(blob)
        fighters.append({
            "name": label, "file": f"romfs:/models/{filename}", "crc32": zlib.crc32(blob), "bytes": len(blob), "sha256": sha256(blob),
            "sources": [{"path": p.relative_to(ROOT).as_posix(), "sha256": sha256(p.read_bytes())} for p in paths],
        })

    world = load_world(OriginalFightTables)     # the loaders of the Tactics and their tables, behind the Moves
    settings = world.o.load_hit_settings()
    rules = read_rules(world.o)
    world.delays = world.o.load_settings()
    world.o.load_tactics()
    pack = Pack(world, LOADOUTS[0], more=LOADOUTS[1:])
    plain = plain_files(world, settings)
    tactic = read_tactics(world, pack)
    (romfs / "fight/fists.sfmv").write_bytes(pack.data)
    record = dict(pack.manifest(world), file="romfs:/fight/fists.sfmv")
    if act and act.wait():
        raise RuntimeError('tools/sf2_act_files.py failed')
    if act:                                     # the pack of all acts adds its fights, portraits and sounds to act.json
        subprocess.run([sys.executable, Path(__file__).with_name('sf2_packs.py'), args.destination], check=True)
    names = json.loads((args.destination / 'act.json').read_text())['sounds']
    sounds = prepare_sounds(args.destination, pack, world, ('buy', 'upgrade', 'armor', 'learn', 'swish1', 'win', 'spin1', *names))
    style = prepare_style(args.destination, pack, world)
    sparks = prepare_sparks(args.destination, pack, world)
    data = directions(world, pack)
    (romfs / "fight/fists.sfdr").write_bytes(data)
    turns = {"file": "romfs:/fight/fists.sfdr", "bytes": len(data), "sha256": sha256(data), "pack_sha256": record["sha256"]}

    data = compile_hits(world, pack, settings)
    (romfs / "fight/fists.sfht").write_bytes(data)
    hits = {"file": "romfs:/fight/fists.sfht", "bytes": len(data), "sha256": sha256(data), "pack_sha256": record["sha256"],
            "warrior": "/".join(WARRIOR), "loader": "original 0x4a6a8028",
            "sources": [{"path": p.relative_to(ROOT).as_posix(), "sha256": sha256(p.read_bytes())}
                        for p in (PROGRESS, STAGES, PROGRESS.with_name("internalSettings.xml"))]}

    battles = prepare_battles(args.destination, pack, world, settings, rules, tactic)

    lines = [
        "// Generated from original SF2 1.9.38 assets; do not hand-edit.",
        "#pragma once",
        "#include <cstdint>",
        "#include \"sf2/fight_session.h\"",
        "#include \"sf2/fight_perks.h\"",
        "struct FighterSpec { const char *name, *file; uint32_t crc, bytes; };",
        "struct MovePackSpec { const char *file; uint32_t bytes; };",
        "constexpr FighterSpec kFighters[] = {",
        *[f'    {{{json.dumps(f["name"])}, {json.dumps(f["file"])}, {f["crc32"]}u, {f["bytes"]}u}},' for f in fighters],
        "};",
        f'constexpr MovePackSpec kMovePack = {{{json.dumps(record["file"])}, {record["bytes"]}u}};',
        f'constexpr MovePackSpec kTurns = {{{json.dumps(turns["file"])}, {turns["bytes"]}u}};',
        f'constexpr MovePackSpec kHits = {{{json.dumps(hits["file"])}, {hits["bytes"]}u}};',
        *header_lines(rules),
        *tactic_lines(tactic),
        '/* Loadouts of the pack: level 1; the five perks every Warrior of stages.xml has; all six perks that open Moves. */',
        f'constexpr uint8_t kLoadoutPlayer = {PLAYER}u, kLoadoutOpponent = {OPPONENT}u, kLoadoutTaught = {TAUGHT}u;',
    ]
    (source / "generated_fighter_assets.h").write_text("\n".join(lines) + "\n")
    app = prepare_app(args.destination)
    (args.destination / "assets-manifest.json").write_text(json.dumps({"fighters": fighters, "pack": record, "turns": turns, "hits": hits, "plain": plain,
                                                                        "loadouts": {"player": PLAYER, "opponent": OPPONENT, "taught": TAUGHT, "opponent_perks": [p.decode() for p in OPPONENT_PERKS],
                                                                                     "taught_perks": [p.decode() for p in MOVE_PERKS]}, "battles": battles, "tactic_tables": next(b["tables"] for b in battles.values() if "tables" in b), "rules": rules, "tactic": tactic, "labels": labels, "bars": bars, "hud": hud, "sounds": sounds, "style": style, "sparks": sparks, "location": location, "app": app},
                                                                       indent=2) + "\n")


if __name__ == "__main__":
    main()
