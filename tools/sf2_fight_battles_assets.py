#!/usr/bin/env python3
"""The battles of sf2_battles.BATTLES for the application: what differs between them.

The first one uses the tables of the other generators as they are. For every other one the same generators run with
its zone, battle and fight, into a folder of its own; their files go to romfs:/fight/<id>/ and their tables into
namespace battle_<id> of generated_battles.h, without the types, which are the same.
"""
import contextlib
import importlib
import json
import re
import shutil
import tempfile
import zlib
from pathlib import Path

import sf2_battles as B
import sf2_fight_hits as H
from sf2_fight_ai_oracle import TABULAR_TYPE
from sf2_fight_hits import compile_hits, starting_attributes
from sf2_fight_rules import read_rules
from sf2_fight_tactic_tables import compile_tables
from sf2_fight_tactics import read_tactics, tactic_lines
from sf2_model_assets import compile_model_scene
from sf2_recovery import INPUT, ROOT, sha256

USERS = [importlib.import_module(n) for n in ('sf2_fight_hits', 'sf2_fight_hud_assets', 'sf2_fight_scene_assets', 'sf2_fight_sounds_assets',
                                              'sf2_fight_rules', 'sf2_fight_tactics')]
MODELS = INPUT / 'unpacked/files/assets/models'


@contextlib.contextmanager
def fighting(where):
    """The generators read their module attribute WARRIOR."""
    before = H.WARRIOR
    try:
        for m in USERS:
            m.WARRIOR = where
        yield
    finally:
        for m in USERS:
            m.WARRIOR = before


def tables(path, folder):
    """The tables of a generated header without its includes and types, with the files in their folder."""
    lines = [line for line in path.read_text().split('\n') if not line.startswith(('#', 'struct ', '// '))]
    return re.sub(r'romfs:/fight/', f'romfs:/fight/{folder}/', '\n'.join(lines)).strip('\n').split('\n')


def rules_lines(rules):
    from sf2_fight_rules import header_lines
    return header_lines(rules)


def tables_file(destination, pack, world, name):
    """The tables of a Tactic of Type Tabular, one file for every battle that uses it."""
    data, builder = compile_tables(world, pack, name)
    file = f'fight/{name.lower()}.sftt'
    (destination / 'romfs' / file).write_bytes(data)
    return dict(file=f'romfs:/{file}', bytes=len(data), sha256=sha256(data), sections=builder.sizes, foreign=len(builder.foreign),
                sources=[dict(path=p, sha256=sha256((INPUT / p.lower()).read_bytes())) for p in world.o.table_paths if p.endswith('.atf')])


def prepare(destination, pack, world, settings, first_rules, first_tactic):
    hud, scene, sounds = (USERS[k] for k in (1, 2, 3))
    start, out, rows, tables_of = starting_attributes(), [], {}, {}
    for n, (name, where) in enumerate(B.BATTLES.items()):
        with fighting(where):
            team = B.team(where, start)
            hits = compile_hits(world, pack, settings, team)
            files = B.models(where)
            model = compile_model_scene([MODELS / f for f in files])
            rules, tactic = read_rules(world.o), read_tactics(world, pack)
            target = destination / 'romfs/fight' / name
            target.mkdir(parents=True, exist_ok=True)
            (target / 'fists.sfht').write_bytes(hits)
            (target / 'opponent.sfm').write_bytes(model)
            record = dict(where='/'.join(where), team=[[p, [[k.decode(), v] for k, v in a], r] for p, a, r in team],
                          hits=dict(file=f'romfs:/fight/{name}/fists.sfht', bytes=len(hits), sha256=sha256(hits)),
                          model=dict(file=f'romfs:/fight/{name}/opponent.sfm', bytes=len(model), crc32=zlib.crc32(model), sha256=sha256(model), sources=files),
                          rules=rules, sources=[dict(path=p.relative_to(ROOT).as_posix(), sha256=sha256(p.read_bytes())) for p in (B.STAGES, B.ITEMS, B.SETTINGS)])
            own = {k: v for k, v in tactic.items() if k != 'cheat'} != {k: v for k, v in first_tactic.items() if k != 'cheat'}
            if any(tactic[k] != first_tactic[k] for k in ('equivalents', 'pack_checksum', 'node', 'threshold')):
                raise RuntimeError(f'{name}: other rules of the brains')
            if world.o.read_tactic(tactic['name'])['type'] == TABULAR_TYPE:
                if tactic['name'] not in tables_of:
                    tables_of[tactic['name']] = tables_file(destination, pack, world, tactic['name'])
                record['tables'] = tables_of[tactic['name']]
            record['tactic'], record['perks'] = tactic, B.perks(where)
            body = [f'constexpr MovePackSpec kBattleHits = {{{json.dumps(record["hits"]["file"])}, {len(hits)}u}};',
                    f'constexpr FighterSpec kBattleOpponent = {{"", {json.dumps(record["model"]["file"])}, {zlib.crc32(model)}u, {len(model)}u}};',
                    f'constexpr const char *kBattleTitle = {json.dumps(" ".join(where))};',
                    f'constexpr MovePackSpec kBattleTables = {{{json.dumps(record["tables"]["file"])}, {record["tables"]["bytes"]}u}};' if 'tables' in record else
                    'constexpr MovePackSpec kBattleTables = {nullptr, 0u};',
                    f'constexpr uint32_t kBattlePerks = {"SF2_FIGHT_PERK_BEGINNER" if record["perks"] else "0u"};',
                    *(tactic_lines(tactic) if own else []), 'constexpr const Sf2Tactic *kBattleTactic = &kTactic;']
            if n:
                with tempfile.TemporaryDirectory(prefix='sf2-battle-') as folder:
                    d = Path(folder)
                    for sub in ('romfs/fight', 'source'):
                        (d / sub).mkdir(parents=True)
                    record['location'] = scene.prepare(d)
                    panel = hud.prepare(d)
                    record['faces'], record['names'] = panel['faces'], panel['names']['words']
                    music = sounds.music(d)
                    record['music'] = dict(music, file=music['file'].replace('romfs:/fight/', f'romfs:/fight/{name}/'))
                    texts = tables(d / 'source/generated_scene_assets.h', name) + tables(d / 'source/generated_panel_assets.h', name)
                    if not record['location']['emitters']:
                        texts.append('constexpr HudTextureSpec kEmitterTexture{};')
                    used = [t['file'] for t in record['location']['textures'].values()] + [panel['faces']['file'], music['file']]
                    for f in used:
                        if '/arrow.' not in f:
                            shutil.copyfile(d / f.replace('romfs:', 'romfs'), target / Path(f).name)
                body += texts + rules_lines(rules) + [f'constexpr uint32_t kBeginnerCheat = {tactic["cheat"]}u;',
                                                      f'constexpr const char *kMusicFile = {json.dumps(record["music"]["file"])};',
                                                      f'constexpr uint32_t kMusicRate = {music["rate"]}u;']
            elif rules != first_rules:
                raise RuntimeError('the first battle is not the one of the other generators')
        out += [f'namespace battle_{name} {{', *body, '}']
        rows[name] = record
    body = '\n'.join(out)
    body += '\n/* BATTLE_SPEC of battle_data.h: the first one takes the tables outside of a namespace. */\nconstexpr BattleSpec kBattles[] = {\n'
    body += '\n'.join(f'    BATTLE_SPEC({"" if not n else f"battle_{name}"}, battle_{name}),' for n, name in enumerate(B.BATTLES)) + '\n};\n'
    (destination / 'source/generated_battles.h').write_text('// Generated from original SF2 1.9.38 assets; do not hand-edit. Included by battle_data.h.\n#pragma once\n' + body)
    return rows
